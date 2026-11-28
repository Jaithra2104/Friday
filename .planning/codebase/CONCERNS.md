# Codebase Concerns & Risk Audit

Audit of `c:\Users\jaith\Desktop\friday` covering all Python sources (`*.py`, `*.pyw`), batch launcher (`start_friday.bat`), configuration (`chira_preferences.json`), git metadata (`.gitignore`, `git ls-files`, `git status -s`), and documentation (`README.md`).

---

## 1. Security & Privacy Risks

### 1.1 Arbitrary Expression Evaluation (`eval()`) & Math Parser Hazards
- **`friday.pyw:L291-L300` (`evaluate_math`), called from `friday.pyw:L372-L376`**:
  - Strips characters outside `0-9 + - * / ( ) . \s ^` via `re.sub` (`friday.pyw:L295`) and passes the result directly to `eval(expression)` (`friday.pyw:L296`).
  - While the character whitelist blocks arbitrary function calls, `eval()` permits CPU/memory DoS expressions (e.g., nested exponentiation `**` from `"to the power of"` at `L294`).
  - `^` is whitelisted (`L295`), which in Python evaluates as bitwise XOR rather than exponentiation.
  - Global `expression.replace("x", "*")` (`L293`) corrupts words containing `'x'` (e.g., `"open excel 2019"`).

### 1.2 Command / Shell Injection & Unconfirmed Destructive Power Actions
- **`pc_control.py:L97-L116` (`open_app`)**:
  - Uses `subprocess.Popen(exe, shell=True)` (`L106`) and falls back to `subprocess.Popen(app_name, shell=True)` (`L112`) for unrecognized inputs. Using `shell=True` with raw strings introduces shell-injection risk if untrusted input reaches `open_app()`.
- **`pc_control.py:L135-L145` (`lock_pc`, `sleep_pc`, `shutdown_pc`, `restart_pc`) & `friday.pyw:L560-L566`**:
  - Invokes `os.system("rundll32.exe ...")` and `os.system("shutdown /s /t 5")` / `os.system("shutdown /r /t 5")` immediately with no confirmation prompt. Any speech-recognition false positive containing `"shutdown"` + `"pc"` or `"restart"` + `"pc"` triggers an immediate system reboot/shutdown.

### 1.3 Credential Management & Transport Security
- **`chira_preferences.json:L1-L11` & `.gitignore:L27-L29`**:
  - `chira_preferences.json` is tracked in git (`git ls-files`) with placeholder values (`"YOUR_GEMINI_API_KEY"`, `"YOUR_GROQ_API_KEY"`, `"YOUR_BOT_TOKEN"`, `"YOUR_CHAT_ID"`, `"YOUR_GMAIL@gmail.com"`, `"YOUR_GMAIL_APP_PASSWORD"`, `"YOUR_PHONE_EMAIL@gmail.com"`). `.gitignore:L28` leaves `# chira_preferences.json` commented out, making it easy to commit real API tokens and Gmail app passwords accidentally. (No live/raw secret tokens were present in the working tree during this audit.)
  - `chira_preferences.json:L2` and `friday.pyw:L50` contain a specific city default (`"Hyderabad"`).
- **`friday.pyw:L64-L65`**:
  - `WEATHER_API_KEY = "YOUR_OPENWEATHER_API_KEY"` and `NEWS_API_KEY = "YOUR_NEWSAPI_KEY"` are hardcoded placeholders in source rather than loaded from `chira_preferences.json`.
- **API keys in URL query strings & unencrypted HTTP**:
  - `friday.pyw:L225` (`ask_gemini`) and `file_analyzer.py:L248` (`analyze_with_gemini_vision`) transmit `GEMINI_API_KEY` as a URL query parameter (`params={"key": ...}`), risking key exposure in proxy/access logs.
  - `friday.pyw:L313` (`get_weather`) uses unencrypted `http://api.openweathermap.org/data/2.5/weather?q={city}&appid={WEATHER_API_KEY}&units=metric` without `https://` or `quote_plus(city)`.

### 1.4 Weak Authentication Gate & Continuous Cloud Audio Capture
- **`voice_auth.py:L12-L48` (`verify_voice`) & `friday.pyw:L617-L620`**:
  - Authentication checks only `"hello friday" in spoken_text.lower()` (`voice_auth.py:L35`) via Vosk speech-to-text—there is no speaker verification / voiceprint check. Any speaker or audio playback saying `"hello friday"` bypasses the gate.
  - `main_runner.py:L38-L57` (`listen_for_wake_word`) continuously streams ambient microphone audio to Google's web speech recognition endpoint (`recognizer.recognize_google(audio)` at `L43`) before authentication occurs.
  - `friday.pyw:L147` similarly sends all voice commands to `recognize_google`, and `friday.pyw:L214-L280` forwards up to `MAX_HISTORY = 10` conversation turns plus web snippets to Gemini/Groq APIs.

### 1.5 Insecure Temp File Creation & Sensitive Local Database Access
- **`notification_watcher.py:L14-L16, L39-L67` (`_copy_and_read_db`)**:
  - Reads `%LOCALAPPDATA%\Microsoft\Windows\Notifications\wpndatabase.db` every 3 seconds (`L128`) by copying it to `tempfile.mktemp(suffix=".db")` (`L43`). `tempfile.mktemp()` is deprecated due to predictable filename / TOCTOU race conditions; `NamedTemporaryFile` or `TemporaryDirectory` is safer.

### 1.6 Git-Tracked Build Artifacts & Binaries
- **`git ls-files` & `git status -s` vs. `.gitignore:L1-L5`**:
  - Even though `.gitignore` lists `__pycache__/` and `*.pyc`, three compiled bytecode files are tracked in git and currently modified in `git status -s`:
    - `__pycache__/floating_ui.cpython-313.pyc`
    - `__pycache__/hologram_ui.cpython-313.pyc` (modified)
    - `__pycache__/voice_auth.cpython-313.pyc` (modified)
  - Large binaries and Windows shortcut files are also committed to git: `chromedriver_win32/chromedriver.exe` (~12.2 MB), `vosk-model-small-en-in-0.4/` model files, `friday assistant.lnk`, and `main_runner.lnk`.

---

## 2. Reliability & Concurrency Bugs

### 2.1 PySide6 / Qt Thread-Safety Violations (`HologramUI`)
- **`hologram_ui.py:L87-L93` (`set_state`, `update_status`) & `friday.pyw:L124-L154, L599, L607-L632`**:
  - Unlike `FullscreenUI` (which uses Qt `Signal`/`Slot` marshaling via `_Signals` at `fullscreen_ui.py:L18-L20, L50-L53`), `HologramUI` has **no** thread-safe signal wrapper.
  - Background threads (`voice_loop` at `friday.pyw:L632`, `background_tasks` at `L607`, `notification_watcher` at `L611`, and `threading.Timer` at `L338`) call `ui.update_status(...)` and `ui.set_state(...)` directly, mutating `self.state`, `self.full_text`, `self.display_text`, and `self.text_index` concurrently with `HologramUI._animate()` (`hologram_ui.py:L97-L124`) running on the Qt GUI thread.

### 2.2 Main Thread Blocked Before Qt Event Loop Starts
- **`friday.pyw:L26, L90, L613-L633`**:
  - `QApplication` is instantiated (`L26`) and `ui.show()` is called (`L90`), then `speak(...)` (`L615`) and `while not verify_voice():` (`L617-L620`) block the main thread synchronously *before* `app.exec()` (`L633`).
  - `HologramUI`'s `QTimer` (`hologram_ui.py:L60-L62`) cannot fire and Qt window events go unprocessed during authentication, leaving the overlay frozen/unresponsive until authentication succeeds.

### 2.3 Concurrent Unsynchronized `pyttsx3` Access
- **`friday.pyw:L105, L122-L132, L338, L585-L598, L625-L630`**:
  - A single global `friday_tts = pyttsx3.init()` instance is invoked by `speak()` (`L130-L131`) from up to four threads (`voice_loop`, `background_tasks`, `threading.Timer` reminders, and `notification_watcher` -> `on_incoming_call`) without a `threading.Lock`. Concurrent `runAndWait()` calls can raise `RuntimeError: run loop already started` or corrupt SAPI state.

### 2.4 Broken Multi-Turn Groq Fallback Format
- **`friday.pyw:L237-L255` (`ask_groq`) & `L271, L279` (`ask_ai`)**:
  - `ask_ai` stores assistant turns in `conversation_history` using Gemini's role name `{"role": "model", "text": reply}` (`L279`).
  - `ask_groq` forwards `conversation_history[-MAX_HISTORY:]` directly to Groq's OpenAI-compatible `/chat/completions` endpoint (`L240-L241`) with `"role": "model"`, which is invalid for OpenAI/Groq chat schemas (expects `"assistant"`), causing Groq fallback requests to fail with HTTP 400 once history is non-empty.

### 2.5 Dual / Broken Reminder System & Unused `reminder_store.py`
- **`friday.pyw:L116, L335-L339, L585-L592` vs. `reminder_store.py`**:
  - `friday.pyw` stores reminders only in memory (`reminders = []` at `L116`), spawns a `threading.Timer(delay_min * 60, ...)` (`L338`), **and** checks `reminders` every 20 seconds in `background_tasks()` (`L585-L592`) comparing `r["time"] == now` (`%I:%M %p`). Because `threading.Timer` does not remove the entry from `reminders`, both mechanisms can fire the same reminder twice; `delay_min == 0` fires immediately in both; and if `background_tasks()` sleeps past the minute boundary or has no matching `delay_min`, reminders can be missed or lost on restart.
  - Meanwhile, `reminder_store.py` (which provides persistent JSON storage and mobile delivery) is never imported or started by `friday.pyw`.
  - Within `reminder_store.py` itself:
    - `add_reminder()` (`L67`) generates IDs via `f"{datetime.datetime.now().timestamp():.3f}"` (collision-prone within 1 ms).
    - `_save_all()` (`L53-L55`) writes directly to `reminders_data.json` instead of atomic temp-file + `os.replace`, risking JSON corruption on crash.
    - `_scheduler_loop()` (`L142-L158`) calls `_fire()` synchronously on the polling thread, blocking up to ~45s+ per reminder on Telegram/SMTP timeouts (`mobile_sender.py:L35, L130, L157`) and mutating `_loaded_ids` (`L108-L110`) without `_lock`.

### 2.6 Infinite Loops Without Backoff, Unbounded Growth & False Call Alerts
- **`main_runner.py:L38-L57` (`listen_for_wake_word`)**:
  - `with mic as source:` and `recognizer.adjust_for_ambient_noise(source, ...)` (`L39-L40`) sit outside the `try:` block (`L41`), so microphone initialization failures terminate the listener immediately.
  - General exceptions (`L56-L57`) loop immediately with no `time.sleep` backoff, risking tight CPU/log spin on persistent errors.
- **`friday.pyw:L617-L620`**:
  - `while not verify_voice():` retries infinitely on failure, reloading the Vosk `Model(model_path)` from disk (`voice_auth.py:L18`) on every 5-attempt cycle.
- **`notification_watcher.py:L19, L114-L128`**:
  - `_seen_ids` (`L19`) grows unboundedly in memory over long runs.
  - On startup (`_seen_ids` empty), historical Phone Link call notifications still present in the top 20 rows of `wpndatabase.db` (`L48-L56`) will immediately fire `on_incoming_call` as if they were live incoming calls.
- **`friday.pyw:L81, L271, L279`**:
  - `conversation_history` grows without bound (sliced only when building requests at `L217, L240`, never trimmed in place).

### 2.7 Resource Leaks, Abrupt Exits & Swallowed Exceptions
- **`friday.pyw:L342-L359` (`play_youtube_video`)**:
  - Spawns `driver = webdriver.Chrome(options=options)` (`L348`) and never stores or calls `driver.quit()` on completion or exception, leaking Chrome/ChromeDriver processes. Relies on fixed `t.sleep(3)` / `t.sleep(2)` instead of explicit WebDriver waits.
- **`voice_auth.py:L20-L47`**:
  - `stream` and `mic` (`pyaudio.PyAudio()`) lack a `try...finally` block; exceptions during `stream.read()` or `rec.AcceptWaveform()` leak audio handles.
- **`friday.pyw:L135-L155` (`listen`) & `L625-L630` (`voice_loop`)**:
  - Only `sr.WaitTimeoutError` is caught around `sr.Microphone()` / `r.listen()` (`L143`); an `OSError` (no microphone) crashes the `voice_loop` daemon thread silently.
- **`friday.pyw:L568-L572` & `system_tray.py:L62`**:
  - Both call `os._exit(0)`, bypassing `finally` blocks, Qt teardown, `pyttsx3` cleanup, and stdio flushing. Note `friday.pyw:L569` speaks `"Goodbye sir. I'll keep running in the background."` immediately before `os._exit(0)` terminates the entire process.
- **`floating_ui.py:L90-L103` (legacy standalone test)**:
  - Runs `ui.run()` (`tk.Tk.mainloop()`) on a background thread (`L92`) while calling `ui.fade_out()` / `ui.fade_in()` (`self.root.update()` / `self.root.attributes()`) from the main thread (`L99-L102`), violating Tkinter thread affinity.
- **Bare `except:` clauses**: Present in `friday.pyw:L46, L153, L299, L306, L319, L330, L549`, `doc_handler.py:L21`, `mobile_sender.py:L18`, `reminder_store.py:L49, L134`, `pc_control.py:L211`, and `notification_watcher.py:L66, L104`, masking `KeyboardInterrupt` and diagnostic errors.

---

## 3. Hardcoded Paths, Environment Assumptions & Portability Issues

### 3.1 Broken Batch Launcher (`start_friday.bat`)
- **`start_friday.bat:L2-L3`**:
  - Hardcodes `cd /d "C:\Users\jaith\OneDrive\Desktop\friday"` (username `jaith` + OneDrive Desktop path, whereas the repository resides at `C:\Users\jaith\Desktop\friday`).
  - Runs `python friday.py`, referencing a non-existent filename (actual entry point is `friday.pyw`).

### 3.2 Working-Directory-Sensitive Relative Paths & Unsafe Config Default
- **`friday.pyw:L44`, `doc_handler.py:L19`, `mobile_sender.py:L16`**:
  - Load `"chira_preferences.json"` via relative path instead of `os.path.dirname(os.path.abspath(__file__))`, silently falling back to `{}` if launched from another CWD. (`reminder_store.py:L22-L25` and `voice_auth.py:L13-L17` correctly use `__file__`.)
- **`floating_ui.py:L33`**:
  - Opens `"ironman.jpg"` by relative path.
- **`chira_preferences.json:L10` & `doc_handler.py:L25-L29`**:
  - `chira_preferences.json:L10` ships with `"docs_folder": "C:/Users/YourName/Documents"`. Without editing it, `doc_handler.py:L27-L28` runs `os.makedirs("C:/Users/YourName/Documents", exist_ok=True)`, creating a `YourName` folder under `C:\Users\` or failing with `PermissionError`.

### 3.3 Missing Dependency Manifest & Outdated `chromedriver_win32`
- **No `requirements.txt`, `pyproject.toml`, or lockfile**:
  - Dependencies are documented only as an unpinned `pip install` line in `README.md:L54`.
  - `file_analyzer.py:L41` falls back to `PyPDF2`, which is absent from `README.md:L54`.
  - Observed runtime is `Python 3.13.7` (`python -V`), with no version constraints or compatibility checks for binary/COM packages (`pyaudio`, `vosk`, `pycaw`, `comtypes`, `pywin32`, `PySide6`).
- **Outdated WebDriver binary (`chromedriver_win32/chromedriver.exe`)**:
  - Reports `ChromeDriver 114.0.5735.90` (`chromedriver.exe --version`), targeting Chrome 114 rather than current Chrome releases (and `friday.pyw:L348` calls `webdriver.Chrome(options=options)` without specifying a `Service` pointing to `chromedriver_win32/`).

### 3.4 Windows-Only Assumptions Without Platform Guards
- **`pc_control.py` & `doc_handler.py` & `notification_watcher.py`**:
  - Rely on `os.startfile()` (`pc_control.py:L70, L79, L104`; `doc_handler.py:L138`), `win32gui` (`pc_control.py:L87`), `pycaw`/`comtypes` (`pc_control.py:L157-L158`), `rundll32.exe`/`shutdown` (`pc_control.py:L136-L145`), `%APPDATA%\Microsoft\Windows\Recent` (`pc_control.py:L43`), `%LOCALAPPDATA%\Microsoft\Windows\Notifications\wpndatabase.db` (`notification_watcher.py:L14-L16`), and `pyautogui.hotkey('win', 'n')` (`pc_control.py:L192, L206`) with no `sys.platform` guards.
- **Vosk nested directory path (`voice_auth.py:L13-L17`)**:
  - Hardcodes doubly-nested `vosk-model-small-en-in-0.4/vosk-model-small-en-in-0.4`, matching the current extracted folder layout in the repo but differing from `README.md:L45, L77`.

---

## 4. Code Quality & Technical Debt

### 4.1 Mismatches Between `README.md` and Actual Code
| Documented in `README.md` | Actual State in Codebase | Location |
|---|---|---|
| `"analyze this file"` & `file_analyzer.py` integration | `file_analyzer.py` is **never imported or called** anywhere in `friday.pyw` | `README.md:L18, L40, L113, L152` vs. `friday.pyw:L28-L35` |
| Persistent reminders via `reminder_store.py` & `"list my reminders"` | `reminder_store.py` is **never imported** in `friday.pyw`; volatile in-memory list used instead; command check is `"list reminders"` (does not match `"list my reminders"`) | `README.md:L20, L42, L116-L117, L154` vs. `friday.pyw:L116, L552` |
| Set `GEMINI_API_KEY` / `GROQ_API_KEY` directly in `friday.pyw` (`L70-L74`); omitted from `chira_preferences.json` snippet (`L58-L68`) | `friday.pyw:L56-L58` loads both keys from `chira_preferences.json`, and `chira_preferences.json:L3-L4` includes them | `README.md:L58-L74` vs. `friday.pyw:L56-L58` |
| Project tree omits `start_friday.bat`, `chromedriver_win32/`, `ironman.jpg`, `.lnk` files | Present in repository root | `README.md:L29-L46` |

### 4.2 Monolithic Dispatch & Substring-Matching Hazards
- **`friday.pyw:L368-L580` (`handle_command`)**:
  - A 212-line `if/elif` block using naive `substring in cmd` checks with ordering collisions:
    - `"x"` and `"-"` in `any(op in cmd for op in ["+", "-", "x", ...])` (`L372`) match words like `"excel"`, `"text"`, `"next"`, `"exit"`, or `"e-mail"`. Combined with digits (e.g., `"open excel 2019"`), `evaluate_math()` evaluates `"2019"`, speaks `"The answer is 2019"`, and returns early (`L376`), shadowing `open_app` (`L390`).
    - `"time"` (`L379`) matches `"sometimes"` / `"timer"`; `"date"` (`L382`) matches `"update"` / `"candidate"`; `"news"` (`L538`) matches `"newspaper"`; `"bye"` / `"exit"` (`L568`) matches `"exit"` inside longer phrases.

### 4.3 Duplicated Logic
- **Preference loading**: `_load_prefs()` / `_load_config()` is duplicated across `friday.pyw:L42-L47`, `doc_handler.py:L17-L22`, and `mobile_sender.py:L14-L19` (all lacking `encoding="utf-8"` and `__file__`-relative path resolution).
- **Telegram & SMTP boilerplate**: `mobile_sender.py` repeats config loading and token validation across `send_telegram_message` (`L26-L31`), `send_telegram_file` (`L46-L51`), and `send_telegram_photo` (`L72-L77`), and repeats `smtplib.SMTP_SSL("smtp.gmail.com", 465)` setup in `send_email_file` (`L100-L137`) and `send_email_text` (`L142-L162`).
- **HUD corner drawing**: `_draw_corners()` is duplicated between `hologram_ui.py:L189-L206` and `fullscreen_ui.py:L194-L204`.

### 4.4 Dead Code, Unused Imports, Stubs & Minor Bugs
- **Unused/orphaned modules**: `file_analyzer.py`, `reminder_store.py`, and `floating_ui.py` (legacy reference per `README.md:L36`) are not imported by any active entry point.
- **Stubbed call answering**: `pc_control.py:L188-L201` (`answer_phone_link_call`) only opens Windows Action Center (`Win+N`) and logs `"This is approximate; user may need to click themselves"` without clicking an answer button.
- **Unused imports / variables / parameters**:
  - `friday.pyw:L36` (`import time as t` duplicates `L10`), `L122` (`priority=False` parameter never used).
  - `system_tray.py:L7` (`threading`), `fullscreen_ui.py:L8, L12, L15` (`threading`, `QPainterPath`, `QApplication`), `hologram_ui.py:L8` (`QPainterPath`, `QFontMetrics`), `doc_handler.py:L11` (`Inches`), `file_analyzer.py:L20, L23` (`json`, `quote_plus`), `pc_control.py:L68` (`desc` local variable), `main_runner.py:L18, L24` (`_friday_proc` assigned `CompletedProcess` and never read).
- **Document & scraper edge-case bugs**:
  - `doc_handler.py:L104-L105, L108-L109` accesses `p.runs[0]` unconditionally (raises `IndexError` on empty bullet/numbered items like `"- "`).
  - `doc_handler.py:L32-L35` (`_safe_filename`) can return `""`, saving `.docx` in `docs_folder`.
  - `friday.pyw:L202` HTML DuckDuckGo regex (`r'class="result__snippet"[^>]*>(.*?)</a>'`) lacks `re.DOTALL` and HTML entity unescaping (`html.unescape`).
- **No automated test suite or CI configuration**: No `tests/`, `test_*.py`, `pytest.ini`, or `.github/workflows/` exist; only manual `__main__` demos in `hologram_ui.py:L381-L400` and `floating_ui.py:L90-L104`.

---

## 5. Prioritized Risk Matrix & Recommendations

| Severity | Finding | Location | Recommended Action |
|---|---|---|---|
| **High** | Cross-thread mutations on `HologramUI` without Qt signals | `hologram_ui.py:L87-L93`, `friday.pyw:L124-L154, L599, L632` | Mirror `FullscreenUI._Signals` (`fullscreen_ui.py:L18-L20`) using Qt `Signal`s for `set_state` and `update_status`. |
| **High** | Main thread blocked by TTS + `verify_voice()` before `app.exec()` | `friday.pyw:L615-L620, L633` | Move `verify_voice()` and startup greeting into a worker thread/state machine after `app.exec()` starts. |
| **High** | Unsynchronized `pyttsx3` access across 4 threads | `friday.pyw:L105, L122-L132, L338, L585-L598` | Serialize `speak()` calls through a single dedicated TTS queue/worker thread or `threading.Lock`. |
| **High** | Groq fallback fails on `"role": "model"` history entries | `friday.pyw:L240-L241, L279` | Normalize stored history roles or map `"model"` -> `"assistant"` inside `ask_groq()`. |
| **High** | `chira_preferences.json` tracked in git with `.gitignore` entry commented out | `.gitignore:L28`, `chira_preferences.json:L1-L11` | Commit `chira_preferences.example.json` instead, gitignore `chira_preferences.json`, or load secrets from environment variables. |
| **High** | `os.system` power actions without confirmation & `shell=True` in `open_app` | `pc_control.py:L106, L112, L135-L145`, `friday.pyw:L560-L566` | Remove `shell=True` (pass arg lists / allowlist `APP_MAP`), and require verbal confirmation before `shutdown_pc` / `restart_pc`. |
| **Medium** | `eval()` math parser & `"x"` collision shadowing commands like `"open excel 2019"` | `friday.pyw:L291-L300, L372-L376` | Replace `eval()` with a safe AST math evaluator (`ast.parse`) and match math expressions with word/digit patterns rather than `"x"`/`"-"`. |
| **Medium** | `reminder_store.py` & `file_analyzer.py` implemented but never wired; dual in-memory timers double-fire | `friday.pyw:L116, L335-L339, L585-L592`, `reminder_store.py`, `file_analyzer.py` | Remove `reminders = []` + `background_tasks` duplicate loop, wire `reminder_store.start()` (with atomic writes + thread-safe `_fire`), and wire `file_analyzer.py` or update `README.md`. |
| **Medium** | Relative paths to `chira_preferences.json`, broken `start_friday.bat`, and `YourName` `docs_folder` | `friday.pyw:L44`, `doc_handler.py:L19, L27-L28`, `mobile_sender.py:L16`, `start_friday.bat:L2-L3`, `chira_preferences.json:L10` | Centralize config loading using `Path(__file__).resolve().parent`, default `docs_folder` to `~/Documents`, and fix `start_friday.bat` to launch `friday.pyw` via `%~dp0`. |
| **Medium** | Historical Phone Link calls fire on startup; unbounded `_seen_ids`; `tempfile.mktemp` race | `notification_watcher.py:L19, L43, L48-L56, L114-L128` | Seed `_seen_ids` on initial poll without firing alerts, use `tempfile.TemporaryDirectory`, and cap `_seen_ids` size. |
| **Medium** | Leaked Selenium `Chrome()` drivers, PyAudio streams, and `os._exit(0)` abrupt shutdown | `friday.pyw:L342-L359, L572`, `voice_auth.py:L20-L47`, `system_tray.py:L62` | Add `try...finally` cleanup in `verify_voice()`, manage/quit WebDriver instances, and replace `os._exit(0)` with clean `app.quit()` / stop events. |
| **Medium** | API keys sent in URL query strings and over plain HTTP; weak passphrase-only auth | `friday.pyw:L225, L313`, `file_analyzer.py:L248`, `voice_auth.py:L35` | Use `x-goog-api-key` header for Gemini, switch OpenWeatherMap to `https://` with `quote_plus`, and add retry backoff/lockout. |
| **Low** | Git-tracked `__pycache__/*.pyc` files, outdated `chromedriver_win32` (v114), missing `requirements.txt` | `git ls-files`, `chromedriver_win32/`, `README.md:L54` | Untrack `__pycache__` (`git rm --cached`), remove bundled `chromedriver_win32` (rely on Selenium Manager), and add a pinned `requirements.txt`. |
| **Low** | No automated tests, unused imports/dead code, `doc_handler.py` `p.runs[0]` edge cases | `doc_handler.py:L32-L35, L104-L109`, `pc_control.py:L188-L201`, `floating_ui.py` | Add unit tests for command routing, `doc_handler`, `file_analyzer`, and `reminder_store`; remove unused imports and legacy `floating_ui.py` or mark clearly. |
