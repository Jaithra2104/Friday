"""
Offline & Windows 11 unit + integration tests for FRIDAY 2.0 backend modules.
"""

import datetime
import json
import sys
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import action_dispatcher
import app_launcher
import command_engine
import file_manager
import notification_watcher
import reminder_store
import system_control
from voice_engine import SpeechWorker


def test_natural_language_app_variants():
    variants = [
        ("Friday, open WhatsApp.", ["whatsapp"]),
        ("Can you launch WhatsApp?", ["whatsapp"]),
        ("I want to use WhatsApp.", ["whatsapp"]),
        ("Start Chrome for me.", ["chrome"]),
        ("Friday, bring up Spotify.", ["spotify"]),
        ("Launch Visual Studio Code", ["visual studio code"]),
        ("Open Chrome and Notepad", ["chrome", "notepad"]),
    ]
    for text, expected in variants:
        parsed = command_engine.parse_command(text)
        assert parsed.intent == "OPEN_APPS", f"Failed for {text}: {parsed}"
        assert parsed.entities["apps"] == expected


def test_natural_language_system_and_web_intents():
    assert command_engine.parse_command("Open my Downloads folder").intent == "OPEN_FOLDER"
    assert command_engine.parse_command("Open my Downloads folder").entities["folder"] == "downloads"

    web_open = command_engine.parse_command("Open YouTube.")
    assert web_open.intent == "WEB_OPEN"
    assert "youtube.com" in web_open.entities["url"]

    web_search = command_engine.parse_command("Search Google for Python tutorials.")
    assert web_search.intent == "WEB_SEARCH"
    assert "python tutorials" in web_search.entities["query"]

    vol = command_engine.parse_command("Set volume to 65")
    assert vol.intent == "VOLUME_CONTROL"
    assert vol.entities["level"] == 65

    pwr = command_engine.parse_command("Shutdown PC")
    assert pwr.intent == "POWER_ACTION"
    assert pwr.requires_confirmation is True

    cls = command_engine.parse_command("Close Notepad")
    assert cls.intent == "CLOSE_APP"
    assert cls.requires_confirmation is False

    cls_win = command_engine.parse_command("Close this window")
    assert cls_win.intent == "CLOSE_APP"
    assert cls_win.requires_confirmation is False


def test_windows_app_discovery_real_catalog():
    count = app_launcher.refresh_catalog()
    assert count > 10
    for target in ("WhatsApp", "Google Chrome", "Visual Studio Code", "Notepad", "Calculator", "File Explorer", "Settings"):
        entry = app_launcher.resolve_app(target)
        assert entry is not None, f"Expected to discover {target} on Windows 11"

    missing = app_launcher.resolve_app("NonExistentAppXYZ_98765")
    assert missing is None


def test_missing_app_returns_clear_error():
    res = app_launcher.launch_app("NonExistentAppXYZ_98765")
    assert res.ok is False
    assert "couldn't find" in res.message.lower()


def test_safe_math_no_eval():
    assert action_dispatcher.safe_eval_math("25 times 4") == "The answer is 100."
    assert action_dispatcher.safe_eval_math("10 / 0") == "You can't divide by zero, sir."
    assert action_dispatcher.safe_eval_math("__import__('os').system('echo hi')") is None


def test_confirmation_flow_for_destructive_actions():
    events = []
    dispatcher = action_dispatcher.ActionDispatcher(event_callback=events.append)

    res1 = dispatcher.dispatch_text("Shutdown PC")
    assert res1.ok is False
    assert res1.confirmation_required is True
    assert "confirm" in res1.reply.lower()

    res2 = dispatcher.dispatch_text("cancel")
    assert res2.ok is True
    assert "cancelled" in res2.reply.lower()

    with patch("system_control.pc_control.shutdown_pc") as mock_shut:
        dispatcher.dispatch_text("Shutdown PC")
        res3 = dispatcher.dispatch_text("confirm")
        assert res3.ok is True
        mock_shut.assert_called_once()


def test_close_app_no_confirmation_and_active_window():
    dispatcher = action_dispatcher.ActionDispatcher()
    with patch("app_launcher.close_app") as mock_close:
        mock_close.return_value = app_launcher.LaunchResult(
            ok=True,
            app_name="Sample Window",
            query="active_window",
            verified=True,
            message="Closed Sample Window, sir.",
        )
        res = dispatcher.dispatch_text("close this window")
        assert res.ok is True
        assert res.confirmation_required is False
        assert "closed sample window" in res.reply.lower()
        mock_close.assert_called_once()


def test_file_manager_resolves_standard_folders():
    for folder in ("downloads", "documents", "desktop"):
        resolved = file_manager.resolve_folder(folder)
        assert resolved is not None and resolved.is_dir()


def test_system_control_telemetry_and_volume_state():
    telem = system_control.get_system_telemetry()
    assert 0 <= telem["volume"] <= 100
    assert isinstance(telem["muted"], bool)
    assert 0 <= telem["memoryPercent"] <= 100
    # Verify real pycaw volume setter & restore cleanly
    orig = telem["volume"]
    res = system_control.set_volume(level=orig)
    assert res["ok"] is True
    assert res["volume"] == orig


def test_reminder_store_atomic_crud(tmp_path, monkeypatch):
    rem_file = tmp_path / "reminders_data.json"
    monkeypatch.setattr(reminder_store, "REMINDERS_FILE", str(rem_file))

    dt = datetime.datetime.now() + datetime.timedelta(minutes=30)
    item = reminder_store.add_reminder("Verify Windows build", dt)
    assert rem_file.exists()
    loaded = json.loads(rem_file.read_text(encoding="utf-8"))
    assert len(loaded) == 1
    assert loaded[0]["id"] == item["id"]

    reminder_store.delete_reminder(item["id"])
    assert reminder_store.get_all_reminders() == []


def test_notification_watcher_xml_parser():
    sample_xml = b'<toast><visual><binding><text>Incoming call</text><text>Tony Stark</text></binding></visual></toast>'
    assert notification_watcher._is_call_notification(sample_xml) is True
    assert notification_watcher._extract_caller(sample_xml) == "Tony Stark"


def test_speech_worker_initializes_and_stops():
    worker = SpeechWorker()
    worker.speak("", wait=True)
    worker.stop()


def test_speech_recognition_auto_correction():
    cases = [
        ("Friday, open what sap", ["whatsapp"]),
        ("Launch vs code for me", ["visual studio code"]),
        ("Open you tube", "WEB_OPEN"),
        ("Open chrome browser", ["google chrome"]),
        ("Open note pad", ["notepad"]),
        ("Open calc", ["calculator"]),
    ]
    for text, expected in cases:
        parsed = command_engine.parse_command(text)
        if expected == "WEB_OPEN":
            assert parsed.intent == "WEB_OPEN"
        else:
            assert parsed.intent == "OPEN_APPS"
            assert parsed.entities["apps"] == expected


def test_exit_without_confirmation():
    exit_phrases = [
        "close friday",
        "close the program",
        "close program",
        "close assistant",
        "exit friday",
        "exit the program",
        "shut down friday",
        "quit the program",
        "terminate friday",
    ]
    for phrase in exit_phrases:
        parsed = command_engine.parse_command(phrase)
        assert parsed.intent == "EXIT", f"Expected EXIT for '{phrase}', got {parsed.intent}"
        assert parsed.requires_confirmation is False, f"Expected no confirmation for '{phrase}'"

    # Test through action dispatcher
    called = []
    dispatcher = action_dispatcher.ActionDispatcher()
    dispatcher.set_hooks(exit_cb=lambda: called.append(True))
    res = dispatcher.dispatch_text("Friday, close the program")
    assert res.ok is True
    assert res.confirmation_required is False
    assert "closing friday" in res.reply.lower() or "shutting down" in res.reply.lower()


def test_destructive_windows_operations_still_require_confirmation():
    # Destructive Windows power operations must still require confirmation
    destructive_cases = [
        "shutdown pc",
        "restart computer",
        "sleep the pc",
    ]
    for text in destructive_cases:
        parsed = command_engine.parse_command(text)
        assert parsed.requires_confirmation is True, f"Expected confirmation for destructive action '{text}'"


def test_speaker_verification_workflow(tmp_path):
    import numpy as np
    from speaker_verifier import SpeakerVerifier

    profile_file = tmp_path / "test_speaker_profile.json"
    sv = SpeakerVerifier(profile_path=profile_file, threshold=0.70)
    assert sv.is_enrolled() is False

    t = np.linspace(0, 1.0, 16000)
    user_sample1 = 0.4 * np.sin(2 * np.pi * 200 * t) + 0.2 * np.sin(2 * np.pi * 400 * t)
    user_sample2 = 0.4 * np.sin(2 * np.pi * 202 * t) + 0.2 * np.sin(2 * np.pi * 404 * t)

    ok, msg = sv.enroll_audio([user_sample1, user_sample2])
    assert ok is True
    assert profile_file.exists()
    assert sv.is_enrolled() is True

    # Same voice verification
    auth, conf, reason = sv.verify_speaker(user_sample1)
    assert auth is True
    assert conf >= 0.85
    assert "Authorized speaker" in reason

    # Different frequency (alien speaker)
    other_sample = 0.5 * np.sin(2 * np.pi * 850 * t)
    auth_other, conf_other, _ = sv.verify_speaker(other_sample)
    assert conf_other < conf

    sv.reset_profile()
    assert sv.is_enrolled() is False


def test_short_and_natural_responses():
    long_text = (
        "This is sentence one. Here is sentence two with more detail. "
        "Now sentence three concludes the core idea. Sentence four is too long and should be excluded. "
        "Sentence five should definitely not be present in the output."
    )
    clamped = action_dispatcher._limit_sentences(long_text, max_sentences=3)
    sentence_count = len([s for s in clamped.split(".") if s.strip()])
    assert sentence_count <= 3
    assert "Sentence four" not in clamped

