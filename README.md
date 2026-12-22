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

## Try the Python backend on Windows

This is a development setup for Mark II. The Fusion desktop executable still needs a separate build.

1. Use a fresh checkout and a supported Python version (3.11–3.13). Start with Python 3.11 for compatibility.
2. Open `backend` and run `install.bat`. It creates a virtual environment, installs dependencies and offers optional speech downloads. NVIDIA detection also triggers GPU dependency installation.
3. Press Enter to skip provider setup or enter a key at the hidden prompt. The replacement setup wizard creates a **plaintext** local `.env` only if one does not already exist. Run `JARVIS Setup.bat` to revisit setup.
4. Run `Start JARVIS.bat` for the console with microphone, HUD and phone remote disabled. Use Ctrl+C to stop. This is a live assistant with desktop tools, not an isolated demo.

The installer checks dependency consistency and launcher imports. It does not verify provider access or full desktop operation. The original `main.py` has different defaults from the console shortcut.

## Before packaging Fusion

Recover the Windows build commands, embedded resource names, test suite and missing `backend/jarvis/web` assets for the HUD and phone remote. Verify the launcher against the backend folder and compare the reconstructed files with the originals. Test installation and removal on a clean Windows account.

## Attribution

The supplied Mark II code carries the [MIT notice from archibuildstudio](backend/LICENSE). Preserve the notice with distributed copies. The separately downloaded Hey Jarvis model is identified by the supplied notice as CC BY-NC-SA 4.0 (non-commercial). It is not bundled here.

## Privacy and device access

- Keep provider keys in the local profile. The backend resolves `.env` and `settings.toml` relative to `FUSION632_PROFILE` or its default root. Never commit real credentials or pairing data.
- The YPT tablet check now reads `JARVIS_YPT_DEVICE_SHA256` from the local environment. An absent or malformed value fails the device match. The original device fingerprint is excluded.
- Review microphone, screen capture and provider settings before use. Keep remote access off until pairing, authentication and network exposure have been tested.
- Test cancellation, wrong-window protection and message confirmation with synthetic data before using personal accounts.

## Snapshot provenance

The 146 source files were reconstructed from a PowerShell text export. Paths use forward slashes and line endings use LF. Windows-1252 decoding artifacts were reversed in 51 files. The snapshot is not a byte-for-byte archive.
