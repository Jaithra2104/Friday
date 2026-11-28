# External & Local Integrations

## External APIs & Cloud Services

### 1. Google Gemini API (`gemini-2.0-flash`)
- **Purpose**: Primary conversational AI brain (`friday.pyw:L60, L214-L234`) and multimodal image analysis (`file_analyzer.py:L235-L251`).
- **Endpoint**: `https://generativelanguage.googleapis.com/v1beta/models/gemini-2.0-flash:generateContent`
- **Transport / Auth**: HTTP POST via `requests` with `?key=<GEMINI_API_KEY>` query parameter (`timeout=20` in `friday.pyw:L225-L226`; `timeout=30` in `file_analyzer.py:L248`).
- **Payload Details**: Sends `system_instruction` (`FRIDAY_SYSTEM_PROMPT` or `DOC_SYSTEM_PROMPT`) and up to `MAX_HISTORY` (`10`) conversation turns in `friday.pyw:L216-L224`. In `file_analyzer.py:L240-L246`, sends `IMAGE_ANALYSIS_PROMPT` plus base64 `inline_data` with `mime_type`.

### 2. Groq API (`llama3-8b-8192`)
- **Purpose**: Secondary LLM fallback when Gemini fails (`friday.pyw:L61-L62, L237-L255, L274`).
- **Endpoint**: `https://api.groq.com/openai/v1/chat/completions`
- **Transport / Auth**: HTTP POST via `requests` with `Authorization: Bearer <GROQ_API_KEY>` (`timeout=15`), `model="llama3-8b-8192"`, `max_tokens=1000`, `temperature=0.7`.

### 3. Wikipedia (`wikipedia` library)
- **Purpose**: Tertiary factual knowledge fallback when both Gemini and Groq return `None` (`friday.pyw:L15, L276-L277, L303-L307`).
- **Mechanism**: Calls `wikipedia.summary(query, sentences=2)`.

### 4. DuckDuckGo Web Search (Instant Answer API + HTML Scraping)
- **Purpose**: Real-time web context injection into LLM prompts when `needs_realtime()` matches `REALTIME_KEYWORDS` (`friday.pyw:L166-L208, L261-L269`).
- **Primary Endpoint**: `https://api.duckduckgo.com/?q=<query>&format=json&no_html=1&skip_disambig=1` (`User-Agent: FridayAssistant/1.0`, `timeout=8`), extracting `AbstractText` and up to 4 `RelatedTopics`.
- **Fallback Scraping**: `https://html.duckduckgo.com/html/?q=<query>` (`User-Agent: Mozilla/5.0`, `timeout=8`), extracting up to 3 snippets matching regex `class="result__snippet"[^>]*>(.*?)</a>`.

### 5. Google Speech Recognition (Web Speech API)
- **Purpose**: Online speech-to-text for wake-word detection (`main_runner.py:L43`) and main voice command recognition (`friday.pyw:L147`).
- **Mechanism**: Calls `recognizer.recognize_google(audio)` from `SpeechRecognition` (uses the library's built-in default endpoint/key without user-supplied credentials).

### 6. Telegram Bot API
- **Purpose**: Outbound text notifications, file uploads, and compressed photo delivery to mobile (`mobile_sender.py:L24-L93`, invoked by `friday.pyw:L480, L490` and `reminder_store.py:L120`).
- **Endpoints**:
  - `https://api.telegram.org/bot<token>/sendMessage` (`timeout=10`, JSON body)
  - `https://api.telegram.org/bot<token>/sendDocument` (`timeout=30`, multipart file upload)
  - `https://api.telegram.org/bot<token>/sendPhoto` (`timeout=20`, multipart file upload)

### 7. Gmail SMTP (`smtp.gmail.com`)
- **Purpose**: Outbound plain-text emails and file attachments sent alongside Telegram in `send_to_mobile()` (`mobile_sender.py:L98-L162, L167-L198`).
- **Transport / Auth**: `smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=15)` with `server.login(email_sender, email_password)` (expects a Gmail App Password per `README.md:L131-L135`), sending `MIMEMultipart` / `MIMEBase` base64 attachments.

### 8. OpenWeatherMap API
- **Purpose**: Current weather lookup (`friday.pyw:L64, L310-L321`).
- **Endpoint**: `http://api.openweathermap.org/data/2.5/weather?q=<city>&appid=<WEATHER_API_KEY>&units=metric` via `requests.get(url)` (no `timeout` specified).
- **Status**: `WEATHER_API_KEY` is a hardcoded placeholder in `friday.pyw:L64`.

### 9. NewsAPI
- **Purpose**: Top headlines lookup by topic (`general`, `sports`, `technology`) (`friday.pyw:L65, L324-L332, L538-L540`).
- **Endpoint**: `https://newsapi.org/v2/top-headlines?q=<topic>&apiKey=<NEWS_API_KEY>&pageSize=3` via `requests.get(url)` (no `timeout` specified).
- **Status**: `NEWS_API_KEY` is a hardcoded placeholder in `friday.pyw:L65`.

### 10. Google Search & YouTube (Browser & Selenium)
- **Google Search**: Opens default browser to `https://www.google.com/search?q=<query>` via `webbrowser.open()` (`friday.pyw:L286-L288`).
- **YouTube**:
  - `"open youtube"` opens `https://youtube.com` via `webbrowser.open()` (`friday.pyw:L522-L524`).
  - `"play ... youtube"` automates Chrome via `selenium.webdriver.Chrome(options=options)` (`friday.pyw:L342-L359`), navigates to `https://www.youtube.com/results?search_query=<query>`, clicks `#video-title`, and runs JavaScript to unmute and play `<video>`.

> **Absent Integrations**: No Twilio or WhatsApp API integration exists in the codebase (though `twilio` is installed in the host Python environment, it is never imported).

---

## Local OS & System Integrations

### 1. Offline Speech Authentication (`vosk` + `pyaudio`)
- **Location**: `voice_auth.py:L8-L48`, called by `friday.pyw:L617`.
- **Mechanism**: Loads local Kaldi model `vosk-model-small-en-in-0.4/vosk-model-small-en-in-0.4`, opens a `pyaudio.PyAudio` input stream (`paInt16`, mono, `16000` Hz, `frames_per_buffer=8192`, `read(4096)`), and evaluates up to 5 recognized utterances for `"hello friday"`.

### 2. Microphone Capture (`SpeechRecognition` + `PyAudio`)
- **Locations**: `main_runner.py:L34-L42` (`timeout=5, phrase_time_limit=5`) and `friday.pyw:L136-L142` (`timeout=5, phrase_time_limit=8`).
- **Mechanism**: Uses `sr.Microphone()` with `adjust_for_ambient_noise(source, duration=0.5)` prior to `r.listen()`.

### 3. Windows Text-to-Speech (`pyttsx3` / SAPI5)
- **Location**: `friday.pyw:L105-L113, L130-L131`.
- **Mechanism**: Initializes `pyttsx3.init()`, sets rate `165`, selects the first system voice with `'female'` in `v.name.lower()` (or `voices[0]`), and speaks synchronously via `friday_tts.say(text); friday_tts.runAndWait()`.

### 4. Windows Phone Link Notification Watcher (`wpndatabase.db`)
- **Location**: `notification_watcher.py:L14-L143`, started by `friday.pyw:L610-L611`.
- **Mechanism**: Polls `%LOCALAPPDATA%\Microsoft\Windows\Notifications\wpndatabase.db` every 3 seconds in a daemon thread. Copies the locked SQLite database to a temporary `.db` file via `shutil.copy2`, queries the 20 latest `Notification` rows where `HandlerId` matches `%YourPhone%` or `%PhoneLink%`, parses XML payloads (`xml.etree.ElementTree`) for call keywords (`"incoming call"`, `"is calling"`, etc.), extracts caller name, and invokes `on_incoming_call(caller_name)` (`friday.pyw:L595-L599`).

### 5. Windows Core Audio Volume Control (`pycaw` + `comtypes` + `ctypes`)
- **Location**: `pc_control.py:L150-L183`, called by `friday.pyw:L409-L423`.
- **Mechanism**: Activates `IAudioEndpointVolume` on `AudioUtilities.GetSpeakers()` via COM (`CLSCTX_ALL`) to mute, unmute, step scalar volume by `±0.15`, or set an absolute percentage.

### 6. Windows Shell, Power, Apps & Recent Files
- **Application Launching**: `pc_control.py:L13-L41, L97-L116` maps 26 aliases (`chrome`, `word`, `vs code`, `whatsapp`, `telegram`, `settings` -> `ms-settings:`, etc.) and launches via `os.startfile()` (for `ms-` URIs) or `subprocess.Popen(..., shell=True)`.
- **Recent Documents**: `pc_control.py:L43-L81` globs `%APPDATA%\Microsoft\Windows\Recent\*.lnk`, sorts by `mtime`, and opens targets via `os.startfile()`.
- **Power & Session Control**: `pc_control.py:L135-L145` executes `os.system(...)` for `rundll32.exe user32.dll,LockWorkStation`, `rundll32.exe powrprof.dll,SetSuspendState 0,1,0`, `shutdown /s /t 5`, and `shutdown /r /t 5`.
- **Active Window Inspection**: `pc_control.py:L84-L92` wraps `win32gui.GetForegroundWindow()` / `GetWindowText()` (not currently called by `friday.pyw`).

### 7. UI Automation & Screenshots (`pyautogui`)
- **Screenshots**: `pc_control.py:L121-L130` captures desktop via `pyautogui.screenshot()` and saves PNGs to `~/Desktop`.
- **Phone Link Call Actions**: `pc_control.py:L188-L212` triggers `pyautogui.hotkey('win', 'n')` to open Windows Notification Center (and `pyautogui.press('escape')` to dismiss); `answer_phone_link_call()` opens the notification pane without clicking an Answer button (comment at `pc_control.py:L195-L196` notes `"user may need to click themselves"`).

### 8. System Tray & Desktop Overlays
- **System Tray (`pystray` + `Pillow`)**: `system_tray.py:L18-L84` draws a 64×64 RGBA arc-reactor icon and spawns/terminates `friday.pyw` via `subprocess.Popen`.
- **PySide6 Overlays**: `hologram_ui.py` (frameless, always-on-top, translucent `280×380` widget animated at `16ms` / ~60 FPS) and `fullscreen_ui.py` (frameless translucent fullscreen overlay using `Signal`s for cross-thread updates).
- **Legacy Tkinter Overlay**: `floating_ui.py` uses Windows `-transparentcolor black` and `ironman.jpg` (unused).

### 9. Local Document Generation & File Extraction
- **Word Creation**: `doc_handler.py:L53-L140` builds styled `.docx` files via `python-docx` and opens them with `os.startfile(filepath)`.
- **Multi-Format Extraction**: `file_analyzer.py:L28-L140` reads `.pdf` (`pdfplumber` / `PyPDF2`), `.docx`/`.doc` (`python-docx`), `.xlsx`/`.xls` (`openpyxl`), `.csv` (`csv`), plain text formats, and images (base64).

---

## Authentication & Credential Handling

- **Credential Storage**: Secrets are stored in plaintext JSON inside `chira_preferences.json` (`gemini_api_key`, `groq_api_key`, `telegram_bot_token`, `telegram_chat_id`, `email_sender`, `email_password`, `email_receiver`). All keys in the repository file currently hold placeholder values (e.g., `YOUR_GEMINI_API_KEY`, `YOUR_BOT_TOKEN`).
- **Git Tracking Risk**: `.gitignore:L28` leaves `chira_preferences.json` tracked (`# chira_preferences.json  (keep tracked but never commit real tokens)`), so populating real credentials directly in that file risks accidental git commits.
- **Loading Pattern**: `friday.pyw:L42-L47`, `mobile_sender.py:L14-L19`, and `doc_handler.py:L17-L22` read `"chira_preferences.json"` using a relative path and bare `except: return {}`.
- **Hardcoded Key Placeholders**: `friday.pyw:L64-L65` defines `WEATHER_API_KEY` and `NEWS_API_KEY` as inline string literals rather than reading them from `chira_preferences.json` or environment variables.
- **Voice Passphrase Gate**: `voice_auth.py:L35` checks for the hardcoded phrase `"hello friday"` (up to 5 attempts per call); `friday.pyw:L617-L620` loops `while not verify_voice():` indefinitely until authentication succeeds.

---

## Failure Modes & Fallbacks

- **AI Brain Fallback Chain (`friday.pyw:L274-L277`)**: `ask_gemini()` → `ask_groq()` → `get_summary_from_wikipedia()` → `"Sorry, I couldn't find anything relevant."`. Both `ask_gemini()` and `ask_groq()` catch all `Exception`s, log to stdout, and return `None`. Note: `conversation_history` still appends the user turn before calling `ask_ai()` and appends the fallback string as `"model"` (`friday.pyw:L271, L279`).
- **Web Search Fallback (`friday.pyw:L180-L208`)**: DuckDuckGo JSON API → DuckDuckGo HTML scraping (`html.duckduckgo.com/html/`) → `None` on exception (AI answers without live web context).
- **Weather & News Errors (`friday.pyw:L310-L332`)**: Bare `except: pass` swallows network/JSON/missing-key errors and returns `"Couldn't fetch weather for {city}."` or `"Couldn't fetch news."` (requests lack explicit timeouts).
- **Mobile Delivery Validation & Dual-Channel Reporting (`mobile_sender.py:L30, L50, L76, L105, L147, L167-L198`)**: Rejects missing credentials or values containing `"YOUR"` before making API/SMTP calls. `send_to_mobile()` attempts Telegram and Gmail independently and returns a combined status string reporting each channel (`succeeded` / `failed`).
- **Speech Recognition Timeouts & Network Errors (`friday.pyw:L143-L155`, `main_runner.py:L52-L57`)**: `sr.WaitTimeoutError`, `sr.UnknownValueError`, and Google API exceptions return `""` or continue the listener loop silently.
- **PDF & Text Parsing Fallbacks (`file_analyzer.py:L28-L70, L136-L139`)**: `pdfplumber` falls back on `ImportError` to `PyPDF2` (not installed in the current environment, so `ImportError` returns `None`); text reader tries `utf-8`, `cp1252`, then `latin-1`; unrecognized file extensions fall back to `_read_text()`.
- **Notification DB Locking (`notification_watcher.py:L39-L67`)**: Copies `wpndatabase.db` to a temp file to avoid Windows SQLite locks, deletes the temp file in `finally`, and falls back from XML element traversal to regex when extracting caller names (`_extract_caller`).
- **Relative Working Directory Sensitivity**: `friday.pyw`, `mobile_sender.py`, `doc_handler.py`, and `floating_ui.py` open `"chira_preferences.json"` and `"ironman.jpg"` using relative paths. `main_runner.py:L26` and `system_tray.py:L43` set `cwd=FRIDAY_DIR`, whereas launching `friday.pyw` directly from another working directory silently falls back to `{}` preferences.
- **Unwired / Stale Components**:
  - `reminder_store.py` (persistent JSON reminders with mobile delivery) is not imported in `friday.pyw`; `friday.pyw` instead uses an in-memory `reminders = []` list + `threading.Timer` that does not survive restarts.
  - `file_analyzer.py` is not imported in `friday.pyw`.
  - `start_friday.bat` and `.lnk` shortcuts reference the older path `C:\Users\jaith\OneDrive\Desktop\friday` (and `start_friday.bat` invokes `python friday.py` instead of `friday.pyw`).
