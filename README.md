<div align="center">

# Jot

**Gemini 3.5 Transcribe demo for Windows and Linux. Hold a key. Speak. It types.**

Cross-platform port of [google-gemini/jot-gemini-transcribe-macOS](https://github.com/google-gemini/jot-gemini-transcribe-macOS).

<sub>Apache 2.0 licensed · Based on work by Ammaar Reshi</sub>

</div>

This is not an officially supported Google product.

---

## What it is

Hold **Right Ctrl**, say the thing, let go. A moment later your words land in whatever app you were using — punctuated, filler words removed, cleaned up. No window to switch to, no transcript to copy.

It runs from the system tray with a pill HUD at the bottom of your screen while you talk, plus a History window so nothing is ever lost.

## The three gestures

| Gesture | What happens |
| --- | --- |
| **Hold Right Ctrl** | Records while held. Release and the text lands at your cursor. |
| **Right Ctrl + tap Space** | Hands-free: keeps recording after you let go. Press Right Ctrl again to finish. |
| **Esc** | Cancels the current dictation. |

The key is rebindable in Settings → General (Right Ctrl, Right Alt, Scroll Lock, or Pause).

## Install

### Requirements

- Python 3.10+
- A microphone
- A [Gemini API key](https://aistudio.google.com/apikey) with access to `gemini-3.5-transcribe`

### Linux

```bash
# System dependencies (Debian/Ubuntu)
sudo apt install python3-pip python3-venv python3-dev portaudio19-dev libxcb-cursor0 libegl1

git clone https://github.com/QuarkOS/jot-gemini-transcribe-linux-windows.git
cd jot-gemini-transcribe-linux-windows
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"

# Run
python -m jot
```

`python3-dev` is required on Linux so `pynput` can build its `evdev` dependency. `libegl1` and `libxcb-cursor0` are required for PyQt6 to start.

On Linux, you may need to grant your session permission to capture global keyboard events. If hotkeys do not work under Wayland, try an X11 session or a compositor that supports global shortcuts.

### Windows

```powershell
git clone https://github.com/QuarkOS/jot-gemini-transcribe-linux-windows.git
cd jot-gemini-transcribe-linux-windows
python -m venv .venv
.venv\Scripts\activate
pip install -e ".[dev]"

# Run
python -m jot
```

Run from a normal user session (not as Administrator) so paste simulation works correctly in other apps.

## Setup

First launch walks you through:

1. **Paste a Gemini API key** — stored in your OS keychain (Windows Credential Locker / Linux Secret Service).
2. **Learn the hotkey** — Right Ctrl by default.
3. **Try a dictation** — hold the key and speak.

**Cost:** you pay Google for what you dictate at [Gemini API pricing](https://ai.google.dev/pricing). Jot itself is free.

## How it works

```
Right Ctrl down → capture (WAV on disk) → key up → FLAC → Gemini transcribe
                                                                    │
   cursor ◀─ paste (Ctrl+V + clipboard restore) ◀─ [optional tone pass] ─┘
                                                    │
                                              History (SQLite)
```

Core logic mirrors the original macOS `JotCore` package:

- **HotkeyEngine** — global hotkey via pynput with hold/lock/cancel grammar
- **AudioEngine** — 16 kHz mono WAV capture via sounddevice
- **GeminiClient** — interactions API for smart transcription + legacy fallback
- **ValidationGate** — guards the optional cleanup pass
- **InsertionEngine** — clipboard paste with restore
- **HistoryStore** — SQLite + FTS5 search

## Development

```bash
pip install -e ".[dev]"
pytest                    # unit tests (no mic/API needed)
python -m jot             # run the app (needs a desktop session on Linux)
```

### Verified on Linux (Aug 2026)

| Check | Result |
| --- | --- |
| `pip install -e ".[dev]"` | Works after apt deps above |
| `pytest` | 13/13 pass |
| App startup (tray + hotkey listener + onboarding) | Works |
| FLAC encode pipeline | Works |
| Gemini API reachability (invalid-key probe) | Works |
| Microphone capture | Not tested here (no input devices in this environment) |
| End-to-end dictation + paste | Not tested here (needs desktop, mic, and API key) |
| Windows install | Not tested here |

### Project layout

```
jot/
├── core/           engine logic (headless, testable)
│   ├── state_machine.py
│   ├── hotkey_processor.py
│   ├── gemini_client.py
│   ├── audio_engine.py
│   ├── transcription.py
│   ├── insertion.py
│   └── history_store.py
└── ui/             PyQt6 tray, HUD pill, settings, history
tests/              pytest unit tests
```

## Differences from the macOS version

| Feature | macOS | Windows/Linux |
| --- | --- | --- |
| Default hotkey | `fn` | Right Ctrl |
| Text insertion | AX API → paste → clipboard | Paste → clipboard fallback |
| Audio format | CAF (crash-safe) | WAV |
| Auto-update | Sparkle | Manual |
| Permissions | Mic + Accessibility TCC | OS defaults |

## License

Apache License 2.0 — see [LICENSE](LICENSE). Based on [jot-gemini-transcribe-macOS](https://github.com/google-gemini/jot-gemini-transcribe-macOS).
