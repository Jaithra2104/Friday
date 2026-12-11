"""
reminder_store.py — Persistent reminder storage for Friday.

Reminders survive PC restarts. When a reminder fires:
  - Always sends to Telegram + Email (works even if PC is off/locked)
  - Also speaks it via TTS if Friday is running

On startup: loads all pending reminders and re-schedules them.
"""

import os
import json
import time
import datetime
import threading
import tempfile
import uuid
import sys

# Ensure we can import siblings
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import mobile_sender

REMINDERS_FILE = os.path.join(
    os.path.dirname(os.path.abspath(__file__)),
    "reminders_data.json"
)

_speak_callback  = None   # set by friday.pyw: fn(text)
_ui_callback     = None   # set by friday.pyw: fn(text) for status bar
_lock            = threading.Lock()
_loaded_ids      = set()  # prevent double-firing
_running         = False


# ── Config ────────────────────────────────────────────────────────────────

def set_callbacks(speak_fn, ui_fn=None):
    global _speak_callback, _ui_callback
    _speak_callback = speak_fn
    _ui_callback    = ui_fn


# ── Persistence ───────────────────────────────────────────────────────────

def _load_all():
    if not os.path.exists(REMINDERS_FILE):
        return []
    try:
        with open(REMINDERS_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return []


def _save_all(reminders):
    parent = os.path.dirname(REMINDERS_FILE)
    os.makedirs(parent, exist_ok=True)
    tmp_path = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=parent, suffix=".tmp", delete=False
        ) as tf:
            tmp_path = tf.name
            json.dump(reminders, tf, indent=2, ensure_ascii=False)
            tf.flush()
            os.fsync(tf.fileno())
        os.replace(tmp_path, REMINDERS_FILE)
    finally:
        if tmp_path and os.path.exists(tmp_path):
            try:
                os.unlink(tmp_path)
            except Exception:
                pass


# ── Add / list / delete ───────────────────────────────────────────────────

def add_reminder(text: str, target_dt: datetime.datetime) -> dict:
    """
    Save a new reminder to disk.
    Returns the reminder dict.
    """
    with _lock:
        reminders = _load_all()
        rid = uuid.uuid4().hex[:12]
        reminder = {
            "id":     rid,
            "text":   text,
            "target": target_dt.strftime("%Y-%m-%d %H:%M"),
            "sent":   False
        }
        reminders.append(reminder)
        _save_all(reminders)
        print(f"[REMINDER] Saved: '{text}' at {reminder['target']}")
        return reminder


def get_pending_reminders() -> list:
    """Return all unsent reminders."""
    return [r for r in _load_all() if not r.get("sent")]


def get_all_reminders() -> list:
    return _load_all()


def delete_reminder(rid: str):
    with _lock:
        reminders = [r for r in _load_all() if r["id"] != rid]
        _save_all(reminders)


def mark_sent(rid: str):
    with _lock:
        reminders = _load_all()
        for r in reminders:
            if r["id"] == rid:
                r["sent"] = True
        _save_all(reminders)


# ── Firing ────────────────────────────────────────────────────────────────

def _fire(reminder: dict):
    """Fire a reminder — speak it AND send to mobile without stalling scheduler."""
    with _lock:
        if reminder["id"] in _loaded_ids:
            return
        _loaded_ids.add(reminder["id"])

    text  = reminder["text"]
    msg   = f"Friday Reminder: {text}"
    label = f"[REMINDER] {text}"

    print(f"[REMINDER] Firing: {text}")

    # 1. Send to mobile asynchronously so network timeouts don't stall polling
    def _send_mobile():
        try:
            mobile_sender.send_to_mobile(text=msg)
        except Exception as e:
            print(f"[REMINDER] Mobile send error: {e}")

    threading.Thread(target=_send_mobile, daemon=True).start()

    # 2. Speak it (if Friday is running and TTS is available)
    if _speak_callback:
        try:
            _speak_callback(label)
        except Exception as e:
            print(f"[REMINDER] Speak error: {e}")

    if _ui_callback:
        try:
            _ui_callback(label)
        except Exception:
            pass

    mark_sent(reminder["id"])


# ── Scheduler loop ────────────────────────────────────────────────────────

def _scheduler_loop():
    print("[REMINDER] Scheduler started.")
    while _running:
        now = datetime.datetime.now()
        with _lock:
            reminders = _load_all()

        for r in reminders:
            if r.get("sent"):
                continue
            try:
                target = datetime.datetime.strptime(r["target"], "%Y-%m-%d %H:%M")
                if now >= target:
                    _fire(r)
            except Exception as e:
                print(f"[REMINDER] Parse error for '{r}': {e}")

        time.sleep(30)   # check every 30 seconds


def start():
    """Start the background scheduler. Call once at startup."""
    global _running
    if _running:
        return
    _running = True
    t = threading.Thread(target=_scheduler_loop, daemon=True)
    t.start()


def stop():
    global _running
    _running = False


def announce_pending(speak_fn):
    """On startup, tell the user how many reminders are waiting."""
    pending = get_pending_reminders()
    if not pending:
        return
    count = len(pending)
    if count == 1:
        speak_fn(f"Sir, you have one pending reminder: {pending[0]['text']} "
                 f"due at {pending[0]['target']}.")
    else:
        names = ", ".join(r["text"] for r in pending[:3])
        speak_fn(f"Sir, you have {count} pending reminders. Including: {names}.")
