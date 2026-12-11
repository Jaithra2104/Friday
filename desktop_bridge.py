"""
desktop_bridge.py — Trusted local QWebChannel bridge connecting FRIDAY 2.0 UI to Python backend.

Restricted strictly to the in-process PySide6 QWebEngineView page (no external network socket).
Coordinates:
  - Voice / text command execution -> CommandEngine -> ActionDispatcher
  - Live UI state & intent/execution telemetry streaming
  - Application catalog, window switching, volume/brightness, reminders, file analysis, calls
  - Main-thread QFileDialog marshaling for worker-triggered file analysis
"""

from __future__ import annotations

import datetime
import json
import os
import threading
import time
from pathlib import Path
from typing import Any, Optional

from PySide6.QtCore import QObject, Qt, Signal, Slot
from PySide6.QtWidgets import QFileDialog

import app_launcher
import doc_handler
from email_integration import email_service
import file_analyzer
from fullscreen_ui import FullscreenUI
import mobile_sender
import notification_watcher
import pc_control
import reminder_store
import system_control
from action_dispatcher import ActionDispatcher, DispatchResult, load_preferences
from command_engine import ParsedIntent
from conversation_manager import context as conv_context
from voice_engine import VoiceEngine


def _now_hhmm() -> str:
    return datetime.datetime.now().strftime("%I:%M %p")


class FridayBackendBridge(QObject):
    """
    QWebChannel bridge object (`channel.objects.fridayBridge`).
    Backward-compatible with `ui/desktop_shell.py` and `ui/frontend/src/bridge/QtBridge.ts`.
    """

    bridge_event = Signal(str)
    _file_dialog_request = Signal()
    _exit_request = Signal()
    _view_mode_request = Signal(str)
    _tray_notify_request = Signal(str, str)

    def __init__(self, window: Any, require_voice_auth: bool = False) -> None:
        super().__init__(window)
        self._window = window
        self._require_voice_auth = require_voice_auth
        self._dispatcher = ActionDispatcher(event_callback=self.emit_event)
        self._voice = VoiceEngine(event_callback=self.emit_event)
        self._fullscreen_ui = FullscreenUI()
        self._listening_active = True
        self._stop_event = threading.Event()

        # File picker & GUI thread marshaling
        self._dialog_event = threading.Event()
        self._dialog_result: Optional[str] = None
        self._file_dialog_request.connect(self._open_file_dialog_on_main, Qt.QueuedConnection)
        self._exit_request.connect(self._exit_on_main, Qt.QueuedConnection)
        self._view_mode_request.connect(self._apply_view_mode_on_main, Qt.QueuedConnection)
        self._tray_notify_request.connect(self._show_tray_notification_on_main, Qt.QueuedConnection)

        self._dispatcher.set_hooks(
            file_picker_cb=self._pick_file_from_worker,
            exit_cb=self.shutdown,
            ui_mode_cb=self._handle_ui_mode_hook,
            fullscreen_cb=self._handle_fullscreen_hook,
            voice_enroll_cb=self._voice.enroll_voice_profile,
            voice_recalibrate_cb=self._voice.recalibrate_voice_profile,
        )

        # Wire persistent reminders & Phone Link watcher
        reminder_store.set_callbacks(
            speak_fn=lambda msg: self._on_reminder_fired(msg),
            ui_fn=lambda msg: self.emit_event({"type": "status", "text": msg}),
        )
        notification_watcher.set_call_callback(self._on_incoming_call)
        notification_watcher.set_whatsapp_callback(self._on_whatsapp_message)

    def start_services(self) -> None:
        """Start background watchers, reminder scheduler, telemetry push, email webhook, and voice loop."""
        reminder_store.start()
        notification_watcher.start_watching()
        email_service.set_callbacks(
            notify_cb=self._on_email_alert,
            speak_cb=lambda msg: self._voice.speak(msg, wait=False),
        )
        email_service.start()

        # Emit initial telemetry & reminders once page loads
        def _push_initial():
            time.sleep(1.0)
            prefs = load_preferences()
            telem = system_control.get_system_telemetry()
            telem["city"] = prefs.get("city", "Hyderabad")
            telem["brightness"] = system_control.get_brightness()
            self.emit_event({"type": "telemetry", "patch": telem})
            self.emit_event({"type": "remindersUpdated", "reminders": reminder_store.get_all_reminders()})
            self.emit_event({"type": "appsCatalog", "apps": app_launcher.list_installed_apps()})

        threading.Thread(target=_push_initial, daemon=True).start()

        # Periodic live CPU / memory / volume telemetry
        def _telemetry_loop():
            while not self._stop_event.wait(timeout=3.5):
                try:
                    telem = system_control.get_system_telemetry()
                    self.emit_event({"type": "telemetry", "patch": telem})
                except Exception:
                    pass

        threading.Thread(target=_telemetry_loop, daemon=True).start()

        self._voice.start(
            command_callback=self._on_voice_command,
            require_auth=self._require_voice_auth,
        )
        if not self._require_voice_auth:
            reminder_store.announce_pending(lambda msg: self._voice.speak(msg, wait=False))

    def emit_event(self, event: dict) -> None:
        try:
            self.bridge_event.emit(json.dumps(event))
        except Exception:
            pass

    def _emit_transcript(
        self,
        role: str,
        text: str,
        provider: str = "system",
        detail_title: str = "",
        detail_content: str = "",
    ) -> None:
        self.emit_event(
            {
                "type": "transcript",
                "message": {
                    "id": f"{int(time.time() * 1000)}-{role}",
                    "role": role,
                    "text": text,
                    "timestamp": _now_hhmm(),
                    "provider": provider,
                    "detailTitle": detail_title or None,
                    "detailContent": detail_content or None,
                },
            }
        )

    def _on_voice_command(self, command: str) -> None:
        self._emit_transcript("user", command)
        res = self._dispatcher.dispatch_text(command)
        self._publish_dispatch_result(res, speak_wait=True)

    def _publish_dispatch_result(self, res: DispatchResult, speak_wait: bool = False) -> None:
        self._emit_transcript(
            "friday",
            res.reply,
            provider=res.provider,
            detail_title=res.fullscreen_title,
            detail_content=res.fullscreen_content,
        )
        # Hide fullscreen overlay automatically when opening apps/URLs or minimizing
        if res.intent in (
            "OPEN_APPS",
            "SWITCH_WINDOW",
            "OPEN_FOLDER",
            "OPEN_FILE",
            "WEB_OPEN",
            "WEB_SEARCH",
            "YOUTUBE_PLAY",
            "SYSTEM_SETTINGS",
            "WHATSAPP_CHECK",
            "WHATSAPP_OPEN_MESSAGE",
            "WHATSAPP_READ_MESSAGE",
            "WHATSAPP_REPLY",
            "UI_MINIMIZE",
            "UI_COMPACT",
            "EXIT",
        ):
            self._fullscreen_ui.hide_overlay()
        elif (res.show_fullscreen and (res.fullscreen_content or res.reply)) or (
            res.ok
            and res.reply
            and res.intent
            in (
                "AI_CHAT",
                "WEATHER",
                "NEWS",
                "MATH",
                "TIME",
                "DATE",
                "SAVE_MEMORY",
                "CLARIFICATION_REQUIRED",
                "REMINDER_LIST",
            )
        ):
            content = res.fullscreen_content or res.reply
            title = res.fullscreen_title or f"F.R.I.D.A.Y. — {res.intent.replace('_', ' ')}"
            self._fullscreen_ui.show_response(content, title=title)
        if res.confirmation_required and res.pending_action:
            self.emit_event({"type": "confirmRequest", "pending": res.pending_action})
        self.emit_event(
            {
                "type": "executionStage",
                "state": "speaking" if res.ok else "alert",
                "status": res.reply,
                "intent": res.intent,
                "action": res.action_label,
                "ok": res.ok,
            }
        )
        if res.speak_text:
            self._voice.speak(res.speak_text, wait=speak_wait)

    @Slot(str, str)
    def _show_tray_notification_on_main(self, title: str, message: str) -> None:
        try:
            tray = getattr(self._window, "_tray_icon", None)
            if tray and tray.supportsMessages():
                from PySide6.QtWidgets import QSystemTrayIcon
                tray.showMessage(title, message, QSystemTrayIcon.Information, 4500)
        except Exception:
            pass

    def _on_email_alert(self, event: dict) -> None:
        self.emit_event(event)
        em = event.get("email") or {}
        if em:
            conv_context.set_last_email(em)
            sender = em.get("sender", "Unknown")
            subject = em.get("subject", "No Subject")
            cat = str(em.get("category", "general")).upper()
            prio = str(em.get("priority", "")).lower()
            snippet = em.get("snippet", "")
            notif = str(em.get("notification") or f"Sir, you got a new email from {sender} about {subject}.")
            self._emit_transcript(
                "friday",
                notif,
                provider="system",
            )
            self._tray_notify_request.emit("F.R.I.D.A.Y. — New Email", notif)
            if prio in ("high", "medium") or cat.startswith("LINKEDIN") or snippet:
                self._fullscreen_ui.show_response(
                    f"{notif}\n\nFROM: {sender}\nSUBJECT: {subject}\n\n{snippet}",
                    title=f"F.R.I.D.A.Y. — {cat} EMAIL ALERT",
                )

    def _on_reminder_fired(self, label: str) -> None:
        self.emit_event({"type": "remindersUpdated", "reminders": reminder_store.get_all_reminders()})
        self.emit_event(
            {
                "type": "toast",
                "toast": {"tone": "info", "title": "Reminder Triggered", "detail": label},
            }
        )
        self._emit_transcript("friday", label, provider="system")
        self._voice.speak(label, wait=False)

    def _on_whatsapp_message(self, msg_info: dict) -> None:
        import message_summarizer

        sender = str(msg_info.get("sender", "Someone")).strip()
        preview = str(msg_info.get("message", "")).strip()
        self._dispatcher.set_pending_whatsapp(sender)
        summary = message_summarizer.summarize_content(preview, kind="WhatsApp message", max_chars=120, use_ai=True) if preview else ""
        if summary and summary.lower().startswith(
            ("a youtube", "an instagram", "a facebook", "a tiktok", "a post on x", "a linkedin", "a github", "a spotify", "a reddit", "a link")
        ):
            announcement = f"Sir, {sender} sent {summary} on WhatsApp. Should I open the message?"
        elif summary:
            announcement = f"Sir, {sender} sent a WhatsApp message: {summary} Should I open the message?"
        else:
            announcement = f"Sir, you have received a WhatsApp message from {sender}. Should I open the message?"
        clean_detail = message_summarizer.sanitize_links(preview)[:140] or "New WhatsApp message received."
        self.emit_event(
            {
                "type": "toast",
                "toast": {
                    "tone": "info",
                    "title": f"WhatsApp: {sender}",
                    "detail": clean_detail,
                },
            }
        )
        self._emit_transcript("friday", announcement, provider="system")
        self._tray_notify_request.emit(f"WhatsApp — {sender}", clean_detail)
        self._voice.speak(announcement, wait=False)

    def _on_incoming_call(self, caller_name: str) -> None:
        msg = f"Sir, {caller_name} is calling you. Should I pick up or decline?"
        self.emit_event(
            {
                "type": "incomingCall",
                "call": {
                    "id": str(int(time.time())),
                    "callerName": caller_name,
                    "sourceApp": "Windows Phone Link",
                    "timestamp": _now_hhmm(),
                },
            }
        )
        self.emit_event({"type": "state", "state": "alert"})
        self.emit_event({"type": "status", "text": f"Incoming call: {caller_name}"})
        self._voice.speak(msg, wait=False)

    def _pick_file_from_worker(self) -> Optional[str]:
        self._dialog_event.clear()
        self._dialog_result = None
        self._file_dialog_request.emit()
        self._dialog_event.wait(timeout=120.0)
        return self._dialog_result

    @Slot()
    def _open_file_dialog_on_main(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self._window,
            "Select File for FRIDAY Analysis",
            str(Path.home()),
            "All Supported Files (*.pdf *.docx *.doc *.xlsx *.xls *.csv *.txt *.md *.png *.jpg *.jpeg *.webp);;All Files (*.*)",
        )
        self._dialog_result = path or None
        self._dialog_event.set()

    def _handle_ui_mode_hook(self, mode: str) -> None:
        if mode == "minimize_overlay":
            self._fullscreen_ui.hide_overlay()
            self.emit_event({"type": "fullscreenClose"})
        elif mode in ("compact", "command-deck"):
            self._fullscreen_ui.hide_overlay()
            self._view_mode_request.emit(mode)
            self.emit_event({"type": "viewModeChanged", "mode": mode})

    @Slot(str)
    def _apply_view_mode_on_main(self, mode: str) -> None:
        self._window.apply_view_mode(mode)

    def _handle_fullscreen_hook(self, title: str, content: str) -> None:
        self._fullscreen_ui.show_response(content, title=title)

    # ── QWebChannel Slots ───────────────────────────────────────────────────

    @Slot(str)
    def set_view_mode(self, mode: str) -> None:
        self._window.apply_view_mode(mode)

    @Slot(bool)
    def set_always_on_top(self, enabled: bool) -> None:
        self._window.apply_always_on_top(enabled)

    @Slot()
    def minimize_window(self) -> None:
        self._window.showMinimized()

    @Slot()
    def close_window(self) -> None:
        self._window.close()

    @Slot()
    def start_drag(self) -> None:
        handle = self._window.windowHandle()
        if handle is not None:
            handle.startSystemMove()

    @Slot(str, result=str)
    def dispatch_command(self, payload_json: str) -> str:
        """
        Handle allowlisted frontend bridge requests synchronously or asynchronously.
        Only exposes named allowlisted actions — never arbitrary command execution.
        """
        try:
            req = json.loads(payload_json)
            action = str(req.get("action", ""))
            payload = req.get("payload") or {}
        except Exception as e:
            return json.dumps({"handled": True, "result": {"ok": False, "message": f"Invalid bridge payload: {e}"}})

        # Long-running actions run in worker threads so the Qt UI stays at 60 FPS
        if action == "sendTextCommand":
            cmd = str(payload.get("command", "")).strip()
            if cmd:
                self._emit_transcript("user", cmd)

                def _run():
                    res = self._dispatcher.dispatch_text(cmd)
                    self._publish_dispatch_result(res, speak_wait=False)

                threading.Thread(target=_run, daemon=True).start()
            return json.dumps({"handled": True, "result": {"ok": True}})

        if action == "triggerVoiceAuth":
            threading.Thread(target=lambda: self._voice.run_voice_auth(max_cycles=1), daemon=True).start()
            return json.dumps({"handled": True, "result": {"ok": True}})

        if action == "verifyPassphrase":
            phrase = str(payload.get("phrase", ""))
            ok = self._voice.unlock_by_text(phrase)
            return json.dumps(
                {
                    "handled": True,
                    "result": {
                        "ok": ok,
                        "message": "Passphrase verified." if ok else 'Invalid passphrase. Say or enter "hello friday".',
                    },
                }
            )

        if action == "lockAssistant":
            self._voice.lock()
            return json.dumps({"handled": True, "result": {"ok": True}})

        if action == "toggleListening":
            self._listening_active = not self._listening_active
            self._voice.set_listening_enabled(self._listening_active)
            return json.dumps({"handled": True, "result": {"ok": True, "listening": self._listening_active}})

        if action == "listApps":
            return json.dumps({"handled": True, "result": app_launcher.list_installed_apps()})

        if action == "refreshApps":
            count = app_launcher.refresh_catalog()
            apps = app_launcher.list_installed_apps()
            self.emit_event({"type": "appsCatalog", "apps": apps})
            return json.dumps({"handled": True, "result": {"ok": True, "count": count, "apps": apps}})

        if action == "launchApp":
            app_name = str(payload.get("appName", ""))
            self.emit_event({"type": "status", "text": f"Launching {app_name}..."})
            res = app_launcher.launch_app(app_name)
            self.emit_event(
                {
                    "type": "toast",
                    "toast": {
                        "tone": "success" if res.ok else "error",
                        "title": res.app_name or app_name,
                        "detail": res.message,
                    },
                }
            )
            self.emit_event({"type": "status", "text": res.message})
            if res.ok:
                self._voice.speak(f"{res.app_name} is ready, sir.", wait=False)
            return json.dumps({"handled": True, "result": res.to_dict()})

        if action == "focusApp":
            target = str(payload.get("appName", ""))
            res = app_launcher.focus_app(target)
            self.emit_event({"type": "status", "text": res.message})
            return json.dumps({"handled": True, "result": res.to_dict()})

        if action == "setVolume":
            level = int(payload.get("level", 50))
            res = system_control.set_volume(level=level)
            self.emit_event({"type": "telemetry", "patch": {"volume": res["volume"], "muted": res["muted"]}})
            return json.dumps({"handled": True, "result": res})

        if action == "toggleMute":
            cur = system_control.get_volume_state()
            res = system_control.set_volume(action="unmute" if cur["muted"] else "mute")
            self.emit_event({"type": "telemetry", "patch": {"volume": res["volume"], "muted": res["muted"]}})
            return json.dumps({"handled": True, "result": res})

        if action == "setBrightness":
            level = int(payload.get("level", 70))
            res = system_control.set_brightness(level=level)
            if res.get("brightness") is not None:
                self.emit_event({"type": "telemetry", "patch": {"brightness": res["brightness"]}})
            return json.dumps({"handled": True, "result": res})

        if action == "openSettings":
            section = str(payload.get("section", "settings"))
            res = system_control.open_settings(section)
            return json.dumps({"handled": True, "result": res})

        if action == "openFolder":
            folder = str(payload.get("folder", "downloads"))
            res = file_manager.open_folder(folder)
            self.emit_event({"type": "toast", "toast": {"tone": "success" if res["ok"] else "error", "title": folder.title(), "detail": res["message"]}})
            return json.dumps({"handled": True, "result": res})

        if action == "openRecentDocs":
            msg = pc_control.open_recent_docs()
            self.emit_event({"type": "toast", "toast": {"tone": "info", "title": "Recent Document", "detail": msg}})
            return json.dumps({"handled": True, "result": {"ok": True, "message": msg}})

        if action == "takeScreenshot":
            res = system_control.take_screenshot()
            self.emit_event({"type": "toast", "toast": {"tone": "success" if res["ok"] else "error", "title": "Screenshot", "detail": res["message"]}})
            return json.dumps({"handled": True, "result": res})

        if action == "executePowerAction":
            act = str(payload.get("action", ""))
            # UI modal already asks user for confirmation on restart/shutdown
            res = system_control.execute_power_action(act, confirmed=True)
            return json.dumps({"handled": True, "result": res})

        if action == "confirmPending":
            accept = bool(payload.get("accept", False))
            res = self._dispatcher.dispatch_intent(
                ParsedIntent(intent="CONFIRM_YES" if accept else "CONFIRM_NO")
            )
            self._publish_dispatch_result(res, speak_wait=False)
            return json.dumps({"handled": True, "result": res.to_dict()})

        if action == "listReminders":
            items = reminder_store.get_all_reminders()
            return json.dumps({"handled": True, "result": items})

        if action == "addReminder":
            text = str(payload.get("text", "")).strip()
            target_or_min = payload.get("targetOrMinutes", 15)
            if isinstance(target_or_min, (int, float)):
                dt = datetime.datetime.now() + datetime.timedelta(minutes=int(target_or_min))
            else:
                dt = datetime.datetime.strptime(str(target_or_min), "%Y-%m-%d %H:%M")
            item = reminder_store.add_reminder(text, dt)
            self.emit_event({"type": "remindersUpdated", "reminders": reminder_store.get_all_reminders()})
            self.emit_event({"type": "toast", "toast": {"tone": "success", "title": "Reminder Saved", "detail": f"{text} ({item['target']})"}})
            return json.dumps({"handled": True, "result": item})

        if action == "deleteReminder":
            rid = str(payload.get("id", ""))
            reminder_store.delete_reminder(rid)
            self.emit_event({"type": "remindersUpdated", "reminders": reminder_store.get_all_reminders()})
            return json.dumps({"handled": True, "result": {"ok": True}})

        if action == "analyzeLocalFile":
            # Supports native file dialog if no content provided, or payload text/image
            name = str(payload.get("name", "document.txt"))
            text_content = payload.get("textContent") or ""
            b64 = payload.get("base64Data") or ""
            mime = str(payload.get("mimeType", "text/plain"))
            size = int(payload.get("size", len(text_content)))

            if mime.startswith("image/") and b64:
                prefs = load_preferences()
                key = prefs.get("gemini_api_key", "")
                if key and not key.startswith("YOUR_"):
                    report = file_analyzer.analyze_with_gemini_vision(b64, mime, key)
                    provider = "gemini-2.0-flash"
                else:
                    report = "1. SUMMARY\nImage staged for Gemini Vision. Configure gemini_api_key in chira_preferences.json for live vision analysis."
                    provider = "system"
                timings = []
            else:
                raw_timings = file_analyzer.find_timings(text_content) if text_content else []
                timings = [
                    {
                        "id": f"tm-{idx}",
                        "line": t["line"],
                        "suggestedText": t["line"][:68],
                        "suggestedTarget": (datetime.datetime.now() + datetime.timedelta(hours=idx + 1)).strftime("%Y-%m-%d %H:%M"),
                        "priority": t["priority"],
                    }
                    for idx, t in enumerate(raw_timings)
                ]
                if text_content:
                    report, provider = self._dispatcher.ask_ai(
                        f"Analyze this file ({name}):\n\n{text_content[:6000]}",
                        system_prompt=file_analyzer.ANALYSIS_SYSTEM_PROMPT,
                    )
                else:
                    report = f"1. SUMMARY\nUploaded binary file {name} ({size} bytes). Use voice 'analyze this file' to extract local PDF/DOCX/XLSX via Python."
                    provider = "system"

            short = file_analyzer.get_short_summary(report)
            res_obj = {
                "id": str(int(time.time() * 1000)),
                "fileName": name,
                "fileType": "image" if mime.startswith("image/") else "text",
                "sizeLabel": f"{max(1, size // 1024)} KB" if size >= 1024 else f"{size} B",
                "previewImageUrl": payload.get("dataUrl"),
                "summary": short or report[:240],
                "keyPoints": [f"Provider: {provider}"],
                "timings": timings,
                "actionItems": ["Schedule any detected deadlines below." if timings else "Review full report."],
                "fullReport": report,
            }
            self._emit_transcript("friday", res_obj["summary"], provider=provider, detail_title=f"FILE ANALYSIS — {name}", detail_content=report)
            return json.dumps({"handled": True, "result": res_obj})

        if action == "generateDocument":
            topic = str(payload.get("topic", "Report")).strip() or "Report"
            content, provider = self._dispatcher.ask_ai(
                f"Write a comprehensive, well-structured document about: {topic}. Include introduction, ## headers, bullet points, and conclusion.",
                for_doc=True,
            )
            path = doc_handler.create_doc_from_content(topic.title(), content, open_after=True)
            doc_obj = {
                "id": str(int(time.time() * 1000)),
                "title": topic.title(),
                "filename": os.path.basename(path),
                "markdown": content,
                "createdAt": _now_hhmm(),
            }
            self.emit_event({"type": "toast", "toast": {"tone": "success", "title": "Word Document Created", "detail": doc_obj["filename"]}})
            return json.dumps({"handled": True, "result": doc_obj})

        if action == "sendToMobile":
            text = payload.get("text")
            filename = payload.get("filename")
            if text:
                status = mobile_sender.send_to_mobile(text=str(text))
            elif filename:
                candidate = os.path.join(doc_handler.get_docs_folder(), str(filename))
                status = mobile_sender.send_to_mobile(filepath=candidate)
            else:
                status = "Nothing to send."
            entry = {
                "id": str(int(time.time() * 1000)),
                "kind": "file" if filename else "text",
                "targetLabel": filename or (str(text)[:40] if text else "Dispatch"),
                "telegramOk": "Telegram succeeded" in status,
                "emailOk": "email succeeded" in status,
                "message": status,
                "timestamp": _now_hhmm(),
            }
            self.emit_event({"type": "mobileDispatch", "entry": entry})
            self.emit_event({"type": "toast", "toast": {"tone": "info", "title": "Mobile Dispatch", "detail": status}})
            return json.dumps({"handled": True, "result": entry})

        if action == "answerCall":
            res = self._dispatcher.dispatch_intent(ParsedIntent(intent="CALL_ANSWER"))
            return json.dumps({"handled": True, "result": res.to_dict()})

        if action == "declineCall":
            res = self._dispatcher.dispatch_intent(ParsedIntent(intent="CALL_DECLINE"))
            return json.dumps({"handled": True, "result": res.to_dict()})

        if action == "enrollVoice":
            threading.Thread(target=self._voice.enroll_voice_profile, daemon=True).start()
            return json.dumps({"handled": True, "result": "Voice enrollment initiated"})

        if action == "recalibrateVoice":
            threading.Thread(target=self._voice.recalibrate_voice_profile, daemon=True).start()
            return json.dumps({"handled": True, "result": "Voice recalibration initiated"})

        if action == "openFullscreen":
            title = str(payload.get("title", "F.R.I.D.A.Y. — EXPANDED DISPLAY"))
            content = str(payload.get("content", "")).strip() or self._dispatcher.get_last_reply()
            self._fullscreen_ui.show_response(content, title=title)
            return json.dumps({"handled": True, "result": {"ok": True}})

        return json.dumps({"handled": False})

    def shutdown(self) -> None:
        if self._stop_event.is_set():
            return
        self._stop_event.set()
        try:
            self._fullscreen_ui.shutdown()
        except Exception:
            pass
        try:
            email_service.stop()
        except Exception:
            pass
        try:
            reminder_store.stop()
        except Exception:
            pass
        try:
            notification_watcher.stop_watching()
        except Exception:
            pass
        try:
            self._voice.stop()
        except Exception:
            pass
        self._exit_request.emit()

    @Slot()
    def _exit_on_main(self) -> None:
        try:
            if hasattr(self._window, "force_exit_friday"):
                self._window.force_exit_friday()
            else:
                self._window.close()
        except Exception:
            pass
