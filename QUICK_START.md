# NALA Background Mode - Quick Start

## Default Behavior

NALA now runs in background mode by default:

- ✅ Starts hidden (minimized)
- ✅ Listens for the wake word "Hi NALA"
- ✅ Shows the UI window when the wake word is detected
- ✅ Returns to the background when the window is closed

## First Time Setup

### 1. Enable Auto-Startup (Optional)

Run this to make NALA start automatically on every PC boot:

```bash
double-click enable_autostart.bat
```

Or:

```bash
python main.py --enable-startup
```

### 2. Start NALA

```bash
python main.py
```

Or double-click `run_nala.bat`.

## Usage

| What You Want | Command |
| --- | --- |
| Start in background (default) | `python main.py` |
| Start with UI visible | `python main.py --foreground` |
| Enable auto-startup | `python main.py --enable-startup` |
| Disable auto-startup | `python main.py --disable-startup` |

## Wake Word

Say any of these to bring up NALA:

- "Hi NALA"
- "Hey NALA"
- "Hii NALA"
- "Nala"

The window appears and you can start talking to NALA normally.

## Close NALA

To hide NALA back to background mode:

- Close the window (click the X button)

To completely exit:

- Run `python main.py --disable-startup` (optional)
- Close the window
- Press Ctrl+C in the terminal or console

## Troubleshooting

### Wake word not working?

- Make sure your microphone is on and working
- Speak clearly and naturally
- Check that NALA is running and that you see console output

### Auto-startup not working?

- Run `python main.py --enable-startup` again
- Check Settings → Apps → Startup → NALA (it should be ON)

### Want to go back to always-visible mode?

- Run `python main.py --foreground` instead

## Files

- `enable_autostart.bat` - Enable startup at boot
- `disable_autostart.bat` - Disable startup at boot
- `enable_autostart.ps1` - PowerShell version of enable
- `BACKGROUND_MODE_GUIDE.md` - Full documentation
- `startup_manager.py` - Auto-startup manager
- `wake_word_detector.py` - Wake word detection

That is it. Enjoy your always-on NALA assistant.
