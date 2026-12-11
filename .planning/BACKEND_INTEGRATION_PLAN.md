# FRIDAY 2.0 — Windows Desktop Automation & Backend Integration Plan

## Architectural Overview

Integrate the completed React + Three.js (`ui/frontend/`) + PySide6 `QWebEngineView` (`ui/desktop_shell.py`) frontend with the existing Python backend (`friday.pyw`, `pc_control.py`, `voice_auth.py`, `doc_handler.py`, `file_analyzer.py`, `mobile_sender.py`, `reminder_store.py`, `notification_watcher.py`, `main_runner.py`, `system_tray.py`) using a secure, modular Windows 11 automation layer.

```
[PySide6 QMainWindow + QWebEngineView]
  ├── ui/frontend/dist/index.html (React + Three.js 3D Reactor + HUD)
  └── QWebChannel (local in-process trusted bridge only)
        ↕  desktop_bridge.py
[Core Orchestrator: friday.pyw]
  ├── voice_engine.py       (reuses voice_auth.py Vosk gate + COM SpeechWorker + SR)
  ├── command_engine.py     (NLP intent + entity extraction)
  ├── action_dispatcher.py  (allowlisted router + confirmation gate + audit log)
  ├── app_launcher.py       (Windows StartApps/UWP, Start Menu .lnk, Registry, PATH, aliases)
  ├── system_control.py     (extends pc_control.py: pycaw volume, WMI brightness, ms-settings, power)
  ├── file_manager.py       (known folders, safe file open, scoped search)
  ├── doc_handler.py        (existing Word doc creation)
  ├── file_analyzer.py      (existing multi-format & Gemini Vision analyzer)
  ├── reminder_store.py     (existing persistent JSON scheduler, hardened)
  ├── mobile_sender.py      (existing Telegram + Gmail sender)
  └── notification_watcher.py (existing Phone Link wpndatabase.db call detector)
```

---

## Phased Execution Plan

### Phase A — Core Windows Discovery & Automation Modules
1. **`app_launcher.py`**:
   - Discover installed apps via `Get-StartApps` (UWP/Store AUMIDs + Start apps), Start Menu `.lnk` shortcuts (`WScript.Shell`), Windows Registry Uninstall & `App Paths` (`winreg`), `%LOCALAPPDATA%\Microsoft\WindowsApps`, `shutil.which` / system32 EXEs, and custom paths from `chira_preferences.json`.
   - Resolve natural-language aliases (`vs code`, `chrome`, `google chrome`, `whatsapp`, `telegram`, `spotify`, `notepad`, `calculator`, `file explorer`, `settings`, `task manager`, etc.) + fuzzy matching.
   - Safe launching without `shell=True` (`explorer.exe shell:AppsFolder\<AppID>`, `os.startfile`, `subprocess.Popen([exe], shell=False)`), process launch verification via `psutil`, clear missing-app errors, plus window enumeration/switching (`win32gui`) and safe process closing with confirmation.
2. **`system_control.py`** (extending & preserving `pc_control.py`):
   - Update `pc_control.open_app` to delegate safely to `app_launcher.launch_app` (removing `shell=True`).
   - Add `get_volume_state()`, WMI/CIM screen brightness control (`get_brightness`, `set_brightness`), Wi-Fi/Bluetooth/Settings URIs (`ms-settings:network-wifi`, `ms-settings:bluetooth`, `ms-settings:`), live CPU/memory telemetry via `psutil`, and confirmation-gated `sleep_pc`, `shutdown_pc`, `restart_pc`.
3. **`file_manager.py`**:
   - Open `Downloads`, `Documents`, `Desktop`, `Pictures`, `Music`, `Videos`, or requested paths safely; scoped search across user directories without scanning `C:\`.

### Phase B — Natural Language Command Engine & Safe Dispatcher
4. **`command_engine.py`**:
   - Separate wake-prefix stripping, normalization, intent classification, and entity extraction (multi-app launches, natural phrasing like `"Can you launch WhatsApp?"`, `"I want to use Spotify"`, `"Friday, bring up Chrome"`, web/YouTube queries, folders, files, volume/brightness, settings, reminders, docs, AI fallback).
5. **`action_dispatcher.py`**:
   - Allowlisted intent → handler dispatch (never runs raw voice text in a shell).
   - Confirmation gate for destructive/disruptive actions (`shutdown`, `restart`, `sleep`, `close_app`).
   - Safe `ast` math evaluation (replacing `eval()`), Groq `"assistant"` role fix, CWD-safe `chira_preferences.json` config loader, and non-sensitive audit logging (`friday_actions.log`).
   - Real-time execution stage callbacks (`IDLE`, `LISTENING`, `PROCESSING`, `EXECUTING`, `SPEAKING`, `SUCCESS`, `ERROR`).

### Phase C — Voice Engine, Desktop Bridge & `friday.pyw` Integration
6. **`voice_engine.py`** & **`voice_auth.py` hardening**:
   - Wrap `voice_auth.verify_voice()` audio resources in `try...finally` while preserving `"hello friday"` passphrase gate.
   - Dedicated COM-initialized (`pythoncom.CoInitialize()`) `SpeechWorker` queue for `pyttsx3` so background threads and `voice_loop` never collide on `runAndWait()`.
   - Resilient `SpeechRecognition` capture with `OSError` / timeout handling and state/status callbacks.
7. **`desktop_bridge.py`** & **`ui/desktop_shell.py`** & **`ui/frontend/`**:
   - Connect `QWebChannel` `FridayDesktopBridge` to real Python handlers (`dispatch_command` returns `{"handled": true, "result": ...}`) and stream live `bridge_event` updates (`state`, `status`, `intentTelemetry`, `transcript`, `remindersUpdated`, `incomingCall`, `telemetry`, `confirmRequest`, `toast`).
   - Enhance `ui/frontend/` to display backend execution states (`IDLE`, `LISTENING`, `PROCESSING`, `EXECUTING`, `SPEAKING`, `SUCCESS`, `ERROR`), recognized command, detected intent, current action, execution result, dynamic app launcher search/catalog, brightness & Wi-Fi/Bluetooth controls, and confirmation flow.
   - Wire `friday.pyw` to launch the integrated `FridayDesktopWindow` + `voice_engine` + `reminder_store` + `file_analyzer` + `notification_watcher` cleanly (preserving `main_runner.py` and `system_tray.py` entry points).

### Phase D — Real Windows 11 Verification & Documentation
8. Automated & live Windows 11 integration verification covering all 15 test cases (`WhatsApp`, `Chrome`, `VS Code`, `Spotify` missing-app handling, `Notepad`, `Calculator`, `File Explorer`, dynamic app discovery, website launch, volume adjustment, folder open, voice command pipeline, UI state sync, error/confirmation flows).
9. Update `ui/INTEGRATION_GUIDE.md` and `README.md` with complete backend connection docs and file inventory.
