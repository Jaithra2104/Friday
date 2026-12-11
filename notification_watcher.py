"""
notification_watcher.py — Watches Windows Phone Link notifications for incoming calls.
Reads from the Windows notification database (SQLite) by copying it to avoid lock issues.
"""
import os
import re
import time
import shutil
import sqlite3
import tempfile
import threading
import xml.etree.ElementTree as ET

NOTIF_DB = os.path.expandvars(
    r"%LOCALAPPDATA%\Microsoft\Windows\Notifications\wpndatabase.db"
)

_call_callback = None   # fn(caller_name: str)
_whatsapp_callback = None  # fn(msg_dict: dict)
_seen_ids = set()
_seen_whatsapp_ids = set()
_watching = False
_pending_call = None    # stores current caller so Friday can pick up / reject


def set_call_callback(fn):
    """Register a function to call when an incoming call is detected."""
    global _call_callback
    _call_callback = fn


def set_whatsapp_callback(fn):
    """Register a function to call when a new WhatsApp message notification arrives."""
    global _whatsapp_callback
    _whatsapp_callback = fn


def get_pending_call():
    return _pending_call


def clear_pending_call():
    global _pending_call
    _pending_call = None


def _copy_and_read_db():
    """Copy locked Windows notification DB to a temp file and read it."""
    if not os.path.exists(NOTIF_DB):
        return []
    tmp_path = None
    try:
        with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as tf:
            tmp_path = tf.name
        shutil.copy2(NOTIF_DB, tmp_path)
        conn = sqlite3.connect(tmp_path)
        cursor = conn.cursor()
        cursor.execute("""
            SELECT Id, HandlerId, Payload, ArrivalTime
            FROM Notification
            WHERE (HandlerId LIKE '%YourPhone%'
                OR HandlerId LIKE '%PhoneLink%'
                OR HandlerId LIKE '%yourphone%')
            ORDER BY ArrivalTime DESC
            LIMIT 20
        """)
        rows = cursor.fetchall()
        conn.close()
        return rows
    except Exception as e:
        print(f"[NOTIF] DB read error: {e}")
        return []
    finally:
        if tmp_path:
            try:
                os.unlink(tmp_path)
            except Exception:
                pass


def _copy_and_read_whatsapp_db(limit=15):
    """Copy locked Windows notification DB and read recent WhatsApp notification rows."""
    if not os.path.exists(NOTIF_DB):
        return []
    tmp_path = None
    conn = None
    try:
        with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as tf:
            tmp_path = tf.name
        shutil.copy2(NOTIF_DB, tmp_path)
        conn = sqlite3.connect(tmp_path)
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT n.Id, nh.PrimaryId, n.Payload, n.ArrivalTime
            FROM Notification n
            LEFT JOIN NotificationHandler nh ON n.HandlerId = nh.RecordId
            WHERE lower(COALESCE(nh.PrimaryId, '')) LIKE '%whatsapp%'
            ORDER BY n.ArrivalTime DESC
            LIMIT ?
            """,
            (int(limit),),
        )
        rows = cursor.fetchall()
        return rows
    except Exception as e:
        print(f"[NOTIF] WhatsApp DB read error: {e}")
        return []
    finally:
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass
        if tmp_path:
            try:
                os.unlink(tmp_path)
            except Exception:
                pass


def _parse_whatsapp_payload(payload_bytes, handler_id=""):
    """Extract {sender, message, source} from a Windows WhatsApp toast XML payload."""
    if not payload_bytes or _is_call_notification(payload_bytes):
        return None
    try:
        payload_str = (
            payload_bytes.decode("utf-8", errors="ignore")
            if isinstance(payload_bytes, bytes)
            else str(payload_bytes)
        )
        root = ET.fromstring(payload_str)
        texts = [(t.text or "").strip() for t in root.findall(".//{*}text")]
        texts = [t for t in texts if t]
        if not texts:
            return None

        handler_l = str(handler_id or "").lower()
        # Phone Link notifications include app title ("WhatsApp") as the first <text> node
        if texts[0].lower() in ("whatsapp", "whatsapp desktop", "phone link") and len(texts) >= 2:
            sender = texts[1]
            message = texts[2] if len(texts) >= 3 else ""
        else:
            sender = texts[0]
            message = texts[1] if len(texts) >= 2 else ""

        if not sender or sender.lower() in ("whatsapp", "checking for new messages"):
            return None

        # Skip generic summary rows like "5 messages from 2 chats" if no individual sender
        if re.match(r"^\d+\s+new\s+messages?$", sender, re.I):
            return None

        source = "phone_link" if "yourphone" in handler_l else "whatsapp_desktop"
        return {"sender": sender, "message": message, "source": source}
    except Exception:
        return None


def get_recent_whatsapp_messages(limit=5):
    """Return recent deduplicated WhatsApp message notifications (newest first)."""
    rows = _copy_and_read_whatsapp_db(limit=max(limit * 3, 15))
    results = []
    seen_pairs = set()
    for nid, handler, payload, arrival in rows:
        parsed = _parse_whatsapp_payload(payload, handler)
        if not parsed:
            continue
        key = (parsed["sender"].lower(), parsed["message"].lower())
        if key in seen_pairs:
            continue
        seen_pairs.add(key)
        parsed["id"] = nid
        parsed["arrival"] = arrival
        results.append(parsed)
        if len(results) >= limit:
            break
    return results


def _extract_caller(payload_bytes):
    """Parse the notification XML payload to find the caller name."""
    if not payload_bytes:
        return "Someone"
    try:
        payload_str = payload_bytes.decode("utf-8", errors="ignore") \
            if isinstance(payload_bytes, bytes) else str(payload_bytes)

        # Try XML parsing
        root = ET.fromstring(payload_str)
        texts = root.findall('.//{*}text')
        for t in texts:
            val = (t.text or "").strip()
            if val and val.lower() not in ["incoming call", "calling", "call", ""]:
                return val

        # Regex fallback
        match = re.search(r'>([^<]{2,40})<', payload_str)
        if match:
            return match.group(1).strip()
    except Exception as e:
        print(f"[NOTIF] Payload parse error: {e}")
    return "Someone"


def _is_call_notification(payload_bytes):
    """Returns True if the notification payload is about an incoming call."""
    if not payload_bytes:
        return False
    try:
        text = payload_bytes.decode("utf-8", errors="ignore") \
            if isinstance(payload_bytes, bytes) else str(payload_bytes)
        keywords = ["incoming call", "is calling", "calling you", "phone call", "incomingcall"]
        return any(kw in text.lower() for kw in keywords)
    except:
        return False


def _poll_loop():
    global _pending_call
    print("[NOTIF] Phone Link watcher started.")
    # Seed pre-existing notification IDs so startup doesn't re-announce old calls or messages
    try:
        for (nid, _, _, _) in _copy_and_read_db():
            _seen_ids.add(nid)
    except Exception:
        pass
    try:
        for (nid, _, _, _) in _copy_and_read_whatsapp_db(limit=25):
            _seen_whatsapp_ids.add(nid)
    except Exception:
        pass

    while _watching:
        try:
            rows = _copy_and_read_db()
            for (nid, handler, payload, arrival) in rows:
                if nid in _seen_ids:
                    continue
                _seen_ids.add(nid)
                if len(_seen_ids) > 500:
                    # Keep set bounded
                    excess = len(_seen_ids) - 250
                    for old_id in list(_seen_ids)[:excess]:
                        _seen_ids.discard(old_id)

                if _is_call_notification(payload):
                    caller = _extract_caller(payload)
                    _pending_call = caller
                    print(f"[NOTIF] Incoming call detected from: {caller}")
                    if _call_callback:
                        _call_callback(caller)

            wa_rows = _copy_and_read_whatsapp_db(limit=10)
            for (nid, handler, payload, arrival) in reversed(wa_rows):
                if nid in _seen_whatsapp_ids:
                    continue
                _seen_whatsapp_ids.add(nid)
                if len(_seen_whatsapp_ids) > 500:
                    excess = len(_seen_whatsapp_ids) - 250
                    for old_id in list(_seen_whatsapp_ids)[:excess]:
                        _seen_whatsapp_ids.discard(old_id)

                parsed = _parse_whatsapp_payload(payload, handler)
                if parsed and _whatsapp_callback:
                    print(f"[NOTIF] New WhatsApp message from: {parsed['sender']}")
                    _whatsapp_callback(parsed)
        except Exception as e:
            print(f"[NOTIF] Poll error: {e}")

        time.sleep(3)


def start_watching():
    """Start the background notification watcher thread."""
    global _watching
    if _watching:
        return
    _watching = True
    t = threading.Thread(target=_poll_loop, daemon=True)
    t.start()


def stop_watching():
    global _watching
    _watching = False
