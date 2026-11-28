# System Architecture

## System Overview & Architectural Pattern

F.R.I.D.A.Y is a Windows-focused, voice-driven AI desktop assistant built around a **single-process Python core (`friday.pyw`) with optional background launcher processes (`main_runner.py`, `system_tray.py`)**.

- **Core Pattern**: Event-driven GUI main thread (`PySide6.QtWidgets.QApplication`) paired with daemon worker threads for continuous voice recognition, reminder polling, and Windows notification database polling.
- **Intent Routing**: Deterministic keyword-based `if / elif` dispatch in `friday.pyw:handle_command()` (`friday.pyw:L368-L580`), falling back to an LLM/knowledge chain (`ask_ai()` in `friday.pyw:L258-L280`: Gemini 2.0 Flash -> Groq LLaMA 3 -> Wikipedia, optionally augmented with DuckDuckGo live web search).
- **UI Architecture**: Two active `PySide6` frameless translucent overlay widgets — an always-on-top arc-reactor status widget (`HologramUI` in `hologram_ui.py`) and an on-demand full-screen response overlay (`FullscreenUI` in `fullscreen_ui.py`). A legacy Tkinter UI (`FloatingUI` in `floating_ui.py`) remains in the repository unused.
- **Unwired / Partially Integrated Modules**:
  - `file_analyzer.py` and `reminder_store.py` are implemented and documented in `README.md`, but neither is currently imported or invoked by `friday.pyw` (`friday.pyw:L28-L35`). `friday.pyw` currently uses an in-memory `reminders = []` list (`friday.pyw:L116, L335-L340, L543-L558, L585-L592`) rather than `reminder_store.py`.
  - No automated test suite, package manifest (`requirements.txt` / `pyproject.toml`), or CI configuration exists in the repository.

```
+-------------------------------------------------------------------------+
| Optional Launchers (Separate OS Processes)                              |
|  - main_runner.py  : Google STT wake-word loop -> subprocess.run()      |
|  - system_tray.py  : pystray tray icon         -> subprocess.Popen()    |
+------------------------------------+------------------------------------+
                                     | spawns
                                     v
+-------------------------------------------------------------------------+
| Core Process: friday.pyw                                                |
|                                                                         |
|  [Main Thread: Qt Event Loop]                                           |
|   - HologramUI (always-on-top widget, 60fps QTimer)                     |
|   - FullscreenUI (on-demand overlay, Signal-driven)                     |
|                                                                         |
|  [Startup Gate (blocking on main thread prior to app.exec())]           |
|   - voice_auth.verify_voice() (offline Vosk + PyAudio)                  |
|                                                                         |
|  [Daemon Worker Threads]                                                |
|   - voice_loop            : listen() -> handle_command() -> speak()     |
|   - background_tasks      : 20s poll of in-memory reminders[]           |
|   - notification_watcher  : 3s poll of Windows wpndatabase.db copy      |
|   - threading.Timer       : one-shot timer per reminder                 |
+---+-------------+---------------+----------------+---------------+------+
    |             |               |                |               |
    v             v               v                v               v
pc_control   doc_handler    mobile_sender   External APIs    notification_
(OS/Win32/   (python-docx)  (Telegram/SMTP) (Gemini, Groq,   watcher
 pycaw/                                      DuckDuckGo,     (Phone Link
 pyautogui)                                  Wikipedia,       SQLite DB)
                                             Chrome/Selenium)
```

---

## Entry Points & Lifecycle

### 1. Direct Assistant Launch: `friday.pyw`
1. **Environment & Imports (`friday.pyw:L1-L36`)**: Reconfigures `stdout` to UTF-8, instantiates `QApplication(sys.argv)` at module import time (`friday.pyw:L26`), and imports `HologramUI`, `FullscreenUI`, `verify_voice`, `pc_control`, `doc_handler`, `mobile_sender`, and `notification_watcher`.
2. **Configuration & AI Setup (`friday.pyw:L42-L82`)**: Loads `chira_preferences.json` via `_load_prefs()` for `city`, `gemini_api_key`, and `groq_api_key`. (`WEATHER_API_KEY` and `NEWS_API_KEY` at `friday.pyw:L64-L65` are hardcoded placeholder strings.)
3. **UI & TTS Initialization (`friday.pyw:L88-L116`)**: Instantiates `HologramUI` (`ui.show()`), `FullscreenUI` (hidden), wires `ui.maximize_callback = _on_maximize`, and initializes `pyttsx3` (`friday_tts` at rate `165`, preferring a female voice).
4. **Main Lifecycle (`friday.pyw:L605-L633`)**:
   - Spawns `background_tasks` daemon thread (`friday.pyw:L607`).
   - Registers `on_incoming_call` and calls `notification_watcher.start_watching()` (`friday.pyw:L610-L611`).
   - Runs a blocking authentication loop calling `voice_auth.verify_voice()` (`friday.pyw:L617-L620`). Note: `app.exec()` has not started yet during this loop.
   - Once authenticated, speaks the welcome message, spawns the `voice_loop` daemon thread (`greet()` then `while assistant_running: listen() -> handle_command()`), and enters `sys.exit(app.exec())` on the main thread (`friday.pyw:L625-L633`).
5. **Shutdown (`friday.pyw:L568-L572`)**: Voice commands `"bye"`, `"exit"`, or `"goodbye"` speak a farewell, wait 2 seconds, and terminate the entire process via `os._exit(0)`.

### 2. Wake-Word Launcher: `main_runner.py`
- Entry point: `listen_for_wake_word()` (`main_runner.py:L33-L61`).
- Continuously listens via `speech_recognition.Microphone()` + `recognize_google()` (`timeout=5`, `phrase_time_limit=5`).
- On detecting `"hello friday"` or `"hey friday"`, calls `run_friday()` (`main_runner.py:L21-L30`), which executes `subprocess.run([sys.executable, "friday.pyw"], cwd=FRIDAY_DIR, check=True)`.
- Blocks until `friday.pyw` exits, then resumes wake-word listening.

### 3. System Tray Launcher: `system_tray.py`
- Entry point: `run_tray()` (`system_tray.py:L65-L87`).
- Generates a 64x64 cyan arc-reactor icon in memory via Pillow (`_create_icon_image()`, `system_tray.py:L18-L32`) and blocks in `pystray.Icon.run()`.
- Tray menu actions:
  - `"Show Friday"` (default double-click action): Calls `_launch_friday()`, spawning `friday.pyw` asynchronously with `subprocess.Popen` if `_friday_proc` is not already running (`system_tray.py:L35-L44`).
  - `"Exit"`: Terminates `_friday_proc` if alive, stops the tray icon, and calls `os._exit(0)` (`system_tray.py:L47-L62`).

### 4. Legacy / Shortcut Entry Points
- `start_friday.bat` (`start_friday.bat:L1-L4`): Legacy 4-line Windows batch file referencing `C:\Users\jaith\OneDrive\Desktop\friday` and `python friday.py` (the current script is `friday.pyw` under `c:\Users\jaith\Desktop\friday`).
- `friday assistant.lnk` and `main_runner.lnk`: Windows shell shortcut files at the repository root.
- Standalone UI demos (`if __name__ == "__main__"`): `hologram_ui.py:L381-L400` cycles UI states; `floating_ui.py:L90-L104` demonstrates the legacy Tkinter widget.

---

## Component Responsibilities & Call Graph

### Core Wiring (`friday.pyw`)

| Caller / Trigger (`friday.pyw`) | Target Module & Symbol | Responsibility |
|---|---|---|
| Startup auth (`L617`) | `voice_auth.verify_voice()` | Offline Vosk passphrase check (`"hello friday"`, max 5 attempts) |
| `speak()`, `listen()`, `greet()` (`L122-L160`) | `hologram_ui.HologramUI` (`set_state`, `update_status`) | Updates animated arc-reactor colors, wave intensity, and typewriter text |
| `_on_maximize()`, `speak(show_fullscreen=True)`, `"big screen"`/`"minimize"` (`L93, L128, L497, L502`) | `fullscreen_ui.FullscreenUI` (`show_response`, `hide_overlay`) | Displays or hides full-screen response overlay |
| `handle_command()` PC actions (`L386-L423, L560-L567`) | `pc_control` (`open_recent_docs`, `open_app`, `take_screenshot`, `lock_pc`, `sleep_pc`, `set_volume`, `shutdown_pc`, `restart_pc`) | Windows automation, screenshots, power state, pycaw volume control |
| `handle_command()` doc commands (`L450, L459, L476`) | `doc_handler` (`create_doc_from_content`, `append_to_last_doc`, `get_last_created_doc`) | Markdown-to-`.docx` creation and retrieval in `docs_folder` |
| `handle_command()` mobile send (`L480, L490`) | `mobile_sender.send_to_mobile(filepath=..., text=...)` | Dispatches files/photos/text to Telegram Bot API and Gmail SMTP |
| `__main__` & `handle_command()` call control (`L508-L515, L610-L611`) | `notification_watcher` (`set_call_callback`, `start_watching`, `clear_pending_call`) + `pc_control` (`answer_phone_link_call`, `dismiss_phone_link_call`) | Detects Phone Link calls and triggers Win+N notification actions |
| `handle_command()` web/media/AI (`L214-L359, L518-L580`) | Built-in functions (`ask_ai`, `fetch_web_context`, `play_youtube_video`, `search_web`, `get_weather`, `get_news`, `evaluate_math`, `set_reminder`) | DuckDuckGo search, Gemini/Groq/Wikipedia queries, Selenium YouTube playback |

### Unwired / Standalone Modules

- `reminder_store.py` -> imports `mobile_sender` (`reminder_store.py:L20`). Implements persistent JSON storage (`reminders_data.json`), a 30-second scheduler thread (`_scheduler_loop`), and startup announcements (`announce_pending`), but is not imported by `friday.pyw`.
- `file_analyzer.py` -> standalone. Extracts text/base64 from PDF, DOCX, Excel, CSV, plain text, and images, detects dates/deadlines (`find_timings`), and calls Gemini Vision (`analyze_with_gemini_vision`), but is not imported by `friday.pyw`.
- `floating_ui.py` -> standalone legacy Tkinter widget reading `ironman.jpg` (`floating_ui.py:L33`). Not imported by `friday.pyw`.

---

## Concurrency, Threading, IPC & State Management

### Process & IPC Model
- Multi-process boundaries exist only between `main_runner.py` / `system_tray.py` and `friday.pyw` via `subprocess.run` / `subprocess.Popen`.
- There is no socket, named pipe, HTTP server, or file-based IPC between launcher processes and `friday.pyw`; `system_tray.py` tracks only the `Popen` handle (`_friday_proc.poll()` / `.terminate()`).

### Threads & Synchronization inside `friday.pyw`
1. **Main Thread**: Runs `verify_voice()` synchronously at startup, then blocks in `app.exec()` servicing `HologramUI` (`QTimer` at `16` ms / ~60 fps) and `FullscreenUI` (`QTimer` at `16` ms).
2. **`voice_loop` Daemon Thread (`friday.pyw:L625-L632`)**: Infinite loop running `listen()` -> `handle_command(command)`.
3. **`background_tasks` Daemon Thread (`friday.pyw:L585-L592, L607`)**: Sleeps `20` seconds per iteration; compares `datetime.now().strftime("%I:%M %p")` against `reminders` and calls `speak()`.
4. **`notification_watcher._poll_loop` Daemon Thread (`notification_watcher.py:L108-L139`)**: Polls `wpndatabase.db` every `3` seconds and invokes `_call_callback(caller)` (`friday.pyw:on_incoming_call`) directly on the watcher thread.
5. **`threading.Timer` (`friday.pyw:L338`)**: Each `set_reminder()` call spawns a one-shot timer thread invoking `speak()`.

#### Thread-Safety Observations
- **`FullscreenUI` (`fullscreen_ui.py:L18-L65`)**: Thread-safe. Uses a `QObject` (`_Signals`) with `show_signal` and `hide_signal` to marshal updates from worker threads to the Qt main thread.
- **`HologramUI` (`hologram_ui.py:L87-L125`)**: `set_state()` and `update_status()` directly mutate `self.state`, `self.full_text`, `self.display_text`, and `self.text_index` from worker threads without locks or Qt signals while `_animate()` reads them on the main thread.
- **TTS (`pyttsx3`) (`friday.pyw:L105, L122-L132`)**: `speak()` calls `friday_tts.say()` and `friday_tts.runAndWait()` without a mutex; concurrent calls from `voice_loop`, `background_tasks`, `threading.Timer`, and `notification_watcher` can contend on the engine.
- **Unwired Thread-Safe Primitives**:
  - `reminder_store.py:L29-L30` uses `_lock = threading.Lock()` around reads/writes to `reminders_data.json` and `_loaded_ids` to prevent duplicate firing.
  - `floating_ui.py:L16, L50-L82` uses `queue.Queue` drained on the Tkinter thread via `root.after(200, ...)`.

### State & Configuration Storage
- **`chira_preferences.json`**: Loaded once at import time by `friday.pyw:L42-L49`, and re-read on each call in `doc_handler.py:L17-L22` and `mobile_sender.py:L14-L19`. Stores `city`, `gemini_api_key`, `groq_api_key`, `telegram_bot_token`, `telegram_chat_id`, `email_sender`, `email_password`, `email_receiver`, and `docs_folder`.
- **In-Memory Session State (`friday.pyw`)**:
  - `conversation_history` (`L81`, sliced to last `MAX_HISTORY = 10` turns when sent to Gemini/Groq, appended unboundedly in `ask_ai()`).
  - `conversation_context` (`L115`, stores `"last_command"`).
  - `reminders` (`L116`, volatile list of `{"text", "time"}`).
  - `_last_created_doc` and `_last_screenshot` (`L365-L366`, used for `"send this"` / `"append"`).
- **Persistent Disk Artifacts**:
  - `reminders_data.json` (gitignored, managed by `reminder_store.py` when used; not currently present in workspace).
  - Word documents saved to `docs_folder` (`~/Documents` fallback) by `doc_handler.py`.
  - Screenshots saved to `~/Desktop/friday_screenshot_<timestamp>.png` by `pc_control.py`.

---

## Data Flows

### 1. Voice Input -> Auth -> Intent Routing -> Execution -> TTS/UI Feedback
```
Microphone
   |
   +--> [Optional: main_runner.py] recognize_google() --("hello friday")--> spawns friday.pyw
   |
   +--> [Startup Gate: voice_auth.py] PyAudio 16kHz -> Vosk KaldiRecognizer
   |       (offline match "hello friday", max 5 attempts)
   |
   +--> [voice_loop: friday.pyw] listen() via speech_recognition + Google STT
           |
           v
     handle_command(cmd)
       |-- Math / Time / Date -------------------------> speak()
       |-- PC / Volume / Screenshot / Power -----------> pc_control.* -> speak()
       |-- "make a doc" / "append" --------------------> ask_ai(for_doc=True) -> doc_handler.* -> speak()
       |-- "send to my mobile" / "send message" -------> mobile_sender.send_to_mobile() -> speak()
       |-- "big screen" / "minimize" ------------------> fs_ui.show_response() / hide_overlay() -> speak()
       |-- "pick up" / "reject" -----------------------> notification_watcher.clear_pending_call() + pc_control.* -> speak()
       |-- "play ... youtube" / "search" / weather/news> Selenium Chrome / webbrowser / APIs -> speak()
       |-- "remind me to ... in ... " -----------------> set_reminder() (in-memory + Timer) -> speak()
       +-- Fallback (AI Brain) ------------------------> ask_ai(cmd)
                                                          |-- needs_realtime() -> fetch_web_context() (DuckDuckGo)
                                                          |-- ask_gemini() (gemini-2.0-flash)
                                                          |-- fallback: ask_groq() (llama3-8b-8192)
                                                          +-- fallback: get_summary_from_wikipedia()
                                                          --> speak(reply, show_fullscreen=len(reply)>200)
```

### 2. Phone Link Notification Watching
1. `notification_watcher._poll_loop()` runs every 3 seconds (`notification_watcher.py:L108-L128`).
2. `_copy_and_read_db()` copies `%LOCALAPPDATA%\Microsoft\Windows\Notifications\wpndatabase.db` to a temporary file (`shutil.copy2` + `tempfile.mktemp`) to avoid SQLite file locks, queries the top 20 `Notification` rows whose `HandlerId` matches `YourPhone`/`PhoneLink`, and unlinks the temp file (`notification_watcher.py:L39-L67`).
3. New `Id` values not in `_seen_ids` are checked by `_is_call_notification()` for keywords (`"incoming call"`, `"is calling"`, `"calling you"`, `"phone call"`, `"incomingcall"`).
4. `_extract_caller()` parses XML `{*}text` nodes (with regex fallback), sets `_pending_call`, and triggers `friday.pyw:on_incoming_call(caller_name)` (`friday.pyw:L595-L599`), which calls `speak(msg, show_fullscreen=True)` and updates `HologramUI` status.
5. User says `"pick up"` or `"reject"` -> `friday.pyw` clears `_pending_call` and calls `pc_control.answer_phone_link_call()` or `dismiss_phone_link_call()` (`Win+N` action center automation via `pyautogui`).

### 3. Reminders Flow (Active vs. Persistent Store)
- **Active path (`friday.pyw:L335-L340, L543-L558, L585-L592`)**: Parses `"remind me to <task> in <N> minutes"`, appends `{"text", "time"}` to in-memory `reminders`, schedules `threading.Timer(N * 60, speak)`, and also polls `reminders` every 20s in `background_tasks()`. Does not persist across restarts or notify mobile.
- **Persistent store path (`reminder_store.py`, currently unwired)**: `add_reminder()` writes `{"id", "text", "target", "sent"}` to `reminders_data.json` under `_lock`. `_scheduler_loop()` polls every 30s; when `now >= target`, `_fire()` sends the reminder to Telegram + Email via `mobile_sender.send_to_mobile()`, invokes optional speak/UI callbacks, and marks `"sent": True`.

### 4. Document Automation & File Analysis Flows
- **Document Creation (`friday.pyw:L426-L463` -> `doc_handler.py`)**: Extracts topic from voice command (or prompts via `listen()`), generates markdown via `ask_ai(..., for_doc=True)`, renders styled `.docx` (`#`/`##`/`###` headings, bullets, numbered lists, bold lines, blue dividers, timestamps) into `docs_folder`, opens it via `os.startfile()`, and caches path in `_last_created_doc` for `"send this"` or `"append"`.
- **File Analysis (`file_analyzer.py`, currently unwired)**: `extract_content(filepath)` dispatches by suffix (`.pdf` via `pdfplumber`/`PyPDF2`, `.docx`/`.doc` via `python-docx`, `.xlsx`/`.xls` via `openpyxl`, `.csv`, plain text encodings, or base64 image). `find_timings()` scans lines against `DATE_REGEXES`, `TIME_REGEXES`, and `DEADLINE_KEYWORDS` (returning top 5 prioritized hits). Images route to `analyze_with_gemini_vision()`, and `get_short_summary()` extracts the 2–3 sentence `SUMMARY` block for TTS.
