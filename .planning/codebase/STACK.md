# Technology Stack

## Languages & Runtime

- **Primary Language**: Python (`3.13.7` observed in workspace environment via `python --version`)
- **GUI / Console-less Entry Point**: `.pyw` (`friday.pyw`) for Windows `pythonw.exe` execution without a console window, alongside standard `.py` modules (`main_runner.py`, `system_tray.py`, etc.)
- **Windows Batch Scripting**: `start_friday.bat` (`@echo off`, Windows `cmd.exe` batch)
- **Target Platform**: Windows-only. Code directly depends on Windows APIs, shell commands, and paths (`os.startfile`, `rundll32.exe`, `shutdown`, `%APPDATA%`, `%LOCALAPPDATA%`, `wpndatabase.db`, `pycaw`, `pywin32`, `.lnk` shortcuts).
- **Encoding Handling**: `friday.pyw:L5-L6`, `main_runner.py:L12-L13`, and `voice_auth.py:L5-L6` explicitly call `sys.stdout.reconfigure(encoding='utf-8', errors='replace')` to prevent `UnicodeEncodeError` on Windows console code pages.
- **Virtual Environment**: None present in the repository root (`.gitignore:L9-L11` ignores `venv/`, `env/`, `.venv/`).

---

## Dependencies & Packages

> **Note**: No `requirements.txt`, `pyproject.toml`, `setup.py`, or `Pipfile` exists in the repository. Dependencies are documented only via a `pip install` command in `README.md:L54` and module imports. Installed versions below were verified via `python -m pip show` in the workspace Python `3.13.7` environment.

### Third-Party Packages

| Package | Installed Version | Import Name / Symbols | Used In | Purpose |
|---|---|---|---|---|
| `PySide6` | `6.10.2` | `PySide6.QtCore`, `QtGui`, `QtWidgets` | `friday.pyw:L25`, `hologram_ui.py:L4-L11`, `fullscreen_ui.py:L9-L15` | Animated arc-reactor hologram widget & fullscreen overlay |
| `SpeechRecognition` | `3.14.3` | `speech_recognition` (`Recognizer`, `Microphone`) | `friday.pyw:L17`, `main_runner.py:L9` | Microphone capture & Google Web Speech API recognition |
| `pyttsx3` | `2.98` | `pyttsx3` | `friday.pyw:L18` | Offline text-to-speech via Windows SAPI5 |
| `vosk` | `0.3.45` | `vosk` (`Model`, `KaldiRecognizer`) | `voice_auth.py:L8` | Offline speech recognition for passphrase gate |
| `PyAudio` | `0.2.14` | `pyaudio` | `voice_auth.py:L9` (also required by `speech_recognition.Microphone`) | Raw 16 kHz mono PCM microphone streaming |
| `requests` | `2.32.5` | `requests` | `friday.pyw:L14`, `file_analyzer.py:L21`, `mobile_sender.py:L6` | HTTP requests to Gemini, Groq, DuckDuckGo, OpenWeather, NewsAPI, Telegram |
| `wikipedia` | `1.4.0` | `wikipedia` | `friday.pyw:L15` | Fallback factual summaries (`wikipedia.summary`) |
| `selenium` | `4.33.0` | `selenium.webdriver`, `Options`, `By` | `friday.pyw:L21-L23` | Automated Chrome launch & YouTube search/playback |
| `pillow` | `11.2.1` | `PIL.Image`, `ImageDraw`, `ImageTk` | `system_tray.py:L9`, `floating_ui.py:L2` | Programmatic tray icon rendering & legacy Tkinter image loading |
| `pystray` | `0.19.5` | `pystray` | `system_tray.py:L10` | Windows system tray icon & context menu |
| `PyAutoGUI` | `0.9.54` | `pyautogui` | `pc_control.py:L9` | Desktop screenshots (`screenshot()`) & hotkeys (`hotkey`, `press`) |
| `python-docx` | `1.2.0` | `docx` (`Document`, `Pt`, `RGBColor`, `Cm`, `WD_ALIGN_PARAGRAPH`, `oxml`) | `doc_handler.py:L10-L14`, `file_analyzer.py:L55` | Creating styled `.docx` documents & reading `.docx` files |
| `pycaw` | `20251023` | `pycaw.pycaw` (`AudioUtilities`, `IAudioEndpointVolume`) | `pc_control.py:L158` (lazy import in `set_volume`) | Windows Core Audio master volume & mute control |
| `comtypes` | `1.4.11` | `comtypes.CLSCTX_ALL` | `pc_control.py:L157` (lazy import in `set_volume`) | COM activation for `IAudioEndpointVolume` |
| `pywin32` | `310` | `win32gui` | `pc_control.py:L87` (lazy import in `get_active_window_title`) | Foreground window title inspection (helper currently uncalled) |
| `pdfplumber` | `0.11.9` | `pdfplumber` | `file_analyzer.py:L30` (lazy import in `_read_pdf`) | PDF text extraction |
| `PyPDF2` | *Not installed* | `PyPDF2` | `file_analyzer.py:L41` (lazy fallback in `_read_pdf`) | Fallback PDF reader if `pdfplumber` raises `ImportError` |
| `openpyxl` | `3.1.5` | `openpyxl` | `file_analyzer.py:L75` (lazy import in `_read_excel`) | Excel (`.xlsx`/`.xls`) workbook parsing |

### Key Standard Library Modules

- **Concurrency & Process Control**: `threading` (`friday.pyw`, `system_tray.py`, `reminder_store.py`, `notification_watcher.py`, `floating_ui.py`, `fullscreen_ui.py`), `subprocess` (`main_runner.py`, `system_tray.py`, `pc_control.py`), `queue` (`floating_ui.py`)
- **Filesystem & Paths**: `os`, `sys`, `glob` (`pc_control.py`), `pathlib.Path` (`doc_handler.py`, `file_analyzer.py`, `pc_control.py`), `shutil` & `tempfile` (`notification_watcher.py`)
- **Data, Serialization & Parsing**: `json` (`friday.pyw`, `voice_auth.py`, `doc_handler.py`, `file_analyzer.py`, `mobile_sender.py`, `reminder_store.py`), `re`, `csv` (`file_analyzer.py`), `base64` (`file_analyzer.py`), `sqlite3` & `xml.etree.ElementTree` (`notification_watcher.py`)
- **Networking & Email**: `smtplib`, `email.mime.*`, `email.encoders` (`mobile_sender.py`), `urllib.parse.quote_plus` (`friday.pyw`, `file_analyzer.py`), `webbrowser` (`friday.pyw`)
- **OS / Interop / Legacy UI**: `ctypes` (`pc_control.py:L156`), `datetime`, `time`, `math`, `random`, `tkinter` (`floating_ui.py:L1` — legacy UI noted in `README.md:L36` as kept for reference)

### Module Wiring Notes

- `file_analyzer.py` and `reminder_store.py` are implemented and listed in `README.md:L41-L42`, but neither is currently imported by `friday.pyw` (`friday.pyw` uses its own in-memory `reminders = []` list at `friday.pyw:L116, L335-L339, L543-L557, L585-L592`).
- `floating_ui.py` is unused by `friday.pyw` (superseded by `hologram_ui.py` and `fullscreen_ui.py`).

---

## Assets, Models & Binaries

- **`vosk-model-small-en-in-0.4/vosk-model-small-en-in-0.4/`**: Offline Kaldi/Vosk Indian English acoustic & language model (`README` inside directory: `"Indian English model for mobile Vosk applications"`). Loaded by `voice_auth.py:L13-L18`. Key files:
  - `am/final.mdl` (~13.8 MB)
  - `graph/Gr.fst` (~24.0 MB), `graph/HCLr.fst` (~10.4 MB), `graph/disambig_tid.int`, `graph/phones/`
  - `ivector/final.ie` (~8.3 MB), `ivector/final.dubm` (~168 KB), `ivector/final.mat`, `ivector/global_cmvn.stats`, `ivector/online_cmvn.conf`, `ivector/splice.conf`
  - `conf/mfcc.conf`, `conf/model.conf`
- **`chromedriver_win32/`**: Contains `chromedriver.exe` (~12.27 MB) and `LICENSE.chromedriver` (~248 KB). Note: `friday.pyw:L348` calls `webdriver.Chrome(options=options)` without specifying a `Service` executable path to `chromedriver_win32/chromedriver.exe`.
- **`ironman.jpg`** (17,661 bytes): Avatar image loaded via relative path in legacy `floating_ui.py:L33`.
- **`friday assistant.lnk`** (824 bytes, hidden) & **`main_runner.lnk`** (844 bytes, hidden): Windows desktop shortcuts.

---

## Configuration & Persistence

- **`chira_preferences.json`**: JSON configuration file tracked in git (`README.md:L57-L68`, `.gitignore:L28`). Currently contains placeholder values in the repository:
  - `city` (string, e.g. `"Hyderabad"`)
  - `gemini_api_key` (placeholder `"YOUR_GEMINI_API_KEY"`)
  - `groq_api_key` (placeholder `"YOUR_GROQ_API_KEY"`)
  - `telegram_bot_token` (placeholder `"YOUR_BOT_TOKEN"`)
  - `telegram_chat_id` (placeholder `"YOUR_CHAT_ID"`)
  - `email_sender` (placeholder `"YOUR_GMAIL@gmail.com"`)
  - `email_password` (placeholder `"YOUR_GMAIL_APP_PASSWORD"`)
  - `email_receiver` (placeholder `"YOUR_PHONE_EMAIL@gmail.com"`)
  - `docs_folder` (placeholder `"C:/Users/YourName/Documents"`)
  - Loaded via relative path `"chira_preferences.json"` in `friday.pyw:L42-L47`, `doc_handler.py:L17-L22`, and `mobile_sender.py:L14-L19`.
- **Hardcoded Key Placeholders in Source**: `friday.pyw:L64-L65` defines `WEATHER_API_KEY` and `NEWS_API_KEY` as placeholder literals directly in Python rather than reading from `chira_preferences.json` or environment variables.
- **`reminders_data.json`**: Gitignored runtime persistence file (`.gitignore:L25`) used by `reminder_store.py:L22-L101` to store reminder records (`id`, `text`, `target` formatted `%Y-%m-%d %H:%M`, `sent` boolean). Not currently present in workspace root because `reminder_store.py` is not wired into `friday.pyw`.
- **`.gitignore`**: Excludes Python caches (`__pycache__/`, `*.pyc`, `*.pyo`, `*.pyd`, `*.pyw~`), virtualenvs (`venv/`, `env/`, `.venv/`), IDE files (`.vscode/`, `.idea/`, `*.suo`, `*.user`), OS metadata (`.DS_Store`, `Thumbs.db`, `desktop.ini`), `reminders_data.json`, and `*.log`. Comments out `chira_preferences.json` so the template stays tracked (`# chira_preferences.json  (keep tracked but never commit real tokens)`).
- **Environment Variables**: No `.env` file or `os.environ` secret loading is used. Only Windows path variables `%APPDATA%` (`pc_control.py:L43`) and `%LOCALAPPDATA%` (`notification_watcher.py:L15`) are expanded via `os.path.expandvars`.
- **Runtime File Outputs**:
  - Word documents (`.docx`) saved to `docs_folder` (fallback `~/Documents`) in `doc_handler.py:L25-L29, L131-L135`.
  - Screenshots (`friday_screenshot_YYYYMMDD_HHMMSS.png`) saved to `~/Desktop` in `pc_control.py:L121-L130`.

---

## Build / Packaging / Launch

- **Build / Packaging**: None. No `pyproject.toml`, `setup.py`, `requirements.txt`, PyInstaller spec, or CI/CD workflows exist in the repository.
- **Test Suite**: None. No `tests/` directory or `pytest` suite exists; `floating_ui.py:L90-L104` and `hologram_ui.py:L381-L400` include `if __name__ == "__main__":` manual demo loops only.
- **Launch Entry Points**:
  - `main_runner.py` (`python main_runner.py`): Recommended wake-word listener (`README.md:L86-L90`); spawns `[sys.executable, "friday.pyw"]` with `cwd=FRIDAY_DIR` via `subprocess.run` when `"hello friday"` or `"hey friday"` is heard.
  - `friday.pyw` (`python friday.pyw`): Direct launch (`README.md:L92-L95`).
  - `system_tray.py` (`python system_tray.py`): Background Windows tray launcher (`README.md:L97-L101`); spawns `[sys.executable, "friday.pyw"]` with `cwd=FRIDAY_DIR` via `subprocess.Popen` on `"Show Friday"`.
- **Legacy / Stale Launchers**:
  - `start_friday.bat` (`84` bytes): Executes `cd /d "C:\Users\jaith\OneDrive\Desktop\friday"` followed by `python friday.py` — both the `OneDrive` path and `friday.py` filename (now `friday.pyw`) are stale relative to the current workspace (`c:\Users\jaith\Desktop\friday`).
  - `friday assistant.lnk` & `main_runner.lnk`: Both point to `C:\Users\jaith\OneDrive\Desktop\friday\friday.pyw` and `C:\Users\jaith\OneDrive\Desktop\friday\main_runner.py` with `WorkingDirectory` set to `C:\Users\jaith\OneDrive\Desktop\friday`.
