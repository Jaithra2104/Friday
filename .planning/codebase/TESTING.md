# Testing & Verification Landscape

## Current Test Coverage & Test Infrastructure

- **Automated Tests:** **None found.** There is no `tests/` directory, no `test_*.py` or `*_test.py` files, and no `unittest`, `pytest`, or coverage configuration anywhere in `c:\Users\jaith\Desktop\friday`.
- **Test Runners & CI:** **None found.** No `pytest.ini`, `pyproject.toml`, `tox.ini`, or CI workflow executes checks on commits.
- **Manual Visual Harnesses Only:** Two UI files contain `if __name__ == "__main__":` blocks for manual visual inspection:
  - `hologram_ui.py:L381-400`: instantiates `QApplication` and `HologramUI`, then cycles `"idle"`, `"listening"`, and `"speaking"` states every 3 seconds in a daemon thread.
  - `floating_ui.py:L90-104` (commented `# Optional test run`): starts `FloatingUI.run` in a daemon thread and loops status text, `fade_out`, `hide`, `fade_in`, `show`.

---

## Testability Assessment by Module

| Module | Testability | Import Side Effects | Primary Coupling & Blockers |
|---|---|---|---|
| `file_analyzer.py` | **High** | None | Pure string logic (`find_timings`, `get_short_summary`); lazy imports for optional file parsers; `analyze_with_gemini_vision` takes `api_key` and calls `requests.post`. |
| `doc_handler.py` | **Medium-High** | None | `_safe_filename` is pure; `_load_prefs()` reads CWD `"chira_preferences.json"`; `create_doc_from_content` calls Windows-only `os.startfile()` when `open_after=True`. |
| `mobile_sender.py` | **Medium-High** | None | Reads CWD `"chira_preferences.json"` per call; network I/O via `requests.post` (Telegram) and `smtplib.SMTP_SSL` (Gmail); returns clean `(bool, str)` tuples. |
| `reminder_store.py` | **Medium** | Mutates `sys.path` (`L19`); imports `mobile_sender` (`L20`) | Module-level globals (`_speak_callback`, `_ui_callback`, `_loaded_ids` set) persist across calls; reads/writes `REMINDERS_FILE` (`reminders_data.json`). |
| `notification_watcher.py` | **Medium** | None | `_extract_caller` and `_is_call_notification` are pure; `_copy_and_read_db` couples to Windows `%LOCALAPPDATA%\...\wpndatabase.db` SQLite DB; global `_seen_ids`/`_watching`/`_pending_call` state. |
| `hologram_ui.py` | **Medium (GUI)** | None | Subclasses `QWidget`; requires an active `QApplication` to instantiate and `QTimer` / Qt event loop for animation checks. |
| `fullscreen_ui.py` | **Medium (GUI)** | None | Subclasses `QWidget`; requires an active `QApplication`; uses `QGuiApplication.primaryScreen().geometry()` in `__init__`. |
| `system_tray.py` | **Low-Medium** | None | `_create_icon_image` is pure Pillow drawing; tray lifecycle (`run_tray`, `_launch_friday`, `_on_exit`) couples to `pystray`, `subprocess.Popen`, global `_friday_proc`, and `os._exit(0)`. |
| `pc_control.py` | **Low-Medium** | Top-level `import pyautogui` (`L9`) | Couples to Windows `Recent` `.lnk` files, `os.startfile`, `subprocess.Popen(..., shell=True)`, `os.system` power commands, `win32gui`, `pycaw`/`comtypes`, and `pyautogui`. |
| `floating_ui.py` | **Low (Legacy)** | None | `__init__` creates `tk.Tk()`, calls `fade_in()` (`root.update()` + `time.sleep`), and opens CWD `"ironman.jpg"` (`L33`). |
| `voice_auth.py` | **Low** | Unguarded `sys.stdout.reconfigure` (`L5-6`) | Importing under test runners that replace `sys.stdout` (without `.reconfigure`) will raise `AttributeError` if encoding is not `'utf-8'`. `verify_voice` requires the on-disk Vosk model and live `pyaudio` microphone input. |
| `main_runner.py` | **Low** | `sys.stdout.reconfigure` (guarded) | `listen_for_wake_word()` is an infinite loop hardwired to `sr.Microphone()` and Google Speech API; `run_friday()` runs `subprocess.run`. |
| `friday.pyw` | **Very Low** | Heavy (`L5-6,26,49,88-90,105-113`) | Importing `friday.pyw` immediately creates `QApplication(sys.argv)`, reads `chira_preferences.json`, opens `HologramUI`/`FullscreenUI`, and initializes `pyttsx3.init()` SAPI5 TTS. Holds mutable globals (`conversation_history`, `reminders`, `_last_*`) and couples to mic, TTS, Selenium Chrome, HTTP APIs, and `os._exit(0)`. |

---

## Gaps & Recommended Verification Approach

### 1. Immediate Pure-Logic Unit Tests (Zero Refactoring Needed)
Existing pure functions can be unit-tested immediately with `pytest` or `unittest`:
- **`file_analyzer.py`:**
  - `find_timings(text)` (`L180-212`): test date regexes (`DD/MM/YYYY`, `YYYY-MM-DD`, `"next Friday"`, `"tomorrow"`), time regexes, `DEADLINE_KEYWORDS` priority scoring (`3` vs `2` vs `1`), deduplication, and the 5-item cap.
  - `get_short_summary(full_analysis)` (`L254-272`): test `SUMMARY` section extraction, stopping at `KEY POINT`/`DATE`/`ACTION` markers, and the 2-sentence fallback.
- **`notification_watcher.py`:**
  - `_is_call_notification(payload_bytes)` (`L95-105`): test `bytes` vs `str`, keyword matching, `None`/empty inputs, and non-call payloads.
  - `_extract_caller(payload_bytes)` (`L70-92`): test Windows toast XML `<text>` extraction (skipping `"Incoming call"`/`"Calling"`), regex fallback on malformed XML, and `"Someone"` default.
- **`doc_handler.py`:**
  - `_safe_filename(title)` (`L32-35`): test stripping special characters and 60-character truncation.
- **`system_tray.py`:**
  - `_create_icon_image()` (`L18-32`): verify returned `PIL.Image.Image` is `64x64` in `"RGBA"` mode.

### 2. Filesystem & Mocked I/O Integration Tests
- **`file_analyzer.py`:** Exercise `extract_content(filepath)` (`L116-139`) against temporary `.txt` (UTF-8, CP1252, Latin-1), `.csv` (including >200 row truncation), `.json`, `.docx`, `.xlsx`, `.pdf`, and `.png` files; mock `requests.post` for `analyze_with_gemini_vision()` (`L235-251`).
- **`doc_handler.py`:** Test `create_doc_from_content(title, content, open_after=False)` (`L53-140`), `get_last_created_doc()` (`L143-151`), and `append_to_last_doc()` (`L154-162`) by patching `_load_prefs` (or `docs_folder`) to a temporary directory and inspecting the generated `.docx` paragraphs/headings via `python-docx`.
- **`mobile_sender.py`:** Test `send_telegram_*`, `send_email_*`, and `send_to_mobile()` (`L24-198`) by monkeypatching `_load_config`, `requests.post`, and `smtplib.SMTP_SSL` — covering missing/`"YOUR_..."` placeholder credentials, HTTP errors, SMTP failures, and image-vs-document Telegram routing.
- **`reminder_store.py`:** Test `add_reminder`, `get_pending_reminders`, `delete_reminder`, `mark_sent`, and `_fire()` by patching `REMINDERS_FILE` to a temp path, clearing `_loaded_ids` between cases, and mocking `mobile_sender.send_to_mobile` plus `_speak_callback`/`_ui_callback`.
- **`notification_watcher.py`:** Test `_copy_and_read_db()` (`L39-67`) by pointing `NOTIF_DB` at a temporary SQLite database containing a `Notification(Id, HandlerId, Payload, ArrivalTime)` table and asserting `YourPhone`/`PhoneLink` filtering.

### 3. Seams Needed for Untestable Modules
Before `friday.pyw`, `voice_auth.py`, `main_runner.py`, and `pc_control.py` can be covered reliably in automated tests:
- **De-side-effect `friday.pyw`:** Extract pure command parsing/routing (`handle_command`, `evaluate_math`, `needs_realtime`), AI fallback orchestration (`ask_ai`, `ask_gemini`, `ask_groq`, `fetch_web_context`), and config loading into import-safe modules/functions with injected `speak`/`listen`/`ui` dependencies, leaving `QApplication`, `pyttsx3.init()`, and `verify_voice()` solely inside an entry-point guard.
- **Guard `stdout` reconfiguration in `voice_auth.py:L5`:** Add `hasattr(sys.stdout, "reconfigure")` (matching `friday.pyw:L5` and `main_runner.py:L12`) so importing `voice_auth` under captured test streams does not crash.
- **Inject Audio/Recognizer Seams:** Parameterize `voice_auth.verify_voice()` and `main_runner.listen_for_wake_word()` with recognizer/stream/stop-condition hooks so passphrase and wake-word matching can be tested against pre-recorded WAV/PCM buffers or fake recognizers without a physical microphone.
- **Centralize Preferences Path:** Replace the duplicated CWD-relative `"chira_preferences.json"` opens (`friday.pyw:L44`, `doc_handler.py:L19`, `mobile_sender.py:L16`) with a shared loader anchored to `os.path.dirname(os.path.abspath(__file__))` (or an environment variable override for tests).

### 4. Headless UI & Manual Smoke Boundaries
- **Headless PySide6 Tests:** `HologramUI` and `FullscreenUI` can be tested in CI or locally under `QT_QPA_PLATFORM=offscreen` (with a session-scoped `QApplication`) to verify `_Signals` cross-thread emission (`FullscreenUI.show_response`/`hide_overlay`), `_animate` typewriter progression, and `Escape` key dismissal.
- **Manual Hardware/OS Smoke Checklist:** Keep live microphone capture (`pyaudio`/`speech_recognition`), Windows SAPI5 TTS (`pyttsx3`), Phone Link `wpndatabase.db` notifications, `pycaw` audio endpoint control, Selenium YouTube playback, and live Telegram/Gmail credentials as explicit manual smoke checks rather than automated unit tests.
