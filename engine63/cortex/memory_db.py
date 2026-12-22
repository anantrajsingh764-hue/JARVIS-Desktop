"""Five-Tier SQLite Memory Architecture for JARVIS 6.1.1 CORTEX.

Implements:
  A. Working Memory      (bounded, TTL-expiring active context)
  B. Episodic Memory     (experiences, tasks, conversations, outcomes)
  C. Semantic Memory     (preferences, facts, routines; explicit vs inferred provenance)
  D. Procedural Memory   (verified recovery/task workflows; environment-revalidated)
  E. Prospective Memory  (commitments, unfinished tasks, reminders; confirmation-gated)

Uses WAL SQLite with schema_migrations, indexes, SHA-256 deduplication, secret
filtering, chronological + lightweight BM25 semantic retrieval, export and deletion.
"""
from __future__ import annotations

from collections.abc import Iterator
import contextlib
import datetime as dt
import hashlib
import json
import logging
import math
from pathlib import Path
import re
import sqlite3
import threading
import time
from typing import Any

log = logging.getLogger("cortex.memory")

SENSITIVE_RE = re.compile(
    r"\b(?:sk-[a-zA-Z0-9_-]{12,}|AIza[0-9A-Za-z_-]{16,}|gsk_[0-9A-Za-z]{16,}|"
    r"nvapi-[0-9A-Za-z_-]{12,}|ghp_[0-9A-Za-z]{16,}|cf_[a-zA-Z0-9_-]{16,}|sk-omni_[a-zA-Z0-9_-]{16,})\b|"
    r"\b(?:password|passcode|pin\s*(?:is|code)|otp|one[- ]time[- ]pass|cvv|cvc|ssn|social security|"
    r"secret\s*key|api\s*key|auth(?:entication)?\s*code|bearer\s+token|private\s*key)\b|"
    r"\b(?:\d[ -]?){13,19}\b",
    re.I,
)

STOP_WORDS = frozenset({
    "the", "a", "an", "is", "are", "was", "were", "to", "for", "of", "in", "on", "at",
    "and", "or", "but", "what", "when", "where", "who", "how", "i", "me", "my", "you",
    "your", "it", "this", "that", "we", "our", "can", "could", "would", "please", "jarvis",
    "do", "did", "have", "has", "had", "be", "with", "about", "from", "earlier", "before",
})

CURRENT_SCHEMA_VERSION = 2


def is_sensitive(text: str) -> bool:
    return bool(SENSITIVE_RE.search(text or ""))


def _tokens(text: str) -> list[str]:
    return [w for w in re.findall(r"[a-z0-9]+", (text or "").lower()) if len(w) >= 2 and w not in STOP_WORDS]


def _hash(prefix: str, text: str) -> str:
    norm = re.sub(r"\s+", " ", (text or "").strip().lower())
    return hashlib.sha256(f"{prefix}:{norm}".encode("utf-8", errors="ignore")).hexdigest()


def _bm25_score(query_toks: list[str], doc_toks: list[str], avgdl: float = 12.0) -> float:
    if not query_toks or not doc_toks:
        return 0.0
    dl = float(len(doc_toks))
    tf_map: dict[str, int] = {}
    for w in doc_toks:
        tf_map[w] = tf_map.get(w, 0) + 1
    k1, b = 1.4, 0.75
    score = 0.0
    for q in set(query_toks):
        tf = tf_map.get(q, 0)
        if tf:
            score += (tf * (k1 + 1.0)) / (tf + k1 * (1.0 - b + b * dl / max(4.0, avgdl)))
        else:
            # Partial stem/substring match bonus for morphologically close Hindi/English terms
            if len(q) >= 4 and any(dtok.startswith(q[:4]) or q.startswith(dtok[:4]) for dtok in tf_map if len(dtok) >= 4):
                score += 0.35
    return score


class CortexMemoryDB:
    """Thread-safe persistent SQLite store for all five CORTEX memory systems, goals, knowledge, and audit."""

    def __init__(self, db_path: Path | str | None = None):
        self._lock = threading.RLock()
        self._custom_path = Path(db_path) if db_path else None
        self._initialized_path: Path | None = None
        self.enabled: bool = True

    def _resolve_path(self) -> Path:
        if self._custom_path is not None:
            return self._custom_path
        from .. import config
        return Path(config.DATA) / "cortex_memory.db"

    @contextlib.contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        path = self._resolve_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(path), timeout=2.0, check_same_thread=False)
        try:
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA synchronous=NORMAL")
            conn.execute("PRAGMA foreign_keys=ON")
            if self._initialized_path != path:
                self._migrate(conn)
                self._initialized_path = path
            yield conn
        finally:
            conn.close()

    def _migrate(self, conn: sqlite3.Connection) -> None:
        conn.execute(
            "CREATE TABLE IF NOT EXISTS schema_migrations ("
            "version INTEGER PRIMARY KEY, applied_at REAL NOT NULL, description TEXT NOT NULL)"
        )
        rows = conn.execute("SELECT MAX(version) FROM schema_migrations").fetchone()
        cur_v = int(rows[0] or 0) if rows else 0

        if cur_v < 1:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS cortex_meta (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS working_memory (
                    key TEXT PRIMARY KEY,
                    category TEXT NOT NULL,
                    content TEXT NOT NULL,
                    source TEXT NOT NULL,
                    confidence REAL NOT NULL,
                    created_at REAL NOT NULL,
                    expires_at REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS episodic_memory (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    kind TEXT NOT NULL,
                    summary TEXT NOT NULL,
                    detail_json TEXT NOT NULL,
                    outcome TEXT NOT NULL,
                    source TEXT NOT NULL,
                    confidence REAL NOT NULL,
                    verified INTEGER NOT NULL DEFAULT 0,
                    created_at REAL NOT NULL,
                    content_hash TEXT UNIQUE NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_episodic_ts ON episodic_memory(created_at DESC);

                CREATE TABLE IF NOT EXISTS semantic_memory (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    category TEXT NOT NULL,
                    key_name TEXT NOT NULL,
                    fact_text TEXT NOT NULL,
                    provenance TEXT NOT NULL,
                    confidence REAL NOT NULL,
                    source TEXT NOT NULL,
                    editable INTEGER NOT NULL DEFAULT 1,
                    superseded_by INTEGER,
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL,
                    content_hash TEXT UNIQUE NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_semantic_cat ON semantic_memory(category, updated_at DESC);

                CREATE TABLE IF NOT EXISTS procedural_memory (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    task_name TEXT NOT NULL,
                    trigger_pattern TEXT NOT NULL,
                    steps_json TEXT NOT NULL,
                    recovery_for TEXT NOT NULL DEFAULT '',
                    preconditions_json TEXT NOT NULL,
                    success_count INTEGER NOT NULL DEFAULT 1,
                    fail_count INTEGER NOT NULL DEFAULT 0,
                    last_verified_at REAL NOT NULL,
                    confidence REAL NOT NULL,
                    active INTEGER NOT NULL DEFAULT 1,
                    content_hash TEXT UNIQUE NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_proc_task ON procedural_memory(task_name, active);

                CREATE TABLE IF NOT EXISTS prospective_memory (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    kind TEXT NOT NULL,
                    title TEXT NOT NULL,
                    due_at REAL NOT NULL,
                    context_json TEXT NOT NULL,
                    requires_confirmation INTEGER NOT NULL DEFAULT 0,
                    status TEXT NOT NULL DEFAULT 'pending',
                    source TEXT NOT NULL,
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL,
                    content_hash TEXT UNIQUE NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_prospective_status ON prospective_memory(status, due_at);

                CREATE TABLE IF NOT EXISTS goals (
                    id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    description TEXT NOT NULL,
                    success_criteria TEXT NOT NULL,
                    priority INTEGER NOT NULL DEFAULT 2,
                    deadline TEXT NOT NULL DEFAULT '',
                    milestones_json TEXT NOT NULL,
                    dependencies_json TEXT NOT NULL,
                    progress_pct REAL NOT NULL DEFAULT 0.0,
                    evidence_json TEXT NOT NULL,
                    next_action TEXT NOT NULL DEFAULT '',
                    status TEXT NOT NULL DEFAULT 'active',
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL
                );

                CREATE TABLE IF NOT EXISTS knowledge_docs (
                    id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    source_path TEXT NOT NULL,
                    doc_type TEXT NOT NULL,
                    content_hash TEXT UNIQUE NOT NULL,
                    chunk_count INTEGER NOT NULL DEFAULT 0,
                    imported_at REAL NOT NULL
                );

                CREATE TABLE IF NOT EXISTS knowledge_chunks (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    doc_id TEXT NOT NULL REFERENCES knowledge_docs(id) ON DELETE CASCADE,
                    chunk_index INTEGER NOT NULL,
                    text TEXT NOT NULL,
                    tokens TEXT NOT NULL,
                    has_injection_warning INTEGER NOT NULL DEFAULT 0
                );
                CREATE INDEX IF NOT EXISTS idx_kchunks_doc ON knowledge_chunks(doc_id, chunk_index);

                CREATE TABLE IF NOT EXISTS reflections (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    task_name TEXT NOT NULL,
                    outcome TEXT NOT NULL,
                    objective_understood INTEGER NOT NULL,
                    tool_appropriate INTEGER NOT NULL,
                    execution_succeeded INTEGER NOT NULL,
                    result_verified INTEGER NOT NULL,
                    initial_failure TEXT NOT NULL DEFAULT '',
                    recovery TEXT NOT NULL DEFAULT '',
                    expensive INTEGER NOT NULL DEFAULT 0,
                    lesson TEXT NOT NULL DEFAULT '',
                    created_at REAL NOT NULL
                );

                CREATE TABLE IF NOT EXISTS audit_log (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    action TEXT NOT NULL,
                    risk TEXT NOT NULL,
                    target_app TEXT NOT NULL DEFAULT '',
                    allowed INTEGER NOT NULL,
                    reason TEXT NOT NULL DEFAULT '',
                    created_at REAL NOT NULL
                );
                """
            )
            conn.execute(
                "INSERT INTO schema_migrations(version, applied_at, description) VALUES (1, ?, ?)",
                (time.time(), "Initial five-tier memory, goals, knowledge, reflections, audit schema"),
            )

        if cur_v < 2:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS reasoning_telemetry (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    level TEXT NOT NULL,
                    local_handled INTEGER NOT NULL,
                    intent_kind TEXT NOT NULL,
                    success INTEGER NOT NULL,
                    verified INTEGER NOT NULL,
                    latency_ms REAL NOT NULL,
                    created_at REAL NOT NULL
                );
                """
            )
            conn.execute(
                "INSERT INTO schema_migrations(version, applied_at, description) VALUES (2, ?, ?)",
                (time.time(), "Added reasoning_telemetry table"),
            )
        row = conn.execute("SELECT value FROM cortex_meta WHERE key='memory_enabled'").fetchone()
        if row is not None:
            self.enabled = row["value"] != "0"
        conn.commit()

    def set_enabled(self, enabled: bool) -> bool:
        with self._lock:
            self.enabled = bool(enabled)
            with self._connect() as conn:
                conn.execute(
                    "INSERT OR REPLACE INTO cortex_meta(key, value) VALUES ('memory_enabled', ?)",
                    ("1" if self.enabled else "0",),
                )
                conn.commit()
            return self.enabled

    # ------------------------------------------------------------------
    # A. Working Memory
    # ------------------------------------------------------------------
    def set_working(
        self,
        key: str,
        content: Any,
        category: str = "context",
        source: str = "cortex",
        confidence: float = 0.9,
        ttl_s: float = 1800.0,
    ) -> bool:
        text = content if isinstance(content, str) else json.dumps(content, ensure_ascii=False, default=str)
        if not self.enabled or is_sensitive(text):
            return False
        now = time.time()
        with self._lock, self._connect() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO working_memory(key, category, content, source, confidence, created_at, expires_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                (key[:80], category[:40], text[:2000], source[:60], max(0.0, min(1.0, float(confidence))), now, now + max(5.0, float(ttl_s))),
            )
            # Keep working memory bounded to 64 active entries
            conn.execute(
                "DELETE FROM working_memory WHERE expires_at < ? OR key NOT IN "
                "(SELECT key FROM working_memory ORDER BY created_at DESC LIMIT 64)",
                (now,),
            )
            conn.commit()
        return True

    def get_working(self, category: str | None = None) -> list[dict[str, Any]]:
        now = time.time()
        with self._lock, self._connect() as conn:
            conn.execute("DELETE FROM working_memory WHERE expires_at < ?", (now,))
            conn.commit()
            if category:
                rows = conn.execute(
                    "SELECT * FROM working_memory WHERE category=? ORDER BY created_at DESC", (category,)
                ).fetchall()
            else:
                rows = conn.execute("SELECT * FROM working_memory ORDER BY created_at DESC").fetchall()
            return [dict(r) for r in rows]

    def get_working_value(self, key: str, default: Any = None) -> Any:
        now = time.time()
        with self._lock, self._connect() as conn:
            row = conn.execute(
                "SELECT content, expires_at FROM working_memory WHERE key=?", (key,)
            ).fetchone()
            if not row or float(row["expires_at"]) < now:
                return default
            return row["content"]

    def clear_working(self) -> int:
        with self._lock, self._connect() as conn:
            cur = conn.execute("DELETE FROM working_memory")
            conn.commit()
            return cur.rowcount

    # ------------------------------------------------------------------
    # B. Episodic Memory
    # ------------------------------------------------------------------
    def record_episode(
        self,
        kind: str,
        summary: str,
        detail: dict[str, Any] | None = None,
        outcome: str = "success",
        source: str = "cortex",
        confidence: float = 0.9,
        verified: bool = False,
    ) -> int | None:
        clean = (summary or "").strip()[:500]
        if not self.enabled or not clean or is_sensitive(clean):
            return None
        det_str = json.dumps(detail or {}, ensure_ascii=False, default=str)[:3000]
        if is_sensitive(det_str):
            det_str = "{}"
        h = _hash("ep:" + kind, f"{clean}|{outcome}|{int(time.time() // 300)}")
        with self._lock, self._connect() as conn:
            cur = conn.execute(
                "INSERT OR IGNORE INTO episodic_memory "
                "(kind, summary, detail_json, outcome, source, confidence, verified, created_at, content_hash) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (kind[:40], clean, det_str, outcome[:32], source[:60], float(confidence), 1 if verified else 0, time.time(), h),
            )
            # Bounded retention: keep most recent 1500 episodes
            conn.execute(
                "DELETE FROM episodic_memory WHERE id NOT IN "
                "(SELECT id FROM episodic_memory ORDER BY created_at DESC LIMIT 1500)"
            )
            conn.commit()
            return cur.lastrowid or None

    def query_episodes(self, query: str = "", kind: str | None = None, limit: int = 8) -> list[dict[str, Any]]:
        qtoks = _tokens(query)
        with self._lock, self._connect() as conn:
            if kind:
                rows = conn.execute(
                    "SELECT * FROM episodic_memory WHERE kind=? ORDER BY created_at DESC LIMIT 250", (kind,)
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM episodic_memory ORDER BY created_at DESC LIMIT 250"
                ).fetchall()
        now = time.time()
        scored = []
        for idx, r in enumerate(rows):
            d = dict(r)
            txt = f"{d['kind']} {d['summary']} {d['outcome']} {d['detail_json']}"
            if is_sensitive(txt):
                continue
            age_h = max(0.0, (now - float(d["created_at"])) / 3600.0)
            recency = 1.0 / (1.0 + age_h / 24.0)
            if not qtoks:
                score = recency + (0.2 if d["verified"] else 0.0)
            else:
                bm = _bm25_score(qtoks, _tokens(txt))
                if bm <= 0.0:
                    continue
                score = bm + 0.35 * recency + (0.15 if d["verified"] else 0.0)
            d["_score"] = round(score, 3)
            scored.append(d)
        scored.sort(key=lambda x: (-x["_score"], -x["created_at"]))
        return scored[:max(1, int(limit))]

    # ------------------------------------------------------------------
    # C. Semantic Memory
    # ------------------------------------------------------------------
    def add_semantic(
        self,
        fact_text: str,
        category: str = "fact",
        key_name: str = "",
        provenance: str = "explicit_user",
        confidence: float = 1.0,
        source: str = "user",
    ) -> tuple[bool, str, int | None]:
        clean = (fact_text or "").strip()[:320]
        if not clean:
            return False, "Nothing to remember.", None
        if is_sensitive(clean) or is_sensitive(key_name):
            return False, "Sensitive credentials, API keys, passwords, OTPs, or payment details are never stored.", None
        if not self.enabled:
            return False, "Memory is currently disabled.", None
        from .recall import subject_value,scope
        if subject_value(clean):
            if not key_name and provenance=="explicit_user":
                key_name="pref:study_subject" if scope(clean)=="general" else "pref:subject_for_"+scope(clean)
        prov = provenance if provenance in ("explicit_user", "inferred", "system") else "inferred"
        conf = max(0.0, min(1.0, float(confidence)))
        h = _hash("sem:" + category + ":" + key_name.lower(), clean)
        now = time.time()
        with self._lock, self._connect() as conn:
            existing = conn.execute("SELECT id, provenance, superseded_by FROM semantic_memory WHERE content_hash=?", (h,)).fetchone()
            if existing and existing["superseded_by"] is not None and prov=="explicit_user":
                conn.execute("update semantic_memory set superseded_by=? where key_name=? and category=? and superseded_by is null and key_name<>''",(existing["id"],key_name,category))
                conn.execute("update semantic_memory set superseded_by=null,updated_at=?,confidence=?,provenance=?,source=? where id=?",(now,conf,prov,source,existing["id"]))
                conn.commit()
                return True,"Remembered.",int(existing["id"])
            if existing:
                # Preserve or upgrade to explicit_user if confirmed by user
                if prov == "explicit_user" and existing["provenance"] != "explicit_user":
                    conn.execute(
                        "UPDATE semantic_memory SET provenance='explicit_user', confidence=?, updated_at=? WHERE id=?",
                        (conf, now, existing["id"]),
                    )
                    conn.commit()
                return False, "Already stored in semantic memory.", int(existing["id"])
            # If key_name provided cleanly (e.g. pref:music_service), supersede prior entry with same explicit key_name
            if key_name:
                old = conn.execute(
                    "SELECT id, provenance FROM semantic_memory WHERE key_name=? AND category=? AND superseded_by IS NULL",
                    (key_name, category),
                ).fetchone()
                cur = conn.execute(
                    "INSERT INTO semantic_memory(category, key_name, fact_text, provenance, confidence, source, created_at, updated_at, content_hash) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (category[:40], key_name[:80], clean, prov, conf, source[:60], now, now, h),
                )
                new_id = int(cur.lastrowid)
                if prov=="explicit_user" and subject_value(clean) and key_name.startswith(("pref:study_subject","pref:subject_for_")):
                    # Earlier 6.1 saves may have no key. Retire only the same intent and scope.
                    for alias in conn.execute("SELECT id,fact_text FROM semantic_memory WHERE key_name='' AND superseded_by IS NULL AND provenance='explicit_user'"):
                        if subject_value(alias["fact_text"]) and scope(alias["fact_text"])==scope(clean):
                            conn.execute("UPDATE semantic_memory SET superseded_by=? WHERE id=?",(new_id,alias["id"]))
                if old and (prov == "explicit_user" or old["provenance"] != "explicit_user"):
                    conn.execute("UPDATE semantic_memory SET superseded_by=? WHERE id=?", (new_id, old["id"]))
            else:
                cur = conn.execute(
                    "INSERT INTO semantic_memory(category, key_name, fact_text, provenance, confidence, source, created_at, updated_at, content_hash) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (category[:40], "", clean, prov, conf, source[:60], now, now, h),
                )
                new_id = int(cur.lastrowid)
            conn.commit()
            return True, "Remembered.", new_id

    def update_semantic(self, record_id: int, new_text: str, category: str | None = None) -> tuple[bool, str]:
        clean = (new_text or "").strip()[:320]
        if not clean or is_sensitive(clean):
            return False, "Invalid or sensitive memory text rejected."
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT * FROM semantic_memory WHERE id=?", (int(record_id),)).fetchone()
            if not row:
                return False, "Memory record not found."
            cat = category or row["category"]
            h = _hash("sem:" + cat + ":" + row["key_name"].lower(), clean)
            conn.execute(
                "UPDATE semantic_memory SET fact_text=?, category=?, provenance='explicit_user', confidence=1.0, updated_at=?, content_hash=? WHERE id=?",
                (clean, cat, time.time(), h, int(record_id)),
            )
            conn.commit()
            return True, "Updated semantic memory record."

    def delete_semantic(self, record_id_or_query: int | str) -> int:
        with self._lock, self._connect() as conn:
            if isinstance(record_id_or_query, int) or str(record_id_or_query).isdigit():
                cur = conn.execute("DELETE FROM semantic_memory WHERE id=?", (int(record_id_or_query),))
            else:
                q = str(record_id_or_query or "").strip().lower()
                if not q:
                    return 0
                if q in ("all", "everything"):
                    cur = conn.execute("DELETE FROM semantic_memory")
                else:
                    cur = conn.execute(
                        "DELETE FROM semantic_memory WHERE lower(fact_text) LIKE ? OR lower(key_name) LIKE ?",
                        (f"%{q}%", f"%{q}%"),
                    )
            conn.commit()
            return cur.rowcount

    def query_semantic(self, query: str = "", category: str | None = None, limit: int = 10, include_superseded: bool = False) -> list[dict[str, Any]]:
        from .recall import norm
        qtoks = _tokens(norm(query))
        with self._lock, self._connect() as conn:
            clauses = [] if include_superseded else ["superseded_by IS NULL"]
            params: list[Any] = []
            if category:
                clauses.append("category=?")
                params.append(category)
            where = ("WHERE " + " AND ".join(clauses)) if clauses else ""
            rows = conn.execute(f"SELECT * FROM semantic_memory {where} ORDER BY updated_at DESC LIMIT 400", params).fetchall()
        scored = []
        for r in rows:
            d = dict(r)
            if is_sensitive(d["fact_text"]):
                continue
            txt = norm(f"{d['category']} {d['key_name']} {d['fact_text']}")
            prov_boost = 0.35 if d["provenance"] == "explicit_user" else 0.0
            if not qtoks:
                score = float(d["confidence"]) + prov_boost
            else:
                bm = _bm25_score(qtoks, _tokens(txt))
                if bm <= 0.0:
                    continue
                score = bm + 0.25 * float(d["confidence"]) + prov_boost
            d["_score"] = round(score, 3)
            scored.append(d)
        scored.sort(key=lambda x: (-x["_score"], -x["updated_at"]))
        return scored[:max(1, int(limit))]

    # ------------------------------------------------------------------
    # D. Procedural Memory
    # ------------------------------------------------------------------
    def record_procedure(
        self,
        task_name: str,
        trigger_pattern: str,
        steps: list[dict[str, Any]] | list[str],
        recovery_for: str = "",
        preconditions: dict[str, Any] | None = None,
        verified: bool = True,
    ) -> int | None:
        if not self.enabled or not verified:
            return None
        tname = (task_name or "").strip()[:80]
        if not tname:
            return None
        steps_s = json.dumps(steps or [], ensure_ascii=False, default=str)[:3000]
        pre_s = json.dumps(preconditions or {}, ensure_ascii=False, default=str)[:1000]
        if is_sensitive(steps_s) or is_sensitive(pre_s):
            return None
        h = _hash("proc:" + tname, f"{trigger_pattern}|{recovery_for}|{steps_s}")
        now = time.time()
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT id, success_count FROM procedural_memory WHERE content_hash=?", (h,)).fetchone()
            if row:
                cnt = int(row["success_count"]) + 1
                conf = min(0.99, 0.75 + 0.04 * cnt)
                conn.execute(
                    "UPDATE procedural_memory SET success_count=?, last_verified_at=?, confidence=?, active=1 WHERE id=?",
                    (cnt, now, round(conf, 3), row["id"]),
                )
                conn.commit()
                return int(row["id"])
            cur = conn.execute(
                "INSERT INTO procedural_memory "
                "(task_name, trigger_pattern, steps_json, recovery_for, preconditions_json, success_count, fail_count, last_verified_at, confidence, active, content_hash) "
                "VALUES (?, ?, ?, ?, ?, 1, 0, ?, 0.78, 1, ?)",
                (tname, (trigger_pattern or tname)[:120], steps_s, recovery_for[:80], pre_s, now, h),
            )
            conn.commit()
            return int(cur.lastrowid)

    def mark_procedure_outcome(self, proc_id: int, succeeded: bool) -> None:
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT success_count, fail_count FROM procedural_memory WHERE id=?", (int(proc_id),)).fetchone()
            if not row:
                return
            sc, fc = int(row["success_count"]), int(row["fail_count"])
            if succeeded:
                sc += 1
            else:
                fc += 1
            rate = sc / max(1, sc + fc)
            active = 0 if (fc >= 3 and rate < 0.4) else 1
            conn.execute(
                "UPDATE procedural_memory SET success_count=?, fail_count=?, last_verified_at=?, confidence=?, active=? WHERE id=?",
                (sc, fc, time.time(), round(rate, 3), active, int(proc_id)),
            )
            conn.commit()

    def find_procedure(self, task_or_error: str, env_app: str = "") -> list[dict[str, Any]]:
        qtoks = _tokens(task_or_error)
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM procedural_memory WHERE active=1 ORDER BY confidence DESC, success_count DESC LIMIT 100"
            ).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            pre = {}
            try:
                pre = json.loads(d.get("preconditions_json") or "{}")
            except Exception:
                pass
            req_app = str(pre.get("app") or "").lower()
            if req_app and env_app and req_app != env_app.lower():
                continue
            txt = f"{d['task_name']} {d['trigger_pattern']} {d['recovery_for']}"
            score = _bm25_score(qtoks, _tokens(txt)) if qtoks else float(d["confidence"])
            if qtoks and score <= 0:
                continue
            d["steps"] = json.loads(d.get("steps_json") or "[]")
            d["preconditions"] = pre
            d["_score"] = round(score * float(d["confidence"]), 3)
            out.append(d)
        out.sort(key=lambda x: (-x["_score"], -x["success_count"]))
        return out[:5]

    # ------------------------------------------------------------------
    # E. Prospective Memory
    # ------------------------------------------------------------------
    def add_prospective(
        self,
        title: str,
        kind: str = "task",
        due_at: float = 0.0,
        context: dict[str, Any] | None = None,
        requires_confirmation: bool = False,
        source: str = "cortex",
    ) -> int | None:
        clean = (title or "").strip()[:240]
        if not self.enabled or not clean or is_sensitive(clean):
            return None
        ctx_s = json.dumps(context or {}, ensure_ascii=False, default=str)[:2000]
        h = _hash("prosp:" + kind, clean)
        now = time.time()
        with self._lock, self._connect() as conn:
            cur = conn.execute(
                "INSERT OR IGNORE INTO prospective_memory "
                "(kind, title, due_at, context_json, requires_confirmation, status, source, created_at, updated_at, content_hash) "
                "VALUES (?, ?, ?, ?, ?, 'pending', ?, ?, ?, ?)",
                (kind[:30], clean, float(due_at or 0.0), ctx_s, 1 if requires_confirmation else 0, source[:60], now, now, h),
            )
            if cur.rowcount == 0:
                conn.execute(
                    "UPDATE prospective_memory SET due_at=?, updated_at=? WHERE content_hash=? AND status='pending'",
                    (float(due_at or 0.0), now, h),
                )
            conn.commit()
            return cur.lastrowid or None

    def get_prospective(self, status: str = "pending", limit: int = 12) -> list[dict[str, Any]]:
        with self._lock, self._connect() as conn:
            if status == "all":
                rows = conn.execute(
                    "SELECT * FROM prospective_memory ORDER BY updated_at DESC LIMIT ?", (int(limit),)
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM prospective_memory WHERE status=? ORDER BY (CASE WHEN due_at=0 THEN 9999999999 ELSE due_at END) ASC, updated_at DESC LIMIT ?",
                    (status, int(limit)),
                ).fetchall()
            return [dict(r) for r in rows]

    def update_prospective_status(self, item_id: int, status: str) -> bool:
        if status not in ("pending", "completed", "dismissed", "snoozed"):
            return False
        with self._lock, self._connect() as conn:
            cur = conn.execute(
                "UPDATE prospective_memory SET status=?, updated_at=? WHERE id=?",
                (status, time.time(), int(item_id)),
            )
            conn.commit()
            return cur.rowcount > 0

    # ------------------------------------------------------------------
    # Telemetry, Audit, Summary, Export & Clear
    # ------------------------------------------------------------------
    def log_reasoning_decision(self, level: str, local_handled: bool, intent_kind: str, success: bool, verified: bool, latency_ms: float) -> None:
        with self._lock, self._connect() as conn:
            conn.execute(
                "INSERT INTO reasoning_telemetry(level, local_handled, intent_kind, success, verified, latency_ms, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                (level[:8], 1 if local_handled else 0, intent_kind[:40], 1 if success else 0, 1 if verified else 0, float(latency_ms), time.time()),
            )
            conn.execute(
                "DELETE FROM reasoning_telemetry WHERE id NOT IN "
                "(SELECT id FROM reasoning_telemetry ORDER BY id DESC LIMIT 1000)"
            )
            conn.commit()

    def reasoning_stats(self) -> dict[str, Any]:
        with self._lock, self._connect() as conn:
            rows = conn.execute("SELECT * FROM reasoning_telemetry ORDER BY id DESC LIMIT 500").fetchall()
        total = len(rows)
        by_level: dict[str, int] = {f"L{i}": 0 for i in range(6)}
        local_cnt = 0
        cloud_cnt = 0
        ok_cnt = 0
        ver_cnt = 0
        ctx_fail = 0
        for r in rows:
            lv = str(r["level"])
            if lv in by_level:
                by_level[lv] += 1
            if r["local_handled"]:
                local_cnt += 1
            else:
                cloud_cnt += 1
            if r["success"]:
                ok_cnt += 1
            if r["verified"]:
                ver_cnt += 1
            if "context" in str(r["intent_kind"]).lower() and not r["success"]:
                ctx_fail += 1
        return {
            "total": total,
            "by_level": by_level,
            "local_count": local_cnt,
            "cloud_count": cloud_cnt,
            "local_pct": round((local_cnt / total) * 100.0, 1) if total else 0.0,
            "success_rate": round((ok_cnt / total) * 100.0, 1) if total else 0.0,
            "verification_rate": round((ver_cnt / total) * 100.0, 1) if total else 0.0,
            "context_resolution_failures": ctx_fail,
        }

    def counts(self) -> dict[str, Any]:
        now = time.time()
        with self._lock, self._connect() as conn:
            w = conn.execute("SELECT COUNT(*) FROM working_memory WHERE expires_at >= ?", (now,)).fetchone()[0]
            e = conn.execute("SELECT COUNT(*) FROM episodic_memory").fetchone()[0]
            s = conn.execute("SELECT COUNT(*) FROM semantic_memory WHERE superseded_by IS NULL").fetchone()[0]
            pr = conn.execute("SELECT COUNT(*) FROM procedural_memory WHERE active=1").fetchone()[0]
            po = conn.execute("SELECT COUNT(*) FROM prospective_memory WHERE status='pending'").fetchone()[0]
            g = conn.execute("SELECT COUNT(*) FROM goals WHERE status='active'").fetchone()[0]
            kd = conn.execute("SELECT COUNT(*) FROM knowledge_docs").fetchone()[0]
        return {
            "enabled": self.enabled,
            "working": int(w),
            "episodic": int(e),
            "semantic": int(s),
            "procedural": int(pr),
            "prospective": int(po),
            "goals_active": int(g),
            "knowledge_docs": int(kd),
        }

    def export_all(self) -> dict[str, Any]:
        with self._lock, self._connect() as conn:
            return {
                "exported_at": dt.datetime.now().isoformat(timespec="seconds"),
                "counts": self.counts(),
                "working": [dict(r) for r in conn.execute("SELECT * FROM working_memory ORDER BY created_at DESC").fetchall()],
                "episodic": [dict(r) for r in conn.execute("SELECT * FROM episodic_memory ORDER BY created_at DESC LIMIT 200").fetchall()],
                "semantic": [dict(r) for r in conn.execute("SELECT * FROM semantic_memory WHERE superseded_by IS NULL ORDER BY updated_at DESC").fetchall()],
                "procedural": [dict(r) for r in conn.execute("SELECT * FROM procedural_memory ORDER BY confidence DESC").fetchall()],
                "prospective": [dict(r) for r in conn.execute("SELECT * FROM prospective_memory ORDER BY updated_at DESC").fetchall()],
            }

    def clear_all(self, tier: str = "all") -> str:
        t = (tier or "all").lower().strip()
        table_map = {
            "working": ("working_memory",),
            "episodic": ("episodic_memory",),
            "semantic": ("semantic_memory",),
            "procedural": ("procedural_memory",),
            "prospective": ("prospective_memory",),
            "all": ("working_memory", "episodic_memory", "semantic_memory", "procedural_memory", "prospective_memory"),
        }
        targets = table_map.get(t)
        if not targets:
            return f"Unknown memory tier '{tier}'."
        with self._lock, self._connect() as conn:
            for tbl in targets:
                conn.execute(f"DELETE FROM {tbl}")
            conn.commit()
        return f"Cleared {t} CORTEX memory."

