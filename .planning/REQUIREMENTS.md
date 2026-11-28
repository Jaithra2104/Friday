# Requirements: F.R.I.D.A.Y. Stabilization & Feature Wiring

**Defined:** 2026-11-28
**Core Value:** Every advertised F.R.I.D.A.Y. capability in `README.md` works reliably and safely end-to-end on Windows without crashes, thread-safety freezes, leaked processes, or accidental credential exposure.

---

## v1 Requirements

### 1. Concurrency & Runtime Lifecycle (`CON`)

- **CON-01**: `HologramUI` marshals all cross-thread `set_state()` and `update_status()` calls onto the Qt main thread via `PySide6.QtCore.Signal` (matching `FullscreenUI`), with zero direct widget-state mutation from worker threads.
- **CON-02**: Startup voice authentication (`voice_auth.verify_voice()`) runs asynchronously off the Qt main thread after `app.exec()` begins, keeping `HologramUI` animations and window events responsive during authentication, and closes `PyAudio` streams cleanly in `try...finally`.
- **CON-03**: All `pyttsx3` TTS synthesis runs in a dedicated single `SpeechWorker` thread initialized with `pythoncom.CoInitialize()` / `CoUninitialize()` and fed by a thread-safe `queue.Queue`, supporting synchronous wait (`wait=True`) so `voice_loop` does not listen while Friday speaks and preventing concurrent `runAndWait()` collisions.
- **CON-04**: Voice exit commands (`"bye"`, `"exit"`, `"goodbye"`) trigger graceful shutdown (`assistant_running = False`, stop watchers/TTS worker, emit Qt `quit()` signal) instead of `os._exit(0)`.
- **CON-05**: Audio capture loops in `friday.pyw` (`listen()`, `voice_loop`) and `main_runner.py` (`listen_for_wake_word`) catch `OSError` / microphone unavailability and apply bounded backoff on repeated errors instead of spinning or crashing silently.

### 2. Security, Configuration & Integration Hardening (`SEC`)

- **SEC-01**: `evaluate_math()` uses a safe `ast`-based arithmetic evaluator (supporting `+`, `-`, `*`, `/`, `%`, `**`, parentheses, unary `+/-`, bounded exponents) instead of `eval()`, and avoids corrupting non-math `"x"` characters in commands.
- **SEC-02**: `pc_control.open_app()` launches mapped executables and URIs without `shell=True` (using `os.startfile`, executable path lists, or `shutil.which` validation) and never passes raw voice strings to a shell interpreter.
- **SEC-03**: Destructive power commands (`"shutdown"`, `"restart"`) require explicit voice confirmation (e.g., `"yes"` / `"confirm"`) before invoking `shutdown /s` or `shutdown /r`.
- **SEC-04**: Preferences and API keys (`city`, `gemini_api_key`, `groq_api_key`, `weather_api_key`, `news_api_key`, Telegram, Gmail, `docs_folder`) load from CWD-independent paths anchored to `__file__` with optional environment variable overrides; hardcoded placeholder `WEATHER_API_KEY` / `NEWS_API_KEY` literals are removed from `friday.pyw`.
- **SEC-05**: OpenWeather requests use `https://` with `urllib.parse.quote_plus(city)` and explicit `timeout`, NewsAPI requests include explicit `timeout`, and Gemini API requests pass the API key via `x-goog-api-key` header instead of URL query params (`friday.pyw` and `file_analyzer.py`).
- **SEC-06**: `ask_groq()` maps `conversation_history` `"model"` roles to `"assistant"` so Groq fallback works with non-empty history, and `conversation_history` is bounded in-place to prevent unbounded memory growth.
- **SEC-07**: `notification_watcher.py` replaces deprecated `tempfile.mktemp()` with `tempfile.NamedTemporaryFile` / `TemporaryDirectory`, seeds `_seen_ids` on startup to suppress stale historical Phone Link call alerts, and bounds `_seen_ids` growth.
- **SEC-08**: `play_youtube_video()` manages the Selenium ChromeDriver lifecycle cleanly (reusing `chromedriver_win32/chromedriver.exe` if present, explicit waits, closing/cleaning up on failure) instead of leaking orphaned browser processes.
- **SEC-09**: `chira_preferences.json` is protected from accidental secret commits (provide `chira_preferences.example.json` / keep real local `chira_preferences.json` untracked via `.gitignore`, or clearly isolate local config without breaking `README.md`).

### 3. Persistent Reminders (`REM`)

- **REM-01**: `friday.pyw` removes the in-memory `reminders = []` list and `threading.Timer` dual-firing system and wires `reminder_store` (`set_callbacks`, `start()`, `announce_pending()`).
- **REM-02**: `reminder_store.py` uses atomic JSON writes (temp file + `os.replace`), thread-safe locking around `_loaded_ids`, unique non-colliding reminder IDs (`uuid4`), and non-blocking async/worker dispatch for `mobile_sender.send_to_mobile()` so slow network timeouts do not stall the 30-second scheduler loop.
- **REM-03**: Voice commands in `friday.pyw` support creating reminders with relative delays (`"in N minutes/hours"`) and explicit clock times (`"at HH:MM am/pm"`), listing pending reminders (`"list my reminders"`), and deleting/clearing reminders by keyword or index.

### 4. File Analysis (`FIL`)

- **FIL-01**: `friday.pyw` wires `file_analyzer.py` for `"analyze this file"` / `"analyze file"` commands, opening a `QFileDialog` on the Qt main thread via Signal/Slot marshaling and returning the selected path safely to `voice_loop`.
- **FIL-02**: Extracted text files (`.pdf`, `.docx`, `.xlsx`, `.csv`, `.txt`/code) are analyzed via `ask_ai()` / `ANALYSIS_SYSTEM_PROMPT`, and image files (`.png`, `.jpg`, `.jpeg`, `.gif`, `.webp`, `.bmp`) are analyzed via `file_analyzer.analyze_with_gemini_vision()` using the configured Gemini key.
- **FIL-03**: Analysis output displays the full structured result in `FullscreenUI` (`show_response`), speaks the concise `get_short_summary()`, and if `find_timings()` detects dates/deadlines, offers via voice prompt to save a persistent reminder in `reminder_store`.

### 5. Launchers, Hygiene & Verification (`OPS`)

- **OPS-01**: `start_friday.bat` uses `%~dp0` relative directory resolution and launches `friday.pyw` (`pythonw` or `python`), and `floating_ui.py` / `doc_handler.py` / `mobile_sender.py` resolve local assets/config relative to `__file__`.
- **OPS-02**: Tracked `__pycache__/*.pyc` bytecode files are removed from the git index (`git rm --cached`) while staying ignored by `.gitignore`.
- **OPS-03**: A `requirements.txt` file accurately lists all runtime dependencies (matching imports across all modules, including `pdfplumber`/`PyPDF2` alignment).
- **OPS-04**: An offline `pytest` suite under `tests/` verifies core logic (`evaluate_math`, `ask_ai` Groq role fallback, `handle_command` routing, `reminder_store` persistence/firing, `file_analyzer` extractors/timings/vision mocking, `doc_handler`, `mobile_sender`, `notification_watcher`, `pc_control` safe launching) without requiring audio hardware, display server side effects, or live network calls.

---

## v2 Requirements (Deferred)

- **AUTH-V2-01**: Acoustic speaker-verification / voiceprint authentication beyond the `"hello friday"` Vosk passphrase.
- **PACK-V2-01**: PyInstaller single-executable build & Windows installer.
- **UI-V2-01**: Settings GUI dialog for editing `chira_preferences.json` without editing JSON manually.

---

## Traceability

| Requirement | Phase | Status |
|---|---|---|
| CON-01, CON-02, CON-03, CON-04, CON-05 | Phase 1 | Pending |
| SEC-01 .. SEC-09 | Phase 2 | Pending |
| REM-01, REM-02, REM-03 | Phase 3 | Pending |
| FIL-01, FIL-02, FIL-03 | Phase 3 | Pending |
| OPS-01, OPS-02, OPS-03, OPS-04 | Phase 4 | Pending |

**Coverage:** 24 v1 requirements across 4 phases (100% mapped).
