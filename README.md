# JARVIS Desktop · Fusion 6.5.1

Windows desktop assistant with a C# / WPF interface and a Python backend for voice input, music controls and desktop automation.

**Private Windows preview** · Get the [Windows review build](https://github.com/anantrajsingh764-hue/JARVIS-Desktop/actions/workflows/windows-review.yml) artifact from a successful run, extract the ZIP and launch JARVIS-Setup.exe. This is an unsigned online installer. Leave backend preparation selected, then open JARVIS Fusion from Start. If dependency setup stops, run Prepare backend from Start and review its output.

The installer puts the app under your local Programs directory. Generated environments, settings and credentials remain after uninstall. The optional speech models can be large. The Opensky integration is disabled because the original worker was missing. The three web views are simplified replacements.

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

## Build and test

Run **Build Windows.cmd** from a checkout on Windows x64 with .NET Framework 4.8 developer tools, Windows SDK, Windows Runtime interop and Inno Setup 6. The output is `out/JARVIS-Setup.exe`. Windows CI checks Python syntax, compiles the desktop client and tests a silent installation, mock provider setup and removal. These checks skip network dependency setup, microphone input, desktop automation and live provider calls. Test those separately before release.

## Attribution

The supplied Mark II code carries the [MIT notice from archibuildstudio](backend/LICENSE). Preserve the notice with distributed copies. The separately downloaded Hey Jarvis model is identified by the supplied notice as CC BY-NC-SA 4.0 (non-commercial). It is not bundled here.

## Privacy and device access

- Keep provider keys in the local profile. The backend resolves `.env` and `settings.toml` relative to `FUSION632_PROFILE` or its default root. Never commit real credentials or pairing data.
- The YPT tablet check now reads `JARVIS_YPT_DEVICE_SHA256` from the local environment. An absent or malformed value fails the device match. The original device fingerprint is excluded.
- Review microphone, screen capture and provider settings before use. Keep remote access off until pairing, authentication and network exposure have been tested.
- Test cancellation, wrong-window protection and message confirmation with synthetic data before using personal accounts.

## Snapshot provenance

The 147 original source entries were reconstructed from a PowerShell text export. Paths use forward slashes and line endings use LF. Windows-1252 decoding artifacts were reversed in 51 files. The snapshot is not a byte-for-byte archive.
