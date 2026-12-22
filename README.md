# JARVIS Desktop

JARVIS is a Windows assistant for controlling apps, navigating the desktop and managing music with voice commands.

**Version 6.5 · Release preparation**  
This repository contains project documentation and Git exclusions. The application source and installer are pending review.

## Example commands

- “Open Paint and draw a blue rectangle.”
- “Open Apple Music and shuffle my playlist.”
- “Move the active window to the left.”

These examples describe intended workflows. They still need testing on a clean Windows installation.

## Privacy and control

Desktop automation can interact with whatever is visible in the active window. Close sensitive windows before testing. Use a blank document for mouse and keyboard tests, and verify the destination before sending a message.

Keep API keys, personal settings, recordings and session history on your own computer. Review what each AI provider receives before enabling voice or screen access.

## Before releasing 6.5

- [ ] Review the source and third-party licenses. Scan staged files for secrets and personal data.
- [ ] Provide a configuration template and first-run setup for each user's own keys.
- [ ] Test cancellation, foreground window checks and confirmation before sending messages.
- [ ] Verify installation, startup and removal on a clean Windows account.
- [ ] Add setup instructions, screenshots and a short demo using sample data.
