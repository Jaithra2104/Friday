"""
tests/test_friday_v3_intelligence.py — Comprehensive test suite for FRIDAY 3.0.

Tests:
1. MemoryManager (Supabase dual-strategy, 72h TTL, filters, preferences)
2. ConversationManager (multi-turn context, pronoun resolution, clarification)
3. GeminiBrain (intent parsing, speech error handling, fast exits, fallback)
4. EmailService (placement classification, webhook processing, voice announcements)
5. ActionDispatcher integration (end-to-end command flow, audit logging)
"""

import datetime
import json
import os
import sys
import time
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import action_dispatcher
import conversation_manager
import email_integration
import gemini_brain
import memory_manager
from command_engine import ParsedIntent


# ── 1. MemoryManager Tests ──────────────────────────────────────────────────

def test_memory_manager_save_and_retrieve():
    mgr = memory_manager.MemoryManager.get_instance()

    # Save a valid project fact
    ok = mgr.save_memory("The user is currently building project Apollo using React and Python.", category="project", importance=4)
    assert ok is True

    # Retrieve relevant memories
    results = mgr.retrieve_relevant_memories("Tell me about Apollo")
    assert len(results) >= 1
    assert any("Apollo" in r.get("content", "") for r in results)


def test_memory_manager_rejects_sensitive_data():
    mgr = memory_manager.MemoryManager.get_instance()

    # Attempt to store an API key
    ok1 = mgr.save_memory("My secret token is sk-1234567890abcdef1234567890", category="security")
    assert ok1 is False

    # Attempt to store password
    ok2 = mgr.save_memory("password: mySuperSecretPassword123", category="security")
    assert ok2 is False


def test_memory_manager_rejects_greetings_and_filler():
    mgr = memory_manager.MemoryManager.get_instance()

    assert mgr.save_memory("hello") is False
    assert mgr.save_memory("good morning friday!") is False
    assert mgr.save_memory("ok") is False
    assert mgr.save_memory("thanks") is False


def test_memory_manager_preferences():
    mgr = memory_manager.MemoryManager.get_instance()

    mgr.save_preference("theme", "tactical_cyan", category="ui")
    val = mgr.get_preference("theme")
    assert val == "tactical_cyan"

    all_prefs = mgr.get_all_preferences()
    assert "theme" in all_prefs


def test_memory_manager_cleanup_expired():
    mgr = memory_manager.MemoryManager.get_instance()

    # Artificially insert expired record
    expired_time = (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(hours=75)).isoformat()
    with mgr._cache_lock:
        mgr._local_memories.append({
            "content": "Expired test memory",
            "category": "test",
            "importance": 1,
            "created_at": expired_time,
            "expires_at": expired_time,
        })

    # Cleanup
    count = mgr.cleanup_expired_records()
    assert count >= 1

    # Ensure it is gone
    with mgr._cache_lock:
        assert not any(m.get("content") == "Expired test memory" for m in mgr._local_memories)


# ── 2. ConversationManager Tests ────────────────────────────────────────────

def test_conversation_manager_pronoun_resolution():
    ctx = conversation_manager.ConversationManager.get_instance()
    ctx.reset_session()

    # Turn 1: Open Chrome
    ctx.record_turn(
        user_text="Open Google Chrome",
        assistant_reply="Opening Google Chrome, sir.",
        intent="OPEN_APPS",
        entities={"apps": ["Google Chrome"]},
    )

    # Check that last_app_opened is Google Chrome
    assert ctx.last_app_opened == "Google Chrome"

    # User says "close it"
    resolved = ctx.resolve_references("close it")
    assert resolved.get("target_app") == "Google Chrome"

    # Turn 2: Close Chrome
    ctx.record_turn(
        user_text="close it",
        assistant_reply="Closing Google Chrome, sir.",
        intent="CLOSE_APP",
        entities={"target": "Google Chrome"},
    )

    # Now target should be cleared from active opened apps
    assert ctx.last_app_opened is None


def test_conversation_manager_clarification_cycle():
    ctx = conversation_manager.ConversationManager.get_instance()
    ctx.reset_session()

    ctx.set_pending_clarification("Did you mean WhatsApp Desktop or Web?", "app_choice")
    clarification = ctx.get_pending_clarification()
    assert clarification is not None
    assert "WhatsApp" in clarification["question"]

    ctx.clear_pending_clarification()
    assert ctx.get_pending_clarification() is None


# ── 3. GeminiBrain Tests ────────────────────────────────────────────────────

def test_gemini_brain_fast_exit():
    gb = gemini_brain.GeminiBrain()

    for phrase in ("close Friday", "exit Friday", "shut down Friday", "quit Friday"):
        parsed = gb.understand_command(phrase)
        assert parsed.intent == "EXIT", f"Failed for phrase: {phrase}"
        assert parsed.requires_confirmation is False, f"Exit must not require confirmation: {phrase}"


def test_gemini_brain_fast_confirmations():
    gb = gemini_brain.GeminiBrain()

    assert gb.understand_command("yes").intent == "CONFIRM_YES"
    assert gb.understand_command("confirm").intent == "CONFIRM_YES"
    assert gb.understand_command("no").intent == "CONFIRM_NO"
    assert gb.understand_command("cancel").intent == "CONFIRM_NO"


def test_gemini_brain_offline_fallback():
    # If client is None, it seamlessly falls back to command_engine
    gb = gemini_brain.GeminiBrain()
    with patch.object(gb, "is_available", return_value=False):
        parsed = gb.understand_command("Open WhatsApp")
        assert parsed.intent == "OPEN_APPS"
        assert parsed.entities.get("apps") == ["whatsapp"]


# ── 4. EmailService Tests ───────────────────────────────────────────────────

def test_email_service_classification():
    svc = email_integration.EmailService.get_instance()

    # Placement email
    c1 = svc.classify_email("campus@google.com", "Interview Shortlist for Summer Internship", "Dear candidate, you have been shortlisted...")
    assert c1["category"] == "placement"
    assert c1["priority"] == "high"

    # Urgent security alert
    c2 = svc.classify_email("security@bank.com", "Immediate Attention Required: Account Verification", "Please verify...")
    assert c2["category"] == "alert"
    assert c2["priority"] == "high"

    # General newsletter
    c3 = svc.classify_email("news@tech.com", "Weekly Newsletter", "Here are the top articles...")
    assert c3["category"] == "general"
    assert c3["priority"] == "normal"


def test_email_service_webhook_processing():
    svc = email_integration.EmailService.get_instance()
    received_ui = []
    received_speech = []

    svc.set_callbacks(
        notify_cb=received_ui.append,
        speak_cb=received_speech.append,
    )

    payload = {
        "sender": "Microsoft Campus Recruiting",
        "subject": "Congratulations: Job Offer Received",
        "body": "We are thrilled to offer you the role of Software Engineer.",
        "category": "placement",
        "priority": "high",
    }

    svc.process_email_payload(payload)

    assert len(received_ui) == 1
    assert received_ui[0]["type"] == "emailAlert"
    assert received_ui[0]["email"]["sender"] == "Microsoft Campus Recruiting"

    assert len(received_speech) == 1
    assert "Microsoft Campus Recruiting" in received_speech[0]
    assert "Job Offer Received" in received_speech[0]


# ── 5. ActionDispatcher End-to-End Integration Tests ───────────────────────

def test_dispatcher_save_memory_intent():
    dispatcher = action_dispatcher.ActionDispatcher()

    # Simulate dispatching a SAVE_MEMORY intent
    intent = ParsedIntent(
        intent="SAVE_MEMORY",
        entities={"fact": "User is allergic to peanuts", "category": "personal", "ai_response": "I have remembered that you are allergic to peanuts, sir."},
        raw_text="Remember that I am allergic to peanuts",
    )
    result = dispatcher.dispatch_intent(intent)
    assert result.ok is True
    assert "remembered" in result.reply.lower() or "committed" in result.reply.lower()

    # Verify retrieval
    mgr = memory_manager.MemoryManager.get_instance()
    mems = mgr.retrieve_relevant_memories("peanuts")
    assert any("peanuts" in m.get("content", "") for m in mems)


def test_dispatcher_exit_no_confirmation():
    dispatcher = action_dispatcher.ActionDispatcher()

    # "close friday" must execute immediately without confirmation
    result = dispatcher.dispatch_text("close friday")
    assert result.ok is True
    assert result.intent == "EXIT"
    assert result.confirmation_required is False
    assert "closing friday" in result.reply.lower()


def test_dispatcher_destructive_requires_confirmation():
    dispatcher = action_dispatcher.ActionDispatcher()

    # "shutdown pc" must require confirmation
    result = dispatcher.dispatch_text("Shutdown PC")
    assert result.ok is False
    assert result.confirmation_required is True
    assert "confirm" in result.reply.lower()


def test_ai_chat_sets_fullscreen_and_updates_last_reply():
    dispatcher = action_dispatcher.ActionDispatcher()
    intent = ParsedIntent(
        intent="AI_CHAT",
        entities={"ai_response": "Tokyo is the capital of Japan, sir."},
        raw_text="What is the capital of Japan?",
    )
    res = dispatcher.dispatch_intent(intent)
    assert res.ok is True
    assert res.show_fullscreen is True
    assert "Tokyo" in res.fullscreen_content
    assert "Tokyo" in dispatcher.get_last_reply()


def test_fullscreen_ui_lifecycle():
    from PySide6.QtWidgets import QApplication
    import fullscreen_ui

    app = QApplication.instance() or QApplication([])
    overlay = fullscreen_ui.FullscreenUI()
    overlay.show_response("Systems online, sir.", title="F.R.I.D.A.Y. — TEST")
    app.processEvents()
    assert overlay._visible is True
    assert overlay._title == "F.R.I.D.A.Y. — TEST"
    assert overlay._text == "Systems online, sir."
    overlay.hide_overlay()
    app.processEvents()
    assert overlay._visible is False
    overlay.shutdown()


def test_command_engine_email_intents():
    import command_engine

    chk = command_engine.parse_command("Friday, check my emails")
    assert chk.intent == "EMAIL_CHECK"
    assert chk.entities["category"] == "all"

    plc = command_engine.parse_command("Any placement emails?")
    assert plc.intent == "EMAIL_CHECK"
    assert plc.entities["category"] == "placement"

    rd = command_engine.parse_command("Read my latest email")
    assert rd.intent == "EMAIL_READ"


def test_email_check_and_read_dispatcher_flow():
    svc = email_integration.EmailService.get_instance()
    svc.process_email_payload(
        {
            "from": "Placement Cell <placements@college.edu>",
            "subject": "Shortlisted for NVIDIA Technical Interview",
            "text": "Congratulations! Your technical interview is scheduled for tomorrow at 10 AM.",
            "message_id": "msg-nvidia-001",
        }
    )

    dispatcher = action_dispatcher.ActionDispatcher()
    with patch.object(svc, "fetch_inbox_emails", return_value={"ok": False, "imap_configured": False, "emails": []}):
        chk_res = dispatcher.dispatch_intent(
            ParsedIntent(intent="EMAIL_CHECK", entities={"category": "placement", "limit": 5}, raw_text="Check placement emails")
        )
        assert chk_res.ok is True
        assert chk_res.show_fullscreen is True
        assert "NVIDIA" in chk_res.reply or "placements@college.edu" in chk_res.reply

        rd_res = dispatcher.dispatch_intent(
            ParsedIntent(intent="EMAIL_READ", entities={"query": "NVIDIA"}, raw_text="Read the NVIDIA email")
        )
        assert rd_res.ok is True
        assert rd_res.show_fullscreen is True
        assert "technical interview" in rd_res.reply.lower() or "10 am" in rd_res.reply.lower()


def test_email_webhook_http_post_and_get():
    import urllib.request

    svc = email_integration.EmailService(port=0)
    from http.server import HTTPServer

    email_integration.EmailWebhookHandler.server_instance = svc
    httpd = HTTPServer(("127.0.0.1", 0), email_integration.EmailWebhookHandler)
    port = httpd.server_address[1]
    import threading

    t = threading.Thread(target=httpd.serve_forever, daemon=True)
    t.start()
    try:
        req = urllib.request.Request(
            f"http://127.0.0.1:{port}/webhook/email",
            data=json.dumps({"sender": "n8n@local", "subject": "Internship Assessment", "body": "Link expires tonight."}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=5) as resp:
            assert resp.status == 200
            body = json.loads(resp.read().decode("utf-8"))
            assert body["status"] == "received"
            assert body["processed"] == 1

        with urllib.request.urlopen(f"http://127.0.0.1:{port}/emails", timeout=5) as resp:
            assert resp.status == 200
            emails_data = json.loads(resp.read().decode("utf-8"))
            assert any(e.get("subject") == "Internship Assessment" for e in emails_data["emails"])
    finally:
        httpd.shutdown()
        httpd.server_close()


def test_linkedin_connection_acceptance_speaks_via_webhook():
    import threading
    import urllib.request
    from http.server import HTTPServer

    svc = email_integration.EmailService(port=0)
    spoken = []
    alerts = []
    svc.set_callbacks(notify_cb=alerts.append, speak_cb=spoken.append)

    email_integration.EmailWebhookHandler.server_instance = svc
    httpd = HTTPServer(("127.0.0.1", 0), email_integration.EmailWebhookHandler)
    port = httpd.server_address[1]
    t = threading.Thread(target=httpd.serve_forever, daemon=True)
    t.start()
    try:
        req = urllib.request.Request(
            f"http://127.0.0.1:{port}/webhook/email",
            data=json.dumps({
                "from": {"text": "LinkedIn <invitations@linkedin.com>"},
                "subject": "Rahul Sharma accepted your invitation",
                "snippet": "Rahul Sharma is now a connection on LinkedIn.",
            }).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=5) as resp:
            assert resp.status == 200
            body = json.loads(resp.read().decode("utf-8"))
            assert body["processed"] == 1

        assert len(alerts) == 1
        assert alerts[0]["email"]["category"] == "linkedin_connection_accepted"
        assert len(spoken) == 1
        assert "you got a new email" in spoken[0].lower()
        assert "Rahul Sharma" in spoken[0]
        assert "accepted your LinkedIn connection request" in spoken[0]
        assert "now a connection" in spoken[0].lower()
    finally:
        httpd.shutdown()
        httpd.server_close()


def test_general_email_webhook_announces_short_description():
    import threading
    import urllib.request
    from http.server import HTTPServer

    svc = email_integration.EmailService(port=0)
    spoken = []
    alerts = []
    svc.set_callbacks(notify_cb=alerts.append, speak_cb=spoken.append)

    email_integration.EmailWebhookHandler.server_instance = svc
    httpd = HTTPServer(("127.0.0.1", 0), email_integration.EmailWebhookHandler)
    port = httpd.server_address[1]
    t = threading.Thread(target=httpd.serve_forever, daemon=True)
    t.start()
    try:
        req = urllib.request.Request(
            f"http://127.0.0.1:{port}/webhook/email",
            data=json.dumps({
                "sender": "GitHub <noreply@github.com>",
                "subject": "Pull Request Merged",
                "body": "Your pull request #42 on friday-assistant has been merged into main.",
            }).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=5) as resp:
            assert resp.status == 200

        assert len(spoken) == 1
        msg = spoken[0].lower()
        assert "you got a new email" in msg
        assert "github" in msg
        assert "pull request #42" in msg
    finally:
        httpd.shutdown()
        httpd.server_close()


def test_whatsapp_notification_parser_and_check_open_flow():
    import command_engine
    import notification_watcher
    import app_launcher

    # 1. XML parsing for Phone Link & WhatsApp Desktop payloads
    xml_phone = b'<toast><visual><binding><text>WhatsApp</text><text>Aarav Patel</text><text>Hey, are we meeting at 5?</text></binding></visual></toast>'
    p1 = notification_watcher._parse_whatsapp_payload(xml_phone, "Microsoft.YourPhone_8wekyb3d8bbwe!YourPhoneNotifications_com.whatsapp")
    assert p1 is not None
    assert p1["sender"] == "Aarav Patel"
    assert "meeting at 5" in p1["message"]

    xml_desk = b'<toast><visual><binding><text>Priya Nair</text><text>Sent the assignment PDF</text></binding></visual></toast>'
    p2 = notification_watcher._parse_whatsapp_payload(xml_desk, "5319275A.WhatsAppDesktop_cv1g1gvanyjgm!App")
    assert p2 is not None
    assert p2["sender"] == "Priya Nair"
    assert "assignment" in p2["message"]

    # 2. CommandEngine rule-based classification
    chk_intent = command_engine.parse_command("Friday, check any messages from whatsapp")
    assert chk_intent.intent == "WHATSAPP_CHECK"

    open_intent = command_engine.parse_command("open the message from Priya")
    assert open_intent.intent == "WHATSAPP_OPEN_MESSAGE"
    assert open_intent.entities["sender"] == "priya"

    # 3. End-to-end check -> prompt -> "open" follow-up via ActionDispatcher (notification fallback)
    dispatcher = action_dispatcher.ActionDispatcher()
    fake_launch = app_launcher.LaunchResult(ok=True, app_name="WhatsApp", query="whatsapp", verified=True, message="WhatsApp launched successfully.")
    fake_open_chat = app_launcher.LaunchResult(ok=True, app_name="WhatsApp", query="Aarav Patel", verified=True, message="Opening WhatsApp message from Aarav Patel, sir.")

    with patch("whatsapp_automation._find_whatsapp_hwnd", return_value=None), \
         patch("app_launcher.launch_app", return_value=fake_launch) as mock_launch, \
         patch("notification_watcher.get_recent_whatsapp_messages", return_value=[p1, p2]), \
         patch("app_launcher.open_whatsapp_chat", return_value=fake_open_chat) as mock_open_chat:

        res_check = dispatcher.dispatch_text("check any messages from whatsapp")
        assert res_check.ok is True
        assert res_check.intent == "WHATSAPP_CHECK"
        mock_launch.assert_called_once_with("whatsapp")
        assert "Aarav Patel" in res_check.reply
        assert "Priya Nair" in res_check.reply
        assert "open" in res_check.reply.lower()

        res_open = dispatcher.dispatch_text("open")
        assert res_open.ok is True
        assert res_open.intent == "WHATSAPP_OPEN_MESSAGE"
        mock_open_chat.assert_called_once_with("Aarav Patel")
        assert "Aarav Patel" in res_open.reply


def test_whatsapp_uia_row_parser_unread_queue_and_reply_flow():
    import app_launcher
    import command_engine
    import whatsapp_automation

    # 1. Chat row parser handles unread counts, numeric badges, groups, and system placeholders
    r1 = whatsapp_automation.parse_chat_row_texts(
        ["Rahul Sharma", "1:42 PM", "Are you free?", "2 unread messages"],
        unread_filter_active=False,
    )
    assert r1 is not None
    assert r1["sender"] == "Rahul Sharma"
    assert r1["unread_count"] == 2
    assert r1["is_unread"] is True
    assert r1["preview"] == "Are you free?"

    r2 = whatsapp_automation.parse_chat_row_texts(
        ["Mom", "Yesterday", "Call me", "3"],
        unread_filter_active=False,
    )
    assert r2 is not None
    assert r2["sender"] == "Mom"
    assert r2["unread_count"] == 3
    assert r2["is_unread"] is True

    r_empty = whatsapp_automation.parse_chat_row_texts(["No unread chats"], unread_filter_active=True)
    assert r_empty is None

    # 2. Reply command parsing preserves message content and handles variants
    rep1 = command_engine.parse_command("Friday, reply like I am on my way")
    assert rep1.intent == "WHATSAPP_REPLY"
    assert rep1.entities["sender"] == ""
    assert rep1.entities["message"] == "I am on my way"

    rep2 = command_engine.parse_command("reply to Rahul saying I'll call you at 6")
    assert rep2.intent == "WHATSAPP_REPLY"
    assert rep2.entities["sender"] == "Rahul"
    assert rep2.entities["message"] == "I'll call you at 6"

    rep_only = command_engine.parse_command("reply to Priya")
    assert rep_only.intent == "WHATSAPP_REPLY"
    assert rep_only.entities["sender"] == "Priya"
    assert rep_only.entities["message"] == ""

    # 3. Live UIA unread check -> open -> next unread -> reply in active chat -> 2-step reply
    dispatcher = action_dispatcher.ActionDispatcher()
    fake_uia_scan = {
        "ok": True,
        "uia_available": True,
        "unread_filter_used": True,
        "source": "uia",
        "launched": {"ok": True, "app_name": "WhatsApp"},
        "chats": [
            {"sender": "Rahul Sharma", "unread_count": 2, "preview": "Are you free?", "time": "1:42 PM", "is_unread": True},
            {"sender": "Mom", "unread_count": 1, "preview": "Dinner?", "time": "1:15 PM", "is_unread": True},
        ],
    }

    with patch("whatsapp_automation.get_unread_chats", return_value=fake_uia_scan), \
         patch(
             "app_launcher.open_whatsapp_chat",
             side_effect=[
                 app_launcher.LaunchResult(ok=True, app_name="WhatsApp", query="Rahul Sharma", verified=True, message="Opening WhatsApp chat with Rahul Sharma, sir."),
                 app_launcher.LaunchResult(ok=True, app_name="WhatsApp", query="Mom", verified=True, message="Opening WhatsApp chat with Mom, sir."),
             ],
         ) as mock_open, \
         patch("whatsapp_automation.get_active_chat_name", return_value="Mom"), \
         patch(
             "whatsapp_automation.reply_to_chat",
             side_effect=[
                 app_launcher.LaunchResult(ok=True, app_name="WhatsApp", query="Mom", verified=True, message="Replied to Mom, sir."),
                 app_launcher.LaunchResult(ok=True, app_name="WhatsApp", query="Priya", verified=True, message="Replied to Priya, sir."),
             ],
         ) as mock_reply:

        res_chk = dispatcher.dispatch_text("check my whatsapp messages")
        assert res_chk.ok is True
        assert "Rahul Sharma (2)" in res_chk.reply
        assert "Mom" in res_chk.reply

        # Open first unread chat
        res_open1 = dispatcher.dispatch_text("open")
        assert res_open1.ok is True
        assert mock_open.call_args_list[0][0][0] == "Rahul Sharma"

        # Cycle to next unread chat
        res_open2 = dispatcher.dispatch_text("open next unread")
        assert res_open2.ok is True
        assert mock_open.call_args_list[1][0][0] == "Mom"

        # Reply directly inside currently active chat ("reply like ...")
        res_rep = dispatcher.dispatch_text("reply like I'll reach home in 20 minutes")
        assert res_rep.ok is True
        assert res_rep.intent == "WHATSAPP_REPLY"
        assert mock_reply.call_args_list[0][0][0] == "I'll reach home in 20 minutes"
        assert mock_reply.call_args_list[0][1]["sender"] is None

        # Two-step reply: missing message body prompts user, next utterance sends reply
        res_ask = dispatcher.dispatch_text("reply to Priya")
        assert res_ask.intent == "WHATSAPP_REPLY"
        assert "Priya" in res_ask.reply
        res_send = dispatcher.dispatch_text("Sending the notes now")
        assert res_send.ok is True
        assert res_send.intent == "WHATSAPP_REPLY"
        assert mock_reply.call_args_list[1][0][0] == "Sending the notes now"
        assert mock_reply.call_args_list[1][1]["sender"] == "Priya"


def test_message_summarizer_links_and_long_messages():
    import command_engine
    import message_summarizer
    import voice_engine
    import whatsapp_automation

    # 1. URL descriptions for YouTube Shorts & Instagram Reels (never spell raw URL)
    yt_short = message_summarizer.format_sender_summary(
        "Rahul", "https://youtube.com/shorts/dQw4w9WgXcQ?si=12345", use_ai=False
    )
    assert "http" not in yt_short.lower()
    assert "youtube shorts" in yt_short.lower()

    ig_reel = message_summarizer.format_sender_summary(
        "Priya", "Check this out https://www.instagram.com/reel/C8xyz123/?igsh=abc", use_ai=False
    )
    assert "http" not in ig_reel.lower()
    assert "instagram reel" in ig_reel.lower()

    # 2. Long message summarization skips filler and extracts important message
    long_msg = (
        "Hey bro, hope you are doing great today and enjoying the weekend. "
        "I just wanted to give you a very long update about lots of random background things happening in the hostel. "
        "Important: please submit your internship report before 5 PM tomorrow or the portal will lock."
    )
    summarized = message_summarizer.summarize_content(long_msg, kind="WhatsApp message", max_chars=150, use_ai=False)
    assert len(summarized) <= 155
    assert "5 PM tomorrow" in summarized or "submit" in summarized.lower()

    # 3. Chat snippet filter isolates unread section & preserves link inside chat pane
    snippets = whatsapp_automation.extract_relevant_chat_snippets(
        [
            "Old message",
            "1:00 PM",
            "Read",
            "2 UNREAD MESSAGES",
            "Please watch this",
            "https://www.instagram.com/reel/AbCd123/",
            "1:45 PM",
        ],
        active_chat="Rahul",
        limit=4,
    )
    assert snippets == ["Please watch this", "https://www.instagram.com/reel/AbCd123/"]

    # 4. VoiceEngine.speak sanitizes links automatically before TTS
    ve = voice_engine.VoiceEngine()
    ve.tts = MagicMock()
    ve.speak("Rahul sent https://youtube.com/shorts/abc123?feature=share", wait=False)
    ve.tts.speak.assert_called_once()
    spoken_arg = ve.tts.speak.call_args[0][0]
    assert "http" not in spoken_arg.lower()
    assert "youtube shorts" in spoken_arg.lower()

    # 5. WHATSAPP_CHECK announces link types cleanly & WHATSAPP_READ_MESSAGE summarizes active chat
    rd_intent = command_engine.parse_command("Friday, read the whatsapp message")
    assert rd_intent.intent == "WHATSAPP_READ_MESSAGE"

    dispatcher = action_dispatcher.ActionDispatcher()
    fake_single_reel = {
        "ok": True,
        "uia_available": True,
        "unread_filter_used": True,
        "source": "uia",
        "launched": {"ok": True, "app_name": "WhatsApp"},
        "chats": [
            {
                "sender": "Rahul",
                "unread_count": 1,
                "preview": "https://www.instagram.com/reel/AbCd123/",
                "time": "1:45 PM",
                "is_unread": True,
            }
        ],
    }
    with patch("whatsapp_automation.get_unread_chats", return_value=fake_single_reel):
        res_chk = dispatcher.dispatch_text("check any messages from whatsapp")
        assert res_chk.ok is True
        assert "http" not in res_chk.reply.lower()
        assert "instagram reel" in res_chk.reply.lower()

    with patch(
        "whatsapp_automation.summarize_active_chat",
        return_value={
            "ok": True,
            "sender": "Rahul",
            "messages": ["Important deadline at 5 PM tomorrow"],
            "summary": "Rahul: Important deadline at 5 PM tomorrow.",
        },
    ):
        res_rd = dispatcher.dispatch_text("what did he send")
        assert res_rd.ok is True
        assert res_rd.intent == "WHATSAPP_READ_MESSAGE"
        assert "5 PM tomorrow" in res_rd.reply


