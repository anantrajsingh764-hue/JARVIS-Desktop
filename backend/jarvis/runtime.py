"""Shared handle to the running JARVIS instance (set once at startup).

Tools use `runtime.J` to reach the event bus, the voice, the AI clients and settings.
"""
J = None  # type: ignore  # -> jarvis.app.Jarvis


def settings():
    if J is None:
        from .config import load_settings
        return load_settings()
    return J.settings

