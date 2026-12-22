# JARVIS Desktop · Fusion 6.5.1

Windows desktop assistant with a C# / WPF interface and a Python backend for voice input, music controls and desktop automation.

**Source review only.** This snapshot has no installer. It has not been built or run on a clean machine.

## How the parts fit together

| Location | Role |
| --- | --- |
| `Main.cs` and the XAML files | Windows launcher, interface and resource loading |
| `bridge.py` | Connects the desktop process to Python and loads packaged modules |
| `backend/jarvis/` | Configuration, audio, app control and remote pairing |
| `engine63/` | Fusion modules for planning, verification, device controls and study tools |

## What is missing

The launcher checks for a separate Mark II directory containing `main.py`, `jarvis/app.py` and `.venv/Scripts/python.exe`. The export includes the packaged backend but lacks the Mark II entry point. Recreate the virtual environment locally from reviewed dependencies.

Before building, recover the original build commands and embedded resource names, dependency manifest, required assets and test suite. Confirm whether empty package initializers were omitted by the text export. Compare with the original source before tagging a release.

## Privacy and device access

- Keep provider keys in the local profile. The backend resolves `.env` and `settings.toml` relative to `FUSION632_PROFILE` or its default root. Never commit real credentials or pairing data.
- The YPT tablet check now reads `JARVIS_YPT_DEVICE_SHA256` from the local environment. An absent or malformed value fails the device match. The original device fingerprint is excluded.
- Review microphone, screen capture and provider settings before use. Keep remote access off until pairing, authentication and network exposure have been tested.
- Test cancellation, wrong-window protection and message confirmation with synthetic data before using personal accounts.

## Snapshot provenance

The 146 source files were reconstructed from a PowerShell text export. Paths use forward slashes and line endings use LF. Windows-1252 decoding artifacts were reversed in 51 files. The snapshot is not a byte-for-byte archive.
