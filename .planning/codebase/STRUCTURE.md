# Repository Structure

## Repository Directory Layout

Top-level workspace at `c:\Users\jaith\Desktop\friday`:

```text
friday/
├── .git/                         # Git repository metadata
├── .planning/
│   └── codebase/                 # Generated codebase documentation
├── __pycache__/                  # Python 3.13 bytecode cache (.cpython-313.pyc)
├── chromedriver_win32/           # Bundled ChromeDriver binary for Selenium
│   ├── chromedriver.exe          # 12.27 MB Win32 ChromeDriver executable
│   └── LICENSE.chromedriver
├── vosk-model-small-en-in-0.4/   # Offline Vosk Indian-English speech model
│   └── vosk-model-small-en-in-0.4/
│       ├── am/final.mdl
│       ├── conf/{mfcc.conf, model.conf}
│       ├── graph/{Gr.fst, HCLr.fst, disambig_tid.int, phones/word_boundary.int}
│       ├── ivector/{final.dubm, final.ie, final.mat, global_cmvn.stats, online_cmvn.conf, splice.conf}
│       └── README
├── .gitignore                    # Ignores __pycache__, venvs, IDE files, reminders_data.json, *.log
├── chira_preferences.json        # User preferences & API/SMTP/Telegram config (placeholders)
├── doc_handler.py                # Word (.docx) document generator and appender
├── file_analyzer.py              # Multi-format file & image analyzer (not wired to friday.pyw)
├── floating_ui.py                # Legacy Tkinter floating avatar UI (unused reference)
├── friday assistant.lnk          # Windows shortcut (binary .lnk)
├── friday.pyw                    # Core AI assistant brain, command router, TTS/STT loop
├── fullscreen_ui.py              # PySide6 full-screen response overlay
├── hologram_ui.py                # PySide6 animated arc-reactor HUD widget
├── ironman.jpg                   # Avatar image asset (17.6 KB, used by floating_ui.py)
├── main_runner.lnk               # Windows shortcut (binary .lnk)
├── main_runner.py                # Background wake-word listener launching friday.pyw
├── mobile_sender.py              # Telegram Bot API + Gmail SMTP sender
├── notification_watcher.py       # Windows Phone Link SQLite notification poller
├── pc_control.py                 # Windows app launcher, recent docs, volume, screenshot, power
├── README.md                     # Project overview, setup instructions, command reference
├── reminder_store.py             # Persistent JSON reminder scheduler (not wired to friday.pyw)
├── start_friday.bat              # Legacy batch launcher pointing to old OneDrive path / friday.py
├── system_tray.py                # Windows system tray background launcher (pystray)
└── voice_auth.py                 # Offline Vosk passphrase authentication gate
```

---

## Module-by-Module Inventory

### Core & Launchers

| File | Lines | Purpose | Key Classes / Functions |
|---|---|---|---|
| `friday.pyw` | 633 | Main assistant brain, `QApplication` host, TTS/STT loop, AI routing, and command dispatcher | `_load_prefs`, `speak`, `listen`, `greet`, `needs_realtime`, `fetch_web_context`, `ask_gemini`, `ask_groq`, `ask_ai`, `search_web`, `evaluate_math`, `get_summary_from_wikipedia`, `get_weather`, `get_news`, `set_reminder`, `play_youtube_video`, `handle_command`, `background_tasks`, `on_incoming_call`, `voice_loop` |
| `main_runner.py` | 61 | Background wake-word daemon listening via Google STT for `"hello friday"` / `"hey friday"` and running `friday.pyw` | `run_friday`, `listen_for_wake_word` |
| `system_tray.py` | 87 | Windows system tray icon (`pystray`) with `"Show Friday"` and `"Exit"` menu actions | `_create_icon_image`, `_launch_friday`, `_stop_friday`, `_on_show`, `_on_exit`, `run_tray` |
| `start_friday.bat` | 4 | Legacy batch launcher (`cd /d "C:\Users\jaith\OneDrive\Desktop\friday"`, `python friday.py`) | Batch script |

### UI Modules

| File | Lines | Purpose | Key Classes / Functions |
|---|---|---|---|
| `hologram_ui.py` | 400 | Frameless, translucent, always-on-top `PySide6` arc-reactor HUD with 60 fps ring/particle/wave animations and typewriter status box | `HologramUI` (`set_state`, `update_status`, `_animate`, `paintEvent`, `_draw_corners`, `_draw_rings`, `_draw_core`, `_draw_wave`, `_draw_panel`, `_draw_maximize_btn`, `mousePressEvent`, `mouseMoveEvent`) |
| `fullscreen_ui.py` | 235 | Thread-safe `PySide6` full-screen overlay for long AI answers and incoming call alerts | `_Signals`, `FullscreenUI` (`show_response`, `hide_overlay`, `_do_show`, `_do_hide`, `_animate`, `paintEvent`, `_draw_corners`, `_draw_close_btn`, `mousePressEvent`, `mouseMoveEvent`, `keyPressEvent`) |
| `floating_ui.py` | 104 | Legacy Tkinter borderless UI using `ironman.jpg` and a `queue.Queue` (unused by `friday.pyw`) | `FloatingUI` (`update_status`, `hide`, `show`, `fade_in`, `fade_out`, `process_queue`, `run`) |

### Capabilities, Auth & Integrations

| File | Lines | Purpose | Key Classes / Functions |
|---|---|---|---|
| `voice_auth.py` | 48 | Offline passphrase gate (`"hello friday"`, 5 attempts) using Vosk + PyAudio | `verify_voice` |
| `pc_control.py` | 212 | Windows automation: app launching (`APP_MAP`), recent `.lnk` docs, active window title, Desktop screenshots, power controls, `pycaw` volume, Phone Link hotkeys | `APP_MAP`, `get_recent_docs`, `open_recent_docs`, `open_file_by_name`, `get_active_window_title`, `open_app`, `take_screenshot`, `lock_pc`, `sleep_pc`, `shutdown_pc`, `restart_pc`, `set_volume`, `answer_phone_link_call`, `dismiss_phone_link_call` |
| `doc_handler.py` | 162 | Creates styled `.docx` files from markdown-formatted AI output and appends to recent docs | `_load_prefs`, `get_docs_folder`, `_safe_filename`, `_add_horizontal_line`, `create_doc_from_content`, `get_last_created_doc`, `append_to_last_doc` |
| `mobile_sender.py` | 198 | Sends messages, documents, and photos to mobile via Telegram Bot API and Gmail SMTP SSL | `_load_config`, `send_telegram_message`, `send_telegram_file`, `send_telegram_photo`, `send_email_file`, `send_email_text`, `send_to_mobile` |
| `notification_watcher.py` | 143 | Polls a temporary copy of Windows `wpndatabase.db` every 3s for Phone Link incoming call notifications | `set_call_callback`, `get_pending_call`, `clear_pending_call`, `_copy_and_read_db`, `_extract_caller`, `_is_call_notification`, `_poll_loop`, `start_watching`, `stop_watching` |
| `file_analyzer.py` | 272 | Extracts content from PDF/DOCX/Excel/CSV/text/images, detects dates/deadlines, and runs Gemini Vision analysis (currently unwired in `friday.pyw`) | `_read_pdf`, `_read_docx`, `_read_text`, `_read_excel`, `_read_csv`, `_image_to_base64`, `extract_content`, `find_timings`, `analyze_with_gemini_vision`, `get_short_summary` |
| `reminder_store.py` | 178 | Thread-safe persistent reminder store backed by `reminders_data.json` with 30s scheduler and mobile/TTS firing (currently unwired in `friday.pyw`) | `set_callbacks`, `_load_all`, `_save_all`, `add_reminder`, `get_pending_reminders`, `get_all_reminders`, `delete_reminder`, `mark_sent`, `_fire`, `_scheduler_loop`, `start`, `announce_pending` |

### Configuration, Docs & Assets

| File | Lines / Size | Purpose | Notes |
|---|---|---|---|
| `chira_preferences.json` | 11 lines | JSON config for city, Gemini/Groq API keys, Telegram bot token/chat ID, Gmail credentials, `docs_folder` | Currently holds placeholder values (`YOUR_*`); tracked in git |
| `.gitignore` | 31 lines | Git ignore rules | Excludes `__pycache__/`, `*.pyc`, `venv/`, `.vscode/`, `reminders_data.json`, `*.log` |
| `README.md` | 167 lines | Setup guide, dependency install command, voice command table, architecture diagram | Documents `file_analyzer.py` and `reminder_store.py` features |
| `ironman.jpg` | 17,661 bytes | Iron Man portrait image | Loaded via relative path by `floating_ui.py` |
| `friday assistant.lnk` | 824 bytes | Windows shortcut file | Binary `.lnk` at project root |
| `main_runner.lnk` | 844 bytes | Windows shortcut file | Binary `.lnk` at project root |

---

## Where to Add New Functionality

### 1. New Voice Commands or PC Actions
- **Simple app launch**: Add an entry (`"spoken name": "executable.exe"`) to `APP_MAP` in `pc_control.py:L13-L41`. The existing `"open" in cmd and any(app in cmd for app in pc_control.APP_MAP)` branch in `friday.pyw:L390-L394` will automatically match it.
- **New PC/OS automation**: Add a helper function in `pc_control.py` and add a corresponding `elif` keyword branch in `handle_command(cmd)` inside `friday.pyw:L368-L580` **before** the final `else:` AI fallback (`friday.pyw:L575`).
- **New real-time web triggers**: Add trigger words to `REALTIME_KEYWORDS` in `friday.pyw:L166-L172` so `needs_realtime()` injects DuckDuckGo context before querying Gemini/Groq.

### 2. Wiring Existing Unconnected Modules (`file_analyzer.py`, `reminder_store.py`)
- **File analysis**: Import `file_analyzer` in `friday.pyw`, add a file-picker + analysis branch in `handle_command()` (e.g., matching `"analyze"`), pass extracted text to `ask_ai()` with `file_analyzer.ANALYSIS_SYSTEM_PROMPT` (or images to `file_analyzer.analyze_with_gemini_vision()`), and speak `file_analyzer.get_short_summary()` while displaying full output via `fs_ui.show_response()`.
- **Persistent reminders**: Import `reminder_store` in `friday.pyw`, call `reminder_store.set_callbacks(speak, ui.update_status)` and `reminder_store.start()` in `__main__`, optionally call `reminder_store.announce_pending(speak)` after auth, and route `"remind me to"` / `"list reminders"` in `handle_command()` to `reminder_store.add_reminder()` / `get_pending_reminders()` instead of the volatile `reminders = []` list.

### 3. New UI Modes or Visual States
- **New `HologramUI` states**: Extend `_state_colors()`, `state_labels`, and wave/ring drawing logic in `hologram_ui.py:L77-L84, L113-L118, L318`. When calling `HologramUI` methods from worker threads, consider migrating `set_state` / `update_status` to Qt `Signal` objects (matching the pattern in `fullscreen_ui.py:L18-L65`) for thread safety.
- **New `PySide6` overlays or panels**: Follow the `FullscreenUI` pattern in `fullscreen_ui.py` (`QWidget` subclass with `FramelessWindowHint`, `WindowStaysOnTopHint`, `WA_TranslucentBackground`, and `_Signals` for cross-thread invocation), then instantiate and control it from `friday.pyw`.

### 4. New Config Keys, Integrations, or Watchers
- **Configuration**: Add new keys to `chira_preferences.json` (never commit real secrets) and read them via `_load_prefs()` in `friday.pyw` or module-local config loaders.
- **Notification / background watchers**: Follow `notification_watcher.py` — encapsulate polling in a daemon thread with `set_*_callback()`, `start_watching()`, and `stop_watching()`, and register the callback in `friday.pyw:__main__`.
- **Outbound delivery channels**: Add sender functions alongside Telegram and Gmail SMTP in `mobile_sender.py` and invoke them from `send_to_mobile()`.
