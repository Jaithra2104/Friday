# Codebase Conventions & Quality Practices

## Code Style & Formatting

### Naming Conventions
- **Files:** `snake_case.py` across all modules (`doc_handler.py`, `file_analyzer.py`, `floating_ui.py`, `fullscreen_ui.py`, `hologram_ui.py`, `main_runner.py`, `mobile_sender.py`, `notification_watcher.py`, `pc_control.py`, `reminder_store.py`, `system_tray.py`, `voice_auth.py`), with the main entry point using the Windows windowless extension `.pyw` (`friday.pyw`). Note that `start_friday.bat:L3` still references a stale `friday.py` filename.
- **Classes:** `PascalCase` (`FloatingUI` in `floating_ui.py:L8`, `HologramUI` in `hologram_ui.py:L14`, `FullscreenUI` in `fullscreen_ui.py:L23`). Internal helper classes use a leading underscore (`_Signals` in `fullscreen_ui.py:L18`).
- **Functions & Methods:** `snake_case` for public APIs (`ask_ai`, `handle_command`, `create_doc_from_content`, `extract_content`, `send_to_mobile`, `add_reminder`, `verify_voice`, `open_app`). Internal module helpers and internal UI methods use a single leading underscore (`_load_prefs` in `friday.pyw:L42` and `doc_handler.py:L17`; `_load_config` in `mobile_sender.py:L14`; `_safe_filename` in `doc_handler.py:L32`; `_copy_and_read_db`, `_extract_caller`, `_poll_loop` in `notification_watcher.py:L39,70,108`; `_load_all`, `_save_all`, `_fire`, `_scheduler_loop` in `reminder_store.py:L43,53,106,142`; `_create_icon_image`, `_on_show`, `_on_exit` in `system_tray.py:L18,55,59`; `_animate`, `_draw_core`, `_do_show` in `hologram_ui.py` and `fullscreen_ui.py`). PySide6 framework event overrides follow Qt's `camelCase` naming (`paintEvent`, `mousePressEvent`, `mouseMoveEvent`, `keyPressEvent`).
- **Constants:** `UPPER_SNAKE_CASE` for module-level configuration and lookup tables (`FRIDAY_DIR`, `FRIDAY_SCRIPT`, `GEMINI_API_KEY`, `GROQ_API_KEY`, `GEMINI_URL`, `GROQ_URL`, `GROQ_MODEL`, `MAX_HISTORY`, `REALTIME_KEYWORDS`, `APP_MAP`, `RECENT_FOLDER`, `IMAGE_EXTS`, `TEXT_EXTS`, `DATE_REGEXES`, `TIME_REGEXES`, `DEADLINE_KEYWORDS`, `NOTIF_DB`, `REMINDERS_FILE`). Internal constants occasionally use a leading underscore (`_MONTHS` in `file_analyzer.py:L144`).
- **Module-Level Mutable State:** `snake_case`, frequently prefixed with `_` for internal state (`_friday_proc` in `main_runner.py:L18` and `system_tray.py:L15`; `_last_created_doc`, `_last_screenshot` in `friday.pyw:L365-366`; `_call_callback`, `_seen_ids`, `_watching`, `_pending_call` in `notification_watcher.py:L18-21`; `_speak_callback`, `_ui_callback`, `_lock`, `_loaded_ids` in `reminder_store.py:L27-30`), alongside unprefixed globals in `friday.pyw` (`prefs`, `conversation_history`, `ui`, `fs_ui`, `assistant_running`, `friday_tts`, `conversation_context`, `reminders`).
- **Local Variables:** `snake_case` for business logic; short/uppercase names (`W`, `H`, `L`, `T`, `m`, `cx`, `cy`, `bx`, `by`, `br`) in PySide6 `QPainter` geometry calculations (`fullscreen_ui.py:L116-229`, `hologram_ui.py:L191-368`).

### Indentation, Layout & Encoding
- **Indentation:** Consistently 4 spaces across all `.py` and `.pyw` files (no tabs).
- **Vertical Alignment:** Consecutive assignments and dictionary entries are frequently space-padded to align `=` or values (e.g., `friday.pyw:L49-58`, `main_runner.py:L15-16`, `system_tray.py:L12-13`, `pc_control.py:L13-41`, `reminder_store.py:L22-30`, `file_analyzer.py:L194-208`).
- **Section Banners:** Modules use Unicode box-drawing comment banners to separate logical sections: `# ── Section ──` (`doc_handler.py`, `file_analyzer.py`, `fullscreen_ui.py`, `mobile_sender.py`, `pc_control.py`, `reminder_store.py`), `# ────` multi-line headers (`friday.pyw`), and `# ══ 1. ... ══` in `hologram_ui.py:L136-185`.
- **Line Length:** No enforced maximum (several prompt strings, URLs, and command lists exceed 100–120 characters, e.g., `friday.pyw:L68-73`, `pc_control.py:L71`).
- **Windows UTF-8 Workaround:** Entry-point and voice scripts explicitly reconfigure `sys.stdout` to UTF-8 with `errors='replace'` to avoid `UnicodeEncodeError` on Windows consoles (`friday.pyw:L5-6`, `main_runner.py:L12-13`, `voice_auth.py:L5-6`). Note that `friday.pyw` and `main_runner.py` guard with `hasattr(sys.stdout, 'reconfigure')`, whereas `voice_auth.py:L5` checks `if sys.stdout.encoding != 'utf-8':` without a `hasattr` guard.

### Imports
- **Ordering:** Generally grouped standard library -> third-party -> local modules, without strict alphabetical sorting.
- **Side Effects & Inline Imports:**
  - `friday.pyw:L25-26` instantiates `QApplication(sys.argv)` mid-import before importing `hologram_ui` and `fullscreen_ui`.
  - `friday.pyw:L10,36` imports `time` twice (once as `time`, once as `t`), and `friday.pyw:L197` performs an inline `import re as _re` despite `re` already being imported at `L8`.
  - `reminder_store.py:L19` mutates `sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))` at import time before importing `mobile_sender`.
  - Optional or Windows-only packages are imported lazily inside functions: `pdfplumber`, `PyPDF2`, `docx.Document`, `openpyxl`, `csv` in `file_analyzer.py:L30-92`; `win32gui`, `ctypes`, `comtypes`, `pycaw`, `time` in `pc_control.py:L87,156-158,193,207`.
- **Unused Imports:** Present across several files (e.g., `threading` in `system_tray.py:L7` and `fullscreen_ui.py:L8`; `json` and `quote_plus` in `file_analyzer.py:L20,23`; `Inches` in `doc_handler.py:L11`; `QPainterPath`, `QBrush` in `fullscreen_ui.py:L12,11`; `QPainterPath`, `QFontMetrics` in `hologram_ui.py:L8`).

### Comments & Docstrings
- **Module Docstrings:** Present at the top of 9 of 13 Python files (`main_runner.py`, `system_tray.py`, `doc_handler.py`, `file_analyzer.py`, `fullscreen_ui.py`, `mobile_sender.py`, `notification_watcher.py`, `pc_control.py`, `reminder_store.py`), absent in `friday.pyw`, `hologram_ui.py`, `floating_ui.py`, and `voice_auth.py`.
- **Function Docstrings & Type Hints:** Most public functions have concise triple-quoted docstrings. Type annotations are uncommon and appear only in `file_analyzer.py:L180,235-236,254` and `reminder_store.py:L60,80,85,89,95,106`.

---

## Error Handling & Logging Patterns

### Logging vs. `print()`
- Python's standard `logging` module is **not used** anywhere in the codebase.
- All diagnostic output goes through `print()` using bracketed uppercase module/category prefixes:
  - `[ERROR]`, `[MIC]`, `[OK]` (`main_runner.py`, `voice_auth.py`)
  - `[VOICE]`, `[DENIED]` (`voice_auth.py`)
  - `[TRAY]` (`system_tray.py`)
  - `[DOC]` (`doc_handler.py`)
  - `[FILE]` (`file_analyzer.py`)
  - `[TELEGRAM]`, `[EMAIL]` (`mobile_sender.py`)
  - `[NOTIF]` (`notification_watcher.py`)
  - `[PC]` (`pc_control.py`)
  - `[REMINDER]` (`reminder_store.py`)
  - `[TTS]`, `[WEB SEARCH]`, `[GEMINI]`, `[GEMINI ERROR]`, `[GROQ]`, `[GROQ ERROR]` (`friday.pyw`)
- `.gitignore:L31` includes `*.log`, though no module creates or writes `.log` files.

### Exception Handling & Fallbacks
- **Bare `except:` Clauses:** Frequently used to swallow errors or return default values, which also catches `KeyboardInterrupt` and `SystemExit`:
  - `friday.pyw:L46,153,299,306,319,330,549`
  - `doc_handler.py:L21`
  - `mobile_sender.py:L18`
  - `notification_watcher.py:L66,104`
  - `pc_control.py:L211`
  - `reminder_store.py:L49,134`
- **Silent Catches (`except: pass` or empty return):** `friday.pyw:L319-320,330-331`, `main_runner.py:L52-53` (`sr.UnknownValueError`), `notification_watcher.py:L66-67` (temp DB cleanup), `reminder_store.py:L134-135`, `floating_ui.py:L80-81` (`queue.Empty`).
- **Status Tuple Convention:** `mobile_sender.py:L24-162` consistently catches `Exception as e` and returns `(False, f"...: {e}")` or `(True, "...")` tuples, which `send_to_mobile()` (`L167-198`) aggregates into a spoken status string.
- **Fallback Chains:**
  - **AI Brain (`friday.pyw:L274-277`):** `ask_gemini()` -> `ask_groq()` -> `get_summary_from_wikipedia()`.
  - **Web Search (`friday.pyw:L180-208`):** DuckDuckGo Instant Answer JSON API -> DuckDuckGo HTML endpoint regex scrape (`result__snippet`).
  - **PDF Parsing (`file_analyzer.py:L28-50`):** `pdfplumber` -> `PyPDF2` on `ImportError`.
  - **Text Encoding (`file_analyzer.py:L63-70`):** Iterates `["utf-8", "cp1252", "latin-1"]`.
  - **Call Notification Parsing (`notification_watcher.py:L70-92`):** XML ElementTree `.//{*}text` -> regex `>([^<]{2,40})<` -> `"Someone"`.
  - **App Launching (`pc_control.py:L97-116`):** `APP_MAP` lookup -> raw `app_name` via `subprocess.Popen(..., shell=True)`.
  - **TTS Voice Selection (`friday.pyw:L108-113`):** Female voice match -> `voices[0]` -> continue on exception.

---

## Configuration & Constants Patterns

### JSON Preferences (`chira_preferences.json`)
- `chira_preferences.json` (`11` lines) stores `city`, `gemini_api_key`, `groq_api_key`, `telegram_bot_token`, `telegram_chat_id`, `email_sender`, `email_password`, `email_receiver`, and `docs_folder` (with placeholder `"YOUR_..."` defaults tracked in git; `.gitignore:L27-28` explicitly notes it is tracked and must not contain real tokens).
- **Duplicated CWD-Relative Loaders:** Three modules independently define a private JSON loader opening `"chira_preferences.json"` relative to the process working directory rather than `__file__`: `friday.pyw:L42-47` (`_load_prefs`, read once at import time), `doc_handler.py:L17-22` (`_load_prefs`, read per `get_docs_folder()` call), and `mobile_sender.py:L14-19` (`_load_config`, read per send call).
- **Placeholder Checks:** `mobile_sender.py:L30,50,76,105,147` guards against unconfigured credentials by checking `not token ... or "YOUR" in token` / `"YOUR" in sender`.

### Hardcoded Values & Path Anchoring
- **Module-Anchored Paths:** `main_runner.py:L15-16`, `system_tray.py:L12-13`, `voice_auth.py:L13-17`, and `reminder_store.py:L22-25` resolve assets (`friday.pyw`, `vosk-model-small-en-in-0.4`, `reminders_data.json`) using `os.path.dirname(os.path.abspath(__file__))`.
- **CWD-Relative Asset:** `floating_ui.py:L33` opens `"ironman.jpg"` relative to CWD.
- **Hardcoded Secrets/Endpoints/Paths:**
  - `friday.pyw:L64-65` still hardcodes placeholder `WEATHER_API_KEY = "YOUR_OPENWEATHER_API_KEY"` and `NEWS_API_KEY = "YOUR_NEWSAPI_KEY"` (not read from `chira_preferences.json`).
  - `README.md:L70-74` instructs setting `GEMINI_API_KEY` and `GROQ_API_KEY` directly in `friday.pyw`, while `friday.pyw:L57-58` actually loads them from `chira_preferences.json`.
  - Gemini endpoint (`gemini-2.0-flash:generateContent`) is defined in both `friday.pyw:L60` and `file_analyzer.py:L238-239`.
  - Windows-specific paths are hardcoded via `os.path.expandvars` in `notification_watcher.py:L14-16` (`%LOCALAPPDATA%\Microsoft\Windows\Notifications\wpndatabase.db`) and `pc_control.py:L43` (`%APPDATA%\Microsoft\Windows\Recent`), and a user-specific path is hardcoded in `start_friday.bat:L2` (`C:\Users\jaith\OneDrive\Desktop\friday`).
- **Reminder Store Disconnect:** `reminder_store.py` persists reminders to `reminders_data.json` (gitignored at `.gitignore:L25`), whereas `friday.pyw:L116,335-339,552-557,585-592` uses an in-memory `reminders = []` list and `threading.Timer` without importing `reminder_store`.

---

## UI / Threading Patterns

### GUI Frameworks
- **Active Overlay (PySide6):** `HologramUI` (`hologram_ui.py`) and `FullscreenUI` (`fullscreen_ui.py`) are frameless, transparent, always-on-top `QWidget` windows (`Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool`, `Qt.WA_TranslucentBackground`) animated via `QTimer` at `16` ms (~60 FPS) and custom `QPainter` rendering. `friday.pyw:L25-26` creates `QApplication(sys.argv)` at import time and runs `sys.exit(app.exec())` on the main thread (`L633`).
- **Legacy Overlay (Tkinter):** `FloatingUI` (`floating_ui.py`) uses `tk.Tk()` with `queue.Queue` and `self.root.after(200, self.process_queue)` (`L73-86`).

### Threading, Signals & Callbacks
- **Daemon Worker Threads:** Background loops run as `daemon=True` threads:
  - `friday.pyw:L607,632`: `background_tasks` (20s sleep) and `voice_loop` (continuous mic listen -> `handle_command`).
  - `notification_watcher.py:L137`: `_poll_loop` (3s sleep).
  - `reminder_store.py:L163`: `_scheduler_loop` (30s sleep), guarded by `threading.Lock` (`L29`) for JSON read/modify/write.
  - `friday.pyw:L338`: `threading.Timer` for one-off reminder speech.
- **Cross-Thread UI Safety:**
  - `FullscreenUI` (`fullscreen_ui.py:L18-20,50-65`) uses a `QObject` `_Signals` bridge (`show_signal`, `hide_signal`) so `show_response()` and `hide_overlay()` can be called safely from worker threads.
  - `HologramUI` (`hologram_ui.py:L87-94`) exposes `set_state()` and `update_status()` which mutate widget attributes (`self.state`, `self.full_text`, `self.display_text`, `self.text_index`) directly from `voice_loop` / `notification_watcher` threads without Qt signals or locks, relying on the main-thread `QTimer` to redraw.
- **Callback Registration:** Cross-module notifications use module-level setter functions (`notification_watcher.set_call_callback` at `L24-27`, `reminder_store.set_callbacks` at `L35-38`) or direct attribute assignment (`ui.maximize_callback = _on_maximize` in `friday.pyw:L97`).
- **Process Launch & Termination:** `main_runner.py:L24` blocks on `subprocess.run(...)` while `system_tray.py:L41` uses non-blocking `subprocess.Popen(...)`. Shutdown in both `friday.pyw:L572` and `system_tray.py:L62` calls `os._exit(0)`, bypassing normal Python/Qt teardown.

---

## Tooling & Static Analysis

- **Package & Environment Manifests:** **None found.** There is no `pyproject.toml`, `setup.py`, `setup.cfg`, `requirements.txt`, `Pipfile`, `poetry.lock`, or `uv.lock`. Dependencies are documented only as a manual `pip install ...` command in `README.md:L54`.
- **Linters, Formatters & Type Checkers:** **None found.** No configuration exists for `ruff`, `flake8`, `pylint`, `black`, `isort`, `mypy`, or `pyright`.
- **Pre-commit & CI/CD:** **None found.** No `.pre-commit-config.yaml`, `.github/workflows/`, or other CI config exists, and `.git/hooks/` contains only default `.sample` scripts.
- **Version Control Ignore Rules:** `.gitignore` (`31` lines) excludes `__pycache__/`, `*.pyc`/`*.pyo`/`*.pyd`/`*.pyw~`, virtualenvs (`venv/`, `env/`, `.venv/`), `.vscode/`, `.idea/`, OS metadata, `reminders_data.json`, and `*.log`.
