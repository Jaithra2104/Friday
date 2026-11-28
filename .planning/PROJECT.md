# F.R.I.D.A.Y. — AI Desktop Assistant (Stabilization & Feature Wiring)

## What This Is

F.R.I.D.A.Y. is a Windows-only, voice-driven desktop AI assistant inspired by Iron Man's F.R.I.D.A.Y., built in Python around a `PySide6` animated hologram overlay (`hologram_ui.py`), a full-screen response overlay (`fullscreen_ui.py`), offline Vosk passphrase gating (`voice_auth.py`), multi-provider LLM + live search fallback (`friday.pyw`), Windows PC automation (`pc_control.py`), document generation (`doc_handler.py`), file analysis (`file_analyzer.py`), persistent reminders (`reminder_store.py`), mobile notifications (`mobile_sender.py`), and Windows Phone Link call detection (`notification_watcher.py`).

This milestone stabilizes the brownfield codebase, wires the orphaned `reminder_store.py` and `file_analyzer.py` modules into `friday.pyw`, resolves critical Qt/TTS concurrency and security/reliability defects, and establishes a reproducible dependency manifest and automated test suite.

## Core Value

Every advertised F.R.I.D.A.Y. capability in `README.md` works reliably and safely end-to-end on Windows without crashes, thread-safety freezes, leaked processes, or accidental credential exposure.

## Current State (Brownfield Baseline)

- **Codebase mapped**: See `.planning/codebase/` (`STACK.md`, `INTEGRATIONS.md`, `ARCHITECTURE.md`, `STRUCTURE.md`, `CONVENTIONS.md`, `TESTING.md`, `CONCERNS.md`).
- **Implemented & wired**: Voice auth (`voice_auth.py`), hologram & fullscreen PySide6 UIs (`hologram_ui.py`, `fullscreen_ui.py`), wake-word & tray launchers (`main_runner.py`, `system_tray.py`), PC control (`pc_control.py`), Word doc creation (`doc_handler.py`), Telegram/Gmail delivery (`mobile_sender.py`), Phone Link call watcher (`notification_watcher.py`), LLM fallback chain (Gemini 2.0 Flash → Groq LLaMA 3 → Wikipedia + DuckDuckGo).
- **Implemented but unwired**:
  - `reminder_store.py`: Persistent JSON reminders (`reminders_data.json`) with startup announcements and mobile delivery — `friday.pyw` still uses an in-memory `reminders = []` list + `threading.Timer` instead.
  - `file_analyzer.py`: Multi-format extraction (PDF, DOCX, XLSX, CSV, TXT, images via Gemini Vision) and deadline detection (`find_timings`) — not yet imported or callable from `friday.pyw`.
- **Key defects identified**:
  - `HologramUI` (`hologram_ui.py`) mutates Qt state directly from worker threads without Signals, and `verify_voice()` blocks the main thread before `app.exec()`.
  - Unsynchronized `pyttsx3` (`speak()`) across up to 4 concurrent threads (`voice_loop`, `background_tasks`, `threading.Timer`, `notification_watcher`).
  - Groq fallback (`ask_groq`) sends `"role": "model"` instead of `"assistant"` in `conversation_history`.
  - Security & hygiene issues: `eval()` math evaluation, `shell=True` in `open_app()`, unconfirmed `shutdown`/`restart`, hardcoded placeholder weather/news keys in `friday.pyw`, relative `chira_preferences.json` paths, `chira_preferences.json` & `__pycache__/*.pyc` tracked in git, `tempfile.mktemp()` in `notification_watcher.py`.
  - Broken/stale `start_friday.bat` and `.lnk` paths, ChromeDriver leak in `play_youtube_video()`, missing `requirements.txt` and zero automated tests.

## Requirements

### Validated (Existing Working Capabilities to Preserve)

- ✓ Offline Vosk passphrase verification (`"hello friday"`) before assistant activation (`voice_auth.py`)
- ✓ Dual PySide6 overlay UI: always-on-top animated arc-reactor widget (`hologram_ui.py`) and Signal-driven full-screen response overlay (`fullscreen_ui.py`)
- ✓ Multi-provider AI response chain: Gemini 2.0 Flash → Groq LLaMA 3 → Wikipedia, with DuckDuckGo live context injection (`friday.pyw`)
- ✓ Windows PC automation: app launching, recent docs, screenshots, lock/sleep/shutdown/restart, pycaw volume control (`pc_control.py`)
- ✓ Word document creation and append (`doc_handler.py`)
- ✓ Mobile delivery via Telegram Bot API + Gmail SMTP (`mobile_sender.py`)
- ✓ Phone Link incoming call detection via `wpndatabase.db` (`notification_watcher.py`)
- ✓ Wake-word (`main_runner.py`) and system tray (`system_tray.py`) launchers

### Active (This Milestone)

- [ ] Wire `reminder_store.py` into `friday.pyw` (replacing in-memory `reminders = []` + dual-firing `threading.Timer`), harden atomic persistence/locking/non-blocking mobile dispatch, and support voice commands to create, list, and delete persistent reminders
- [ ] Wire `file_analyzer.py` into `friday.pyw` with thread-safe GUI file picker marshaling, text & Gemini Vision image analysis, fullscreen output + spoken short summary, and optional reminder creation from `find_timings()` deadlines
- [ ] Fix PySide6/TTS concurrency & lifecycle bugs: thread-safe `HologramUI` signals, non-blocking startup auth after `app.exec()` starts, serialized `pyttsx3` worker/lock, graceful Qt/process shutdown (replacing `os._exit(0)`)
- [ ] Harden security, configuration & integrations: safe AST math evaluator (no `eval()`), safer `open_app()` without `shell=True`, voice confirmation for shutdown/restart, unified `chira_preferences.json` / env-var loading (including weather/news keys, HTTPS OpenWeather, Gemini header/safe config), safe `NamedTemporaryFile` in `notification_watcher.py`, startup historical call suppression, and Groq `"assistant"` role fix
- [ ] Clean up repository hygiene, launchers & verification baseline: fix `start_friday.bat` and CWD-safe paths, fix YouTube Selenium driver lifecycle, untrack `__pycache__/*.pyc` and protect real credentials from git, add `requirements.txt`, and build an offline `pytest` suite with hardware/network mocks

### Out of Scope (Deferred / Future Milestones)

- New biometric speaker-voiceprint ML authentication (beyond Vosk passphrase gate) — keep current passphrase flow unless requested later
- Cross-platform Linux/macOS support — project remains Windows-only
- Replacing Google Speech Recognition / `pyttsx3` with completely new cloud STT/TTS engines
- Full package/PyInstaller `.exe` installer distribution

## Constraints

- **Platform**: Windows 10/11 desktop (`Python 3.13.7`), relying on Windows SAPI5, `pycaw`, `win32gui`, and Windows Notifications DB.
- **Offline/No-Hardware Testing**: Automated tests must run cleanly without a microphone, speakers, Windows GUI display server side-effects, or live API keys by mocking OS/hardware/network boundaries.
- **Backward Compatibility**: Preserve existing voice command phrases documented in `README.md` and `chira_preferences.json` schema (extending non-destructively with optional keys like `weather_api_key` / `news_api_key`).
- **Git Safety**: Never commit real API keys, app passwords, or personal tokens.

## Key Decisions

| Decision | Rationale | Outcome |
|---|---|---|
| Stabilize & wire existing modules before adding net-new features | Codebase already has rich implemented features (`reminder_store.py`, `file_analyzer.py`) that are broken/unwired due to concurrency and integration gaps | Adopted for Milestone 1 |
| Standard planning depth & interactive confirmations | Balance thorough verification with fast iteration on a ~15-file codebase | Adopted in `.planning/config.json` |
| Preserve `chira_preferences.json` template pattern while preventing accidental secret commits | `README.md` documents `chira_preferences.json`; keeping a `chira_preferences.example.json` or untracking local overrides avoids breaking setup docs | To be finalized in Phase 3 |

---
*Last updated: 2026-11-28 after `/gsd:new-project` initialization*
