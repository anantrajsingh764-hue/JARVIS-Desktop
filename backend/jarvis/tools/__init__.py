from .registry import TOOLS, call, gemini_declarations, ollama_tools, on_call, tool  # noqa: F401


def load_all() -> None:
    """Import every tool module so their @tool functions register themselves."""
    from . import apps, briefing, diagnostics, files, media, productivity, routines, screen_agent, screens, study, system, web  # noqa: F401
    from .. import voices  # noqa: F401  (voice tools)

