# NALA Background Mode & Auto-Startup Guide

## Overview

NALA supports background mode with automatic startup on PC boot and wake-word detection. The assistant runs silently in the background and only shows the UI when you say the wake word.

## Features

### 1. Background Mode (Default)

- NALA starts hidden when you run it
- The window is minimized to the system tray
- It consumes minimal resources while listening for the wake word
- Audio is continuously monitored for voice detection

### 2. Wake Word Detection

- Primary wake words: "Hi NALA", "Hey NALA", "Hii NALA", "Nala"
- When detected, the main UI window automatically appears
- You can interact normally with NALA
- The window can be hidden again by closing it

### 3. Auto-Startup on PC Boot

- Automatically start NALA when Windows starts up
- Runs in background mode by default
- No user interaction is needed after initial setup

## Usage

### Option 1: Foreground Mode (Normal)

Run NALA with the UI visible immediately:

```bash
python main.py --foreground
```

Or double-click `run_nala.bat` or `run_nala.ps1`.

### Option 2: Background Mode (Default)

Run NALA hidden in the background:

```bash
python main.py
```

NALA starts listening for the wake word. Say "Hi NALA" to bring up the window.

### Option 3: Enable Auto-Startup

Register NALA to start automatically on PC boot.

Using Batch Script:

- Double-click `enable_autostart.bat`

Using PowerShell Script:

- Right-click `enable_autostart.ps1`
- Select "Run with PowerShell"

Using Command Line:

```bash
python main.py --enable-startup
```

### Option 4: Disable Auto-Startup

Remove NALA from auto-startup.

Using Batch Script:

- Double-click `disable_autostart.bat`

Using Command Line:

```bash
python main.py --disable-startup
```

## Command-Line Arguments

| Argument | Effect |
| --- | --- |
| (none) | Start in background mode (hidden) |
| `--foreground` | Start with the UI visible immediately |
| `--enable-startup` | Enable auto-startup on PC boot |
| `--disable-startup` | Disable auto-startup on PC boot |

Examples:

```bash
# Start normally in background mode
python main.py

# Start with UI visible
python main.py --foreground

# Start hidden and enable auto-startup for future boots
python main.py --enable-startup

# Start visible and disable auto-startup
python main.py --foreground --disable-startup
```

## How It Works

### Background Mode Architecture

1. Startup Phase
   - NALA connects to the Gemini API
   - Loads configuration and memory
   - Initializes the audio input stream
   - Hides the UI window

2. Listening Phase
   - Continuously monitors microphone input
   - Uses speech detection to identify when you are speaking
   - Buffers audio chunks for analysis
   - Runs lightweight wake-word detection every ~2 seconds

3. Wake Word Detection
   - When audio contains speech, it is analyzed by Gemini
   - The system checks whether the detected speech contains the wake word
   - If detected, it shows the UI window and activates full listening mode

4. Active Conversation
   - Once the UI is visible, NALA works normally
   - Full audio is sent to the AI model
   - You can interact as usual
   - Closing the window returns to background mode

### Files Modified/Created

New files:

- `startup_manager.py` - Handles Windows Registry for auto-startup
- `wake_word_detector.py` - Implements wake-word detection
- `enable_autostart.bat` - Helper script to enable auto-startup
- `disable_autostart.bat` - Helper script to disable auto-startup
- `enable_autostart.ps1` - PowerShell version of the enable script

Modified files:

- `main.py` - Added background mode support and auto-startup options
- `ui.py` - Added `show_window()` and `hide_window()` methods

## Performance Considerations

Background mode benefits:

- Minimal CPU usage when not actively listening
- Minimal memory footprint
- No UI updates or rendering while hidden
- Instant wake-up when the wake word is detected

Wake word detection:

- Checked every ~2 seconds (configurable)
- Only sends audio to the API if speech is detected
- Uses audio-level thresholds to reduce API calls

## Troubleshooting

### Wake Word Not Detected

- Ensure your microphone is working properly
- Try speaking more clearly
- Check if NALA is in background mode and see minimal console output
- Verify the wake word is exactly: "Hi NALA", "Hey NALA", or "Nala"

### Auto-Startup Not Working

1. Check whether Windows allows startup:
   - Open Settings → Apps → Startup
   - Look for "NALA" in the list
   - Ensure it is turned ON

2. Check the registry entry:
   - Press `Win+R`, type `regedit`
   - Navigate to: `HKEY_CURRENT_USER\Software\Microsoft\Windows\CurrentVersion\Run`
   - Look for the "NALA" entry

3. Re-enable auto-startup:
   - Run `enable_autostart.bat` again

### High CPU Usage

- Close unnecessary applications
- Check whether your microphone is working correctly
- Restart NALA
- In background mode, CPU should be very low (< 5%)

### Audio Issues

- Check microphone input in Windows Sound settings
- Test with another application
- Restart NALA
- Ensure audio is not muted in the main NALA window

## Advanced Configuration

### Changing Wake Words

Edit the wake words list in `main.py` (around line 980):

```python
self.wake_word_detector = WakeWordDetector(
    api_key=_get_api_key(),
    wake_words=["hi nala", "hey nala", "hii nala", "nala", "yo nala"]
)
```

### Adjusting Detection Interval

Edit the check interval in `main.py` (around line 805):

```python
check_interval = 2  # Change from 2 seconds to your preferred interval
```

### Adjusting Speech Sensitivity

Edit the threshold in `main.py` (around line 518):

```python
self.speech_detector = SimpleSpeechDetector(threshold_db=-40)  # Lower = more sensitive
```

## Security Notes

- NALA runs with elevated privileges when auto-started
- All audio is processed according to your API key settings
- Consider disabling auto-startup on shared computers
- Your memory data is stored locally in the `memory/` folder

## Future Enhancements

Potential improvements for future versions:

- System tray icon with right-click menu
- Custom wake word configuration UI
- Audio recording toggle for background mode
- Wake-word timeout (return to background after idle period)
- Multiple wake-word profiles
- Activity logging for background mode

## Support

If you encounter issues:

1. Check the console output for error messages
2. Verify your API key is set correctly
3. Ensure your internet connection is stable
4. Check Windows Firewall settings
5. Try running in foreground mode to isolate issues
