# FRIDAY 2.0 — Frontend-to-Backend Integration Guide

This document describes the live **QWebChannel** integration between the **FRIDAY 2.0 Holographic UI** (`ui/frontend/` + `ui/desktop_shell.py`) and the **Windows 11 Python backend**.

---

## 1. Architecture & Module Map

```
friday.pyw (entry point)
  └── ui/desktop_shell.py (PySide6 QMainWindow + QWebEngineView)
        └── QWebChannel ("fridayBridge" — local in-process only)
              ↕  desktop_bridge.py (FridayBackendBridge)
                ├── voice_engine.py        (SpeechWorker COM SAPI5 + SR capture + voice_auth.py)
                ├── command_engine.py      (NL normalization, intent & entity extraction)
                ├── action_dispatcher.py   (allowlisted action router, AST math, confirmation gate, audit log)
                ├── app_launcher.py        (StartApps/UWP, Start Menu .lnk, Registry, WindowsApps, PATH, aliases)
                ├── system_control.py      (pycaw volume, WMI brightness, ms-settings, telemetry, power)
                ├── file_manager.py        (known folders + scoped desktop/downloads/documents search)
                ├── pc_control.py          (volume interface, recent docs, screenshot, Phone Link helpers)
                ├── doc_handler.py         (Word .docx generation & append)
                ├── file_analyzer.py       (PDF/DOCX/XLSX/CSV/TXT/Image analysis & timing extraction)
                ├── reminder_store.py      (atomic persistent JSON reminders + async mobile dispatch)
                ├── mobile_sender.py       (Telegram Bot + Gmail SMTP)
                └── notification_watcher.py(Phone Link wpndatabase.db call detector)
```

---

## 2. Trusted QWebChannel Actions (`QtBridge.ts` → `desktop_bridge.py`)

All requests go through `FridayBackendBridge.dispatch_command(json_string)` with an allowlisted action name (arbitrary shell/process execution is never exposed):

| Action | Payload | Backend Target |
|---|---|---|
| `verifyPassphrase` | `{ phrase }` | `VoiceEngine.unlock_by_text` |
| `triggerVoiceAuth` | `{}` | `VoiceEngine.run_voice_auth` → `voice_auth.verify_voice` |
| `lockAssistant` | `{}` | `VoiceEngine.lock` |
| `toggleListening` | `{}` | `VoiceEngine.set_listening_enabled` |
| `sendTextCommand` | `{ command }` | `ActionDispatcher.dispatch_text` |
| `listApps` / `refreshApps` | `{}` | `app_launcher.list_installed_apps` / `refresh_catalog` |
| `launchApp` / `focusApp` | `{ appName }` | `app_launcher.launch_app` / `focus_app` |
| `setVolume` / `toggleMute` | `{ level }` / `{}` | `system_control.set_volume` / `get_volume_state` |
| `setBrightness` | `{ level }` | `system_control.set_brightness` |
| `openSettings` | `{ section }` | `system_control.open_settings` (`ms-settings:*`) |
| `openFolder` | `{ folder }` | `file_manager.open_folder` |
| `openRecentDocs` | `{}` | `pc_control.open_recent_docs` |
| `takeScreenshot` | `{}` | `system_control.take_screenshot` |
| `executePowerAction` | `{ action }` | `system_control.execute_power_action` |
| `confirmPending` | `{ accept }` | `ActionDispatcher.dispatch_intent` (`CONFIRM_YES`/`CONFIRM_NO`) |
| `listReminders` / `addReminder` / `deleteReminder` | `{...}` | `reminder_store` |
| `analyzeLocalFile` | `FilePayload` | `file_analyzer` + `ActionDispatcher.ask_ai` |
| `generateDocument` | `{ topic }` | `ActionDispatcher.ask_ai` + `doc_handler.create_doc_from_content` |
| `sendToMobile` | `{ text?, filename? }` | `mobile_sender.send_to_mobile` |
| `answerCall` / `declineCall` | `{}` | `notification_watcher` + `pc_control` |

---

## 3. Real-Time Backend → Frontend Events (`bridge_event`)

- `state`: `"locked" | "standby" | "listening" | "thinking" | "speaking" | "alert"`
- `status`: human-readable live execution message
- `intentDetected`: `{ command, intent, entities }`
- `executionStage`: `{ state, status, phase?, intent?, action?, ok? }`
- `transcript`: `{ id, role, text, timestamp, provider?, detailTitle?, detailContent? }`
- `appsCatalog`: `{ apps: InstalledAppItem[] }`
- `telemetry`: `{ cpuLoad, memoryPercent, volume, muted, brightness, city, micAvailable }`
- `confirmRequest`: `{ pending: { intent, label, entities } | null }`
- `remindersUpdated`, `incomingCall`, `mobileDispatch`, `fullscreen`, `fullscreenClose`, `toast`, `authChanged`, `viewModeChanged`

---

## 4. Running & Testing

- **Full assistant with voice auth gate**: `python friday.pyw`
- **Direct HUD without voice gate (for keyboard/UI testing)**: `python friday.pyw --no-auth` or `python ui/desktop_shell.py`
- **UI-only mock preview**: `python ui/desktop_shell.py --ui-only`
- **Automated backend integration tests**: `python -m pytest -v`
