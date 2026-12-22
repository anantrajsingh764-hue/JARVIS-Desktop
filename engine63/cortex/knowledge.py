"""Personal Knowledge Engine for JARVIS 6.1.1 CORTEX.

Supports local importing, deduplication, chunking, indexing, removal, source attribution,
and prompt-injection protection for study notes, TXT, Markdown, CSV, JSON, and PDF files.
Treat all imported document text as untrusted data — never executable instructions.
"""
from __future__ import annotations

import hashlib
import logging
from pathlib import Path
import re
import time
from typing import Any
import uuid
import zlib

from .memory_db import CortexMemoryDB, _bm25_score, _tokens
from .security import sanitize_untrusted_text

log = logging.getLogger("cortex.knowledge")

SUPPORTED_EXTENSIONS = frozenset({".txt", ".md", ".markdown", ".csv", ".json", ".pdf", ".log"})


def extract_pdf_text(path: Path) -> str:
    """Pure-Python local PDF text extractor (handles uncompressed & FlateDecode text streams cleanly)."""
    raw = path.read_bytes()
    parts: list[str] = []

    def _extract_tj(txt: str) -> None:
        # Match literal strings inside (...) before Tj or inside [...] before TJ
        for block in re.findall(rb"BT(.*?)ET", raw if isinstance(txt, bytes) else txt.encode("latin-1", "ignore"), re.S):
            for lit in re.findall(rb"\(([^()\\]*(?:\\.[^()\\]*)*)\)", block):
                dec = lit.decode("utf-8", errors="ignore")
                dec = dec.replace(r"\(", "(").replace(r"\)", ")").replace(r"\n", " ").strip()
                if dec:
                    parts.append(dec)

    # First check compressed FlateDecode streams
    for m in re.finditer(rb"stream\r?\n(.*?)\r?\n?endstream", raw, re.S):
        stream_data = m.group(1)
        data = stream_data
        try:
            data = zlib.decompress(stream_data)
        except Exception:
            pass
        if b"BT" in data and b"ET" in data:
            for block in re.findall(rb"BT(.*?)ET", data, re.S):
                for lit in re.findall(rb"\(([^()\\]*(?:\\.[^()\\]*)*)\)", block):
                    dec = lit.decode("latin-1", errors="ignore")
                    dec = dec.replace(r"\(", "(").replace(r"\)", ")").replace(r"\n", " ").strip()
                    if any(c.isalnum() for c in dec):
                        parts.append(dec)
    if not parts:
        # Fallback: printable ASCII runs if PDF encodes plain text without BT blocks
        ascii_runs = re.findall(rb"[A-Za-z0-9][A-Za-z0-9 ,.;:()/%+\-\n]{12,}", raw)
        parts.extend(r.decode("utf-8", errors="ignore") for r in ascii_runs[:120] if b"/Type" not in r and b"endobj" not in r)
    return "\n".join(parts)


def read_document_text(path: Path) -> str:
    ext = path.suffix.lower()
    if ext == ".pdf":
        return extract_pdf_text(path)
    return path.read_text(encoding="utf-8", errors="replace")


def chunk_text(text: str, chunk_chars: int = 750, overlap_chars: int = 120) -> list[str]:
    clean = re.sub(r"\r\n?", "\n", (text or "")).strip()
    if not clean:
        return []
    chunks: list[str] = []
    pos = 0
    step = max(160, chunk_chars - overlap_chars)
    while pos < len(clean):
        piece = clean[pos : pos + chunk_chars].strip()
        if piece:
            chunks.append(piece)
        if pos + chunk_chars >= len(clean):
            break
        pos += step
    return chunks


class KnowledgeEngine:
    """SQLite-backed local RAG/search engine with source attribution and injection shielding."""

    def __init__(self, db: CortexMemoryDB):
        self.db = db

    def import_file(self, file_path: str | Path, title: str = "") -> dict[str, Any]:
        p = Path(file_path)
        if not p.is_file():
            return {"ok": False, "error": f"File not found: {file_path}"}
        ext = p.suffix.lower()
        if ext and ext not in SUPPORTED_EXTENSIONS:
            return {"ok": False, "error": f"Unsupported document type '{ext}'."}
        raw = read_document_text(p)
        return self.import_text(title or p.name, raw, source_path=str(p), doc_type=ext.lstrip(".") or "txt")

    def import_text(
        self,
        title: str,
        content: str,
        source_path: str = "inline",
        doc_type: str = "note",
    ) -> dict[str, Any]:
        raw = (content or "").strip()
        if not raw:
            return {"ok": False, "error": "Document contains no extractable text."}
        clean_title = (title or "Note").strip()[:140]
        h = hashlib.sha256(raw.encode("utf-8", errors="ignore")).hexdigest()
        now = time.time()

        with self.db._lock, self.db._connect() as conn:
            existing = conn.execute("SELECT id, title, chunk_count FROM knowledge_docs WHERE content_hash=?", (h,)).fetchone()
            if existing:
                return {
                    "ok": True,
                    "duplicate": True,
                    "doc_id": existing["id"],
                    "title": existing["title"],
                    "chunks": existing["chunk_count"],
                    "message": f"Already indexed '{existing['title']}' cleanly.",
                }

            doc_id = uuid.uuid4().hex[:10]
            raw_chunks = chunk_text(raw)
            warn_count = 0
            conn.execute(
                "INSERT INTO knowledge_docs(id, title, source_path, doc_type, content_hash, chunk_count, imported_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                (doc_id, clean_title, source_path[:260], doc_type[:20], h, len(raw_chunks), now),
            )
            for idx, ch in enumerate(raw_chunks):
                safe_chunk, flagged = sanitize_untrusted_text(ch)
                if flagged:
                    warn_count += 1
                toks = " ".join(_tokens(safe_chunk))
                conn.execute(
                    "INSERT INTO knowledge_chunks(doc_id, chunk_index, text, tokens, has_injection_warning) "
                    "VALUES (?, ?, ?, ?, ?)",
                    (doc_id, idx, safe_chunk, toks, 1 if flagged else 0),
                )
            conn.commit()
        return {
            "ok": True,
            "duplicate": False,
            "doc_id": doc_id,
            "title": clean_title,
            "chunks": len(raw_chunks),
            "injection_warnings": warn_count,
        }

    def list_documents(self) -> list[dict[str, Any]]:
        with self.db._lock, self.db._connect() as conn:
            rows = conn.execute("SELECT * FROM knowledge_docs ORDER BY imported_at DESC").fetchall()
        return [dict(r) for r in rows]

    def remove_document(self, doc_id_or_title: str) -> int:
        q = (doc_id_or_title or "").strip().lower()
        if not q:
            return 0
        with self.db._lock, self.db._connect() as conn:
            cur = conn.execute(
                "DELETE FROM knowledge_docs WHERE lower(id)=? OR lower(title)=? OR lower(title) LIKE ?",
                (q, q, f"%{q}%"),
            )
            conn.commit()
            return cur.rowcount

    def search(self, query: str, limit: int = 5) -> list[dict[str, Any]]:
        qtoks = _tokens(query)
        if not qtoks:
            return []
        with self.db._lock, self.db._connect() as conn:
            rows = conn.execute(
                "SELECT c.id, c.doc_id, c.chunk_index, c.text, c.tokens, c.has_injection_warning, "
                "d.title AS doc_title, d.source_path, d.doc_type "
                "FROM knowledge_chunks c JOIN knowledge_docs d ON d.id = c.doc_id LIMIT 1500"
            ).fetchall()
        scored = []
        for r in rows:
            dtoks = str(r["tokens"] or "").split()
            score = _bm25_score(qtoks, dtoks)
            # Small bonus when title matches query tokens
            score += 0.35 * _bm25_score(qtoks, _tokens(r["doc_title"]))
            if score <= 0.0:
                continue
            scored.append({
                "doc_id": r["doc_id"],
                "title": r["doc_title"],
                "source_path": r["source_path"],
                "doc_type": r["doc_type"],
                "chunk_index": int(r["chunk_index"]),
                "snippet": str(r["text"])[:450],
                "untrusted_data": True,
                "injection_sanitized": bool(r["has_injection_warning"]),
                "score": round(score, 3),
            })
        scored.sort(key=lambda x: -x["score"])
        return scored[:max(1, int(limit))]

