"""Optional first-run provider setup for the Mark II backend."""
import getpass
import os
from pathlib import Path
import sys
import warnings

NAMES = ("GEMINI_API_KEY", "OPENROUTER_API_KEY", "DEEPSEEK_API_KEY",
         "DASHSCOPE_API_KEY", "OPENAI_API_KEY")


def main():
    root = Path(os.environ.get("FUSION632_PROFILE") or Path(__file__).resolve().parent)
    target = root / ".env"
    if target.exists():
        print("Existing .env preserved. Edit it locally to change provider keys.")
        return 0
    print("Optional provider setup. A key will be stored in plain text in", target)
    print("Keep this file private. Press Enter to skip.")
    for i, name in enumerate(NAMES, 1):
        print(i, name)
    choice = input("Provider number: ").strip()
    if not choice:
        return 0
    if choice not in {str(i) for i in range(1, len(NAMES) + 1)}:
        print("Invalid selection. No key saved.")
        return 1
    with warnings.catch_warnings():
        warnings.simplefilter("error", getpass.GetPassWarning)
        key = getpass.getpass("API key (hidden): ").strip()
    if not key:
        return 0
    if any(c.isspace() or not c.isprintable() or c in "'\"" for c in key):
        print("Invalid key format. No key saved.")
        return 1
    root.mkdir(parents=True, exist_ok=True)
    with target.open("x", encoding="utf-8") as stream:
        stream.write(NAMES[int(choice) - 1] + "=" + key + "\n")
    print("Saved locally. Keep .env out of source control.")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, EOFError, KeyboardInterrupt, getpass.GetPassWarning):
        print("Setup stopped. Check the local profile before retrying.")
        sys.exit(1)
