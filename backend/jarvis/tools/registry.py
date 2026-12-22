"""Tool registry: turns plain Python functions into AI-callable tools.

    @tool(core=True)
    def set_volume(level: int) -> str:
        '''Set the speaker volume.

        Args:
            level: 0-100
        '''

Type hints + the docstring become the JSON schema sent to Gemini / Ollama.
"""
from __future__ import annotations

import inspect
import json
import logging
import re
import time
import types
import typing
from dataclasses import dataclass

log = logging.getLogger("tools")

MAX_RESULT_CHARS = 6000

# Observation tools have no side effects, so a transient failure is safe to retry once.
SAFE_RETRY = frozenset({
    "describe_screen", "list_screens", "take_screenshot",
    "list_open_windows", "apple_music_now_playing",
})
PERMANENT_ERRORS = (ValueError, TypeError, KeyError, AttributeError, IndexError, NotImplementedError)


@dataclass
class Tool:
    name: str
    func: typing.Callable
    description: str
    parameters: dict | None
    core: bool
    signature: inspect.Signature
    hints: dict


TOOLS: dict[str, Tool] = {}
_listeners: list = []


def on_call(callback) -> None:
    """callback(name, args, result) after every tool call (used for HUD/phone updates)."""
    _listeners.append(callback)


def _parse_doc(doc: str) -> tuple[str, dict]:
    doc = inspect.cleandoc(doc or "")
    params: dict[str, str] = {}
    desc_lines, in_args, current = [], False, None
    for line in doc.splitlines():
        s = line.strip()
        if re.match(r"^(Args|Arguments|Parameters):\s*$", s):
            in_args = True
            continue
        if in_args:
            if re.match(r"^(Returns?|Raises|Example[s]?):\s*$", s):
                in_args = False
                continue
            m = re.match(r"^(\w+)\s*(\([^)]*\))?\s*:\s*(.*)$", s)
            if m and line.startswith((" ", "\t")):
                current = m.group(1)
                params[current] = m.group(3).strip()
            elif current and s:
                params[current] += " " + s
        else:
            desc_lines.append(s)
    desc = " ".join(l for l in desc_lines if l).strip()
    return desc, params


def _schema(ann) -> dict:
    if ann is inspect.Parameter.empty or ann is typing.Any:
        return {"type": "string"}
    origin = typing.get_origin(ann)
    args = typing.get_args(ann)
    if origin in (typing.Union, types.UnionType):
        real = [a for a in args if a is not type(None)]
        return _schema(real[0]) if real else {"type": "string"}
    if origin is typing.Literal:
        vals = list(args)
        if all(isinstance(v, str) for v in vals):
            return {"type": "string", "enum": vals}
        if all(isinstance(v, int) for v in vals):
            return {"type": "integer", "enum": vals}
    if origin in (list, typing.List):
        return {"type": "array", "items": _schema(args[0]) if args else {"type": "string"}}
    if ann is bool:
        return {"type": "boolean"}
    if ann is int:
        return {"type": "integer"}
    if ann is float:
        return {"type": "number"}
    if ann in (list,):
        return {"type": "array", "items": {"type": "string"}}
    if ann in (dict,):
        return {"type": "object"}
    return {"type": "string"}


def tool(core: bool = False, name: str | None = None):
    def deco(fn):
        tname = name or fn.__name__
        sig = inspect.signature(fn)
        try:
            hints = typing.get_type_hints(fn, include_extras=False)
        except Exception:
            hints = {}
        desc, pdocs = _parse_doc(fn.__doc__ or "")
        props, required = {}, []
        for pname, p in sig.parameters.items():
            if p.kind in (p.VAR_POSITIONAL, p.VAR_KEYWORD):
                continue
            sch = dict(_schema(hints.get(pname, p.annotation)))
            if pdocs.get(pname):
                sch["description"] = pdocs[pname]
            props[pname] = sch
            if p.default is inspect.Parameter.empty:
                required.append(pname)
        params = None
        if props:
            params = {"type": "object", "properties": props}
            if required:
                params["required"] = required
        TOOLS[tname] = Tool(tname, fn, desc or tname.replace("_", " "), params, core, sig, hints)
        fn.tool_name = tname
        return fn
    return deco


# --------------------------------------------------------------------------
# Schemas for the AI providers
# --------------------------------------------------------------------------

def gemini_declarations(core_only: bool = False, query: str = "") -> list[dict]:
    selected = _select_tools(query, core_only=core_only) if query and not core_only else [
        t for t in TOOLS.values() if not (core_only and not t.core)
    ]
    out = []
    for t in selected:
        d = {"name": t.name, "description": t.description}
        if t.parameters:
            d["parameters"] = t.parameters
        out.append(d)
    return out


def ollama_tools(core_only: bool = True, query: str = "") -> list[dict]:
    selected = _select_tools(query, core_only=core_only) if query and not core_only else [
        t for t in TOOLS.values() if not (core_only and not t.core)
    ]
    out = []
    for t in selected:
        out.append({"type": "function", "function": {
            "name": t.name, "description": t.description,
            "parameters": t.parameters or {"type": "object", "properties": {}},
        }})
    return out


_DOMAIN_HINTS: dict[str, tuple[str, ...]] = {
    "mouse": ("move_mouse", "click_at", "mouse_click", "mouse_button", "mouse_drag", "mouse_path", "scroll"),
    "paint": ("open_app", "locate_on_screen", "inspect_window_ui", "click_at", "mouse_click", "mouse_button", "mouse_drag", "mouse_path", "move_mouse"),
    "draw": ("locate_on_screen", "inspect_window_ui", "click_at", "mouse_click", "mouse_button", "mouse_drag", "mouse_path", "move_mouse"),
    "screen": ("observe_desktop", "act_on_screen_reference", "list_screens", "identify_screens", "move_mouse_to_screen", "move_window_to_screen", "snap_window", "side_by_side", "describe_screen", "locate_on_screen"),
    "youtube": ("observe_desktop", "act_on_screen_reference", "open_website", "play_music", "press_keys"),
    "second": ("observe_desktop", "act_on_screen_reference", "inspect_window_ui", "locate_on_screen", "click_at"),
    "first": ("observe_desktop", "act_on_screen_reference", "inspect_window_ui", "locate_on_screen", "click_at"),
    "third": ("observe_desktop", "act_on_screen_reference", "inspect_window_ui", "locate_on_screen", "click_at"),
    "result": ("observe_desktop", "act_on_screen_reference", "inspect_window_ui", "locate_on_screen", "click_at"),
    "video": ("observe_desktop", "act_on_screen_reference", "open_website", "play_music"),
    "previous": ("switch_to_previous_app", "observe_desktop", "act_on_screen_reference", "media_control"),
    "music": ("play_music", "apple_music_now_playing", "apple_music_shuffle", "media_control", "set_volume"),
    "song": ("play_music", "apple_music_now_playing", "apple_music_shuffle", "media_control", "recall_context"),
    "memory": ("remember", "forget", "list_memories", "recall_context", "memory_control"),
    "note": ("take_note", "read_notes"),
    "list": ("add_to_list", "remove_from_list", "clear_list", "read_list"),
    "timer": ("set_timer", "set_alarm", "set_reminder", "list_timers_and_reminders", "cancel_timer_or_reminder"),
    "remind": ("set_reminder", "list_timers_and_reminders", "cancel_timer_or_reminder", "recall_context"),
    "study": ("study_timer", "study_add_task", "study_log_mock", "study_summary", "study_export"),
    "jee": ("study_timer", "study_add_task", "study_log_mock", "study_summary", "study_export"),
    "mock": ("study_log_mock", "study_summary", "study_export"),
    "routine": ("run_routine", "save_routine", "list_routines", "delete_routine"),
    "morning": ("run_routine", "daily_briefing", "get_weather"),
    "night": ("run_routine", "daily_briefing", "set_alarm"),
    "diag": ("run_diagnostics",),
    "health": ("run_diagnostics", "get_system_status"),
    "window": ("list_open_windows", "window_action", "minimize_all_windows", "inspect_window_ui", "move_window_to_screen", "snap_window"),
    "file": ("read_file", "search_files", "open_file_or_folder"),
    "web": ("web_search", "read_webpage", "get_weather", "get_news", "open_website"),
    "clip": ("get_clipboard", "set_clipboard"),
    "click": ("observe_desktop", "act_on_screen_reference", "click_at", "click_on_screen", "inspect_window_ui"),
    "type": ("type_text", "press_keys", "inspect_window_ui"),
    "press": ("press_keys", "media_control"),
    "folder": ("observe_desktop", "act_on_screen_reference", "open_file_or_folder"),
    "play": ("observe_desktop", "act_on_screen_reference", "play_music", "media_control"),
    "pause": ("media_control",),
    "resume": ("media_control",),
    "app": ("open_app", "close_app", "window_action", "list_open_windows", "switch_to_previous_app"),
}

BASE_AGENT_TOOLS = frozenset({
    "open_app",
    "window_action",
    "list_open_windows",
    "observe_desktop",
    "act_on_screen_reference",
    "switch_to_previous_app",
    "play_music",
    "media_control",
    "web_search",
    "remember",
})


def _select_tools(query: str, core_only: bool = False) -> list[Tool]:
    """Select lean essential tools plus query-relevant tools to minimize cloud prompt tokens & boost accuracy."""
    if core_only:
        return [t for t in TOOLS.values() if t.core]
    q = (query or "").lower()
    stop = {"the", "a", "an", "on", "in", "at", "to", "for", "of", "is", "it", "my", "this", "that", "one", "and"}
    words = {w for w in re.findall(r"[a-z0-9_]{3,}", q) if w not in stop}
    hint_names: set[str] = set()
    for trigger, tnames in _DOMAIN_HINTS.items():
        if trigger in q:
            hint_names.update(tnames)
    desc_names: set[str] = set()
    for t in TOOLS.values():
        if t.name in BASE_AGENT_TOOLS or t.name in hint_names:
            continue
        blob = f"{t.name} {t.description}".lower().replace("_", " ")
        if any(w in blob for w in words):
            desc_names.add(t.name)
    # Order matters before slicing: essential agent tools FIRST, then domain hints, then description matches
    ordered: list[Tool] = []
    for bucket in (BASE_AGENT_TOOLS, hint_names, desc_names):
        for t in TOOLS.values():
            if t.name in bucket and t not in ordered:
                ordered.append(t)
    return ordered[:18]


# --------------------------------------------------------------------------
# Calling
# --------------------------------------------------------------------------

def _coerce(value, ann):
    if value is None:
        return None
    origin = typing.get_origin(ann)
    if origin in (typing.Union, types.UnionType):
        real = [a for a in typing.get_args(ann) if a is not type(None)]
        return _coerce(value, real[0]) if real else value
    try:
        if ann is bool:
            if isinstance(value, str):
                return value.strip().lower() in ("true", "yes", "1", "y", "on")
            return bool(value)
        if ann is int:
            if isinstance(value, str):
                m = re.search(r"-?\d+(\.\d+)?", value)
                return int(float(m.group())) if m else value
            return int(value)
        if ann is float:
            return float(value)
        if ann is str and not isinstance(value, str):
            return str(value)
        if origin in (list, typing.List) and isinstance(value, str):
            try:
                v = json.loads(value)
                return v if isinstance(v, list) else [value]
            except Exception:
                return [x.strip() for x in value.split(",") if x.strip()]
    except (TypeError, ValueError):
        pass
    return value


def call(name: str, args: dict | None = None) -> str:
    t = TOOLS.get(name)
    if t is None:
        return json.dumps({"error": f"Unknown tool '{name}'"})
    args = dict(args or {})
    kwargs = {}
    for pname, p in t.signature.parameters.items():
        if pname in args:
            kwargs[pname] = _coerce(args[pname], t.hints.get(pname, p.annotation))
    missing = [p for p, prm in t.signature.parameters.items()
               if prm.default is inspect.Parameter.empty and p not in kwargs
               and prm.kind not in (prm.VAR_POSITIONAL, prm.VAR_KEYWORD)]
    if missing:
        return json.dumps({"error": f"Missing argument(s): {', '.join(missing)}"})
    log.info("tool %s %s", name, json.dumps(kwargs, ensure_ascii=False, default=str)[:300])
    result = None
    for attempt in (0, 1):
        try:
            result = t.func(**kwargs)
            break
        except Exception as e:  # tools must never crash the brain
            if attempt == 0 and name in SAFE_RETRY and not isinstance(e, PERMANENT_ERRORS):
                log.warning("tool %s failed, retrying once: %s", name, e)
                time.sleep(0.4)
                continue
            log.warning("tool %s failed: %s", name, e, exc_info=True)
            result = {"error": f"{type(e).__name__}: {e}"}
            break
    if isinstance(result, str):
        text = result
    else:
        text = json.dumps(result, ensure_ascii=False, default=str)
    if len(text) > MAX_RESULT_CHARS:
        text = text[:MAX_RESULT_CHARS] + " ...[truncated]"
    for cb in list(_listeners):
        try:
            cb(name, kwargs, text)
        except Exception:
            pass
    return text

