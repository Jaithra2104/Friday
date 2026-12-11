
"""
email_integration.py — Email Intelligence for F.R.I.D.A.Y. 3.0.

Features:
1. n8n Gmail webhook listener.
2. Read-only Gmail IMAP inbox reader.
3. Supabase email event storage and polling.
4. LinkedIn notification classification.
5. Job, offer, certificate, OTP, interview and invitation detection.
6. Natural-language UI and voice notifications.
7. Duplicate notification prevention.
8. Read-only email handling.
"""

from __future__ import annotations

import email as py_email
from email.header import decode_header
import html
import imaplib
import json
import logging
import re
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Set, Tuple

from config import (
    EMAIL_ADDRESS,
    EMAIL_APP_PASSWORD,
    EMAIL_IMAP_HOST,
    EMAIL_POLL_INTERVAL,
    EMAIL_WEBHOOK_HOST,
    EMAIL_WEBHOOK_PORT,
    EMAIL_WEBHOOK_SECRET,
)
from memory_manager import memory


_logger = logging.getLogger("friday.email")
_PREFS_PATH = Path(__file__).resolve().parent / "chira_preferences.json"


PLACEMENT_KEYWORDS = [
    "placement",
    "internship",
    "job offer",
    "interview",
    "shortlisted",
    "assessment",
    "hiring",
    "campus drive",
    "offer letter",
    "selection process",
    "coding round",
    "technical interview",
    "hr round",
    "recruiter",
    "careers",
    "recruitment drive",
    "job opportunity",
]

URGENT_KEYWORDS = [
    "urgent",
    "immediate attention",
    "action required",
    "deadline",
    "security alert",
    "verification code",
    "otp",
    "important update",
]

OTP_KEYWORDS = [
    "one-time password",
    "one time password",
    "verification code",
    "security code",
    "login otp",
    "your otp",
    "password reset code",
    "authentication code",
]

OFFER_KEYWORDS = [
    "offer letter",
    "job offer",
    "employment offer",
    "internship offer",
    "joining letter",
    "appointment letter",
    "offer of employment",
]

CERTIFICATE_KEYWORDS = [
    "certificate is ready",
    "download your certificate",
    "completion certificate",
    "internship certificate",
    "certificate issued",
    "certificate available",
    "course certificate",
    "participation certificate",
]

INTERVIEW_KEYWORDS = [
    "interview invitation",
    "interview scheduled",
    "invited for interview",
    "assessment invitation",
    "technical interview",
    "hr interview",
    "interview details",
]

INVITATION_KEYWORDS = [
    "webinar invitation",
    "workshop invitation",
    "hackathon",
    "event invitation",
    "invitation to attend",
    "registration confirmation",
]


def _decode_mime_text(raw_val: Optional[str]) -> str:
    if not raw_val:
        return ""

    parts: List[str] = []

    try:
        for chunk, enc in decode_header(raw_val):
            if isinstance(chunk, bytes):
                parts.append(
                    chunk.decode(enc or "utf-8", errors="replace")
                )
            else:
                parts.append(str(chunk))

    except Exception:
        return str(raw_val)

    return "".join(parts).strip()


def _strip_html(raw_html: str) -> str:
    text = re.sub(
        r"<(script|style)[^>]*>.*?</\1>",
        " ",
        raw_html,
        flags=re.I | re.S,
    )

    text = re.sub(r"<[^>]+>", " ", text)
    text = html.unescape(text)

    return re.sub(r"\s+", " ", text).strip()


def _extract_email_body(
    msg: py_email.message.Message,
) -> str:

    plain_parts: List[str] = []
    html_parts: List[str] = []

    if msg.is_multipart():

        for part in msg.walk():

            ctype = part.get_content_type()
            disp = str(
                part.get("Content-Disposition", "")
            ).lower()

            if "attachment" in disp:
                continue

            try:
                payload = part.get_payload(decode=True)

                if payload is None:
                    continue

                charset = part.get_content_charset() or "utf-8"
                decoded = payload.decode(
                    charset,
                    errors="replace",
                )

            except Exception:
                continue

            if ctype == "text/plain":
                plain_parts.append(decoded)

            elif ctype == "text/html":
                html_parts.append(decoded)

    else:

        try:
            payload = msg.get_payload(decode=True)

            if payload is not None:
                charset = msg.get_content_charset() or "utf-8"

                decoded = payload.decode(
                    charset,
                    errors="replace",
                )

                if msg.get_content_type() == "text/html":
                    html_parts.append(decoded)
                else:
                    plain_parts.append(decoded)

        except Exception:
            pass

    raw_text = "\n".join(plain_parts).strip()

    if not raw_text and html_parts:
        raw_text = _strip_html("\n".join(html_parts))

    return re.sub(r"\s+", " ", raw_text).strip()


def _load_email_credentials() -> Tuple[str, str, str]:

    addr = EMAIL_ADDRESS
    pwd = EMAIL_APP_PASSWORD
    host = EMAIL_IMAP_HOST or "imap.gmail.com"

    if (not addr or not pwd) and _PREFS_PATH.exists():

        try:
            cfg = json.loads(
                _PREFS_PATH.read_text(encoding="utf-8")
            )

            if not addr:
                cand = str(
                    cfg.get("email_sender", "")
                ).strip()

                if cand and not cand.startswith("YOUR_"):
                    addr = cand

            if not pwd:
                cand_p = str(
                    cfg.get("email_password", "")
                ).strip()

                if cand_p and not cand_p.startswith("YOUR_"):
                    pwd = cand_p

        except Exception:
            pass

    if (
        not addr
        or not pwd
        or addr.startswith("YOUR_")
        or pwd.startswith("YOUR_")
    ):
        return "", "", host

    return addr, pwd, host


class EmailWebhookHandler(BaseHTTPRequestHandler):
    """Processes incoming HTTP webhook calls from n8n."""

    server_instance: Optional["EmailService"] = None

    def log_message(self, format: str, *args: Any) -> None:
        _logger.debug("EmailWebhook: " + format % args)

    def _send_json(
        self,
        status_code: int,
        payload: Any,
    ) -> None:

        body = json.dumps(payload).encode("utf-8")

        self.send_response(status_code)
        self.send_header(
            "Content-Type",
            "application/json",
        )
        self.send_header(
            "Content-Length",
            str(len(body)),
        )
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:

        if self.path in ("/health", "/status"):

            addr, _, _ = _load_email_credentials()

            self._send_json(
                200,
                {
                    "status": "healthy",
                    "service": "FRIDAY Email Intelligence Webhook",
                    "port": (
                        self.server_instance.port
                        if self.server_instance
                        else EMAIL_WEBHOOK_PORT
                    ),
                    "imap_configured": bool(addr),
                },
            )

        elif self.path.startswith("/emails"):

            recent = memory.get_recent_email_events(
                limit=10,
                include_remote=False,
            )

            self._send_json(
                200,
                {"emails": recent},
            )

        else:
            self.send_response(404)
            self.end_headers()

    def do_POST(self) -> None:

        if self.path != "/webhook/email":
            self.send_response(404)
            self.end_headers()
            return

        if EMAIL_WEBHOOK_SECRET:

            provided = self.headers.get(
                "X-Webhook-Secret",
                "",
            ).strip()

            if provided != EMAIL_WEBHOOK_SECRET:
                self._send_json(
                    401,
                    {"error": "Unauthorized"},
                )
                return

        try:
            content_length = int(
                self.headers.get("Content-Length", 0)
            )

            if content_length <= 0 or content_length > 2_000_000:
                self._send_json(
                    400,
                    {"error": "Invalid request size"},
                )
                return

            body_bytes = self.rfile.read(content_length)

            payload = json.loads(
                body_bytes.decode("utf-8")
            )

            if not isinstance(payload, (dict, list)):
                raise ValueError("JSON object or list expected")

        except Exception as e:

            _logger.warning(
                "Failed to decode webhook JSON: %s",
                e,
            )

            self._send_json(
                400,
                {"error": "Invalid JSON"},
            )
            return

        count = 0
        duplicates = 0

        if self.server_instance:

            if isinstance(payload, list):
                items = payload

            elif isinstance(payload.get("emails"), list):
                items = payload["emails"]

            else:
                items = [payload]

            for item in items:

                if not isinstance(item, dict):
                    continue

                if isinstance(item.get("json"), dict):
                    item = item["json"]

                result = self.server_instance.process_email_payload(
                    item,
                    from_webhook=True,
                )

                if result == "processed":
                    count += 1

                elif result == "duplicate":
                    duplicates += 1

        self._send_json(
            200,
            {
                "status": "received",
                "processed": count,
                "duplicates": duplicates,
            },
        )


class _ReusableThreadingHTTPServer(ThreadingHTTPServer):
    allow_reuse_address = True
    daemon_threads = True


class EmailService:
    """Manages webhook, IMAP, classification and notifications."""

    _instance: Optional["EmailService"] = None
    _lock = threading.Lock()

    def __init__(
        self,
        port: int = EMAIL_WEBHOOK_PORT,
        host: str = EMAIL_WEBHOOK_HOST,
    ) -> None:

        self.port = port
        self.host = host

        self.httpd: Optional[ThreadingHTTPServer] = None
        self.thread: Optional[threading.Thread] = None
        self._poll_thread: Optional[threading.Thread] = None

        self._stop_event = threading.Event()

        self._notify_cb: Optional[
            Callable[[Dict[str, Any]], None]
        ] = None

        self._speak_cb: Optional[
            Callable[[str], None]
        ] = None

        self._seen_keys: Set[str] = set()
        self._seen_lock = threading.Lock()

        self._running = False

    @classmethod
    def get_instance(cls) -> "EmailService":

        with cls._lock:

            if cls._instance is None:
                cls._instance = cls()

            return cls._instance

    def set_callbacks(
        self,
        notify_cb: Optional[
            Callable[[Dict[str, Any]], None]
        ] = None,
        speak_cb: Optional[
            Callable[[str], None]
        ] = None,
    ) -> None:

        self._notify_cb = notify_cb
        self._speak_cb = speak_cb

    def start(self) -> None:
        """Start webhook server and background email watcher."""

        if self._running:
            return

        self._stop_event.clear()
        self._running = True

        def _serve() -> None:

            try:

                EmailWebhookHandler.server_instance = self

                self.httpd = _ReusableThreadingHTTPServer(
                    (self.host, self.port),
                    EmailWebhookHandler,
                )

                _logger.info(
                    "FRIDAY Email Webhook listening on http://%s:%d/webhook/email",
                    self.host,
                    self.port,
                )

                self.httpd.serve_forever()

            except Exception as e:

                _logger.warning(
                    "Email webhook server failed on %s:%d: %s",
                    self.host,
                    self.port,
                    e,
                )

                self._running = False

        self.thread = threading.Thread(
            target=_serve,
            daemon=True,
            name="FridayEmailWebhook",
        )

        self.thread.start()

        self._poll_thread = threading.Thread(
            target=self._poll_loop,
            daemon=True,
            name="FridayEmailPoller",
        )

        self._poll_thread.start()

    def stop(self) -> None:

        self._running = False
        self._stop_event.set()

        if self.httpd:

            try:
                self.httpd.shutdown()
                self.httpd.server_close()

            except Exception:
                pass

            self.httpd = None

    def _make_dedup_key(
        self,
        message_id: str,
        sender: str,
        subject: str,
    ) -> str:

        if message_id:
            return f"id:{message_id}"

        return (
            f"ss:{sender.lower().strip()}|"
            f"{subject.lower().strip()}"
        )

    def _seed_seen(self) -> None:
        """Avoid replaying previously stored notifications on startup."""

        try:

            for ev in memory.get_recent_email_events(limit=25):

                key = self._make_dedup_key(
                    str(ev.get("message_id", "")),
                    str(ev.get("sender", "")),
                    str(ev.get("subject", "")),
                )

                with self._seen_lock:
                    self._seen_keys.add(key)

        except Exception as e:
            _logger.debug("Could not seed email history: %s", e)

        imap_res = self.fetch_inbox_emails(
            limit=10,
            unread_only=True,
        )

        if imap_res.get("ok"):

            for item in imap_res.get("emails", []):

                key = self._make_dedup_key(
                    str(item.get("message_id", "")),
                    str(item.get("sender", "")),
                    str(item.get("subject", "")),
                )

                with self._seen_lock:
                    self._seen_keys.add(key)

    def _poll_loop(self) -> None:

        self._seed_seen()

        while not self._stop_event.wait(
            timeout=float(EMAIL_POLL_INTERVAL)
        ):

            try:

                imap_res = self.fetch_inbox_emails(
                    limit=5,
                    unread_only=True,
                )

                if imap_res.get("ok"):

                    for item in reversed(
                        imap_res.get("emails", [])
                    ):

                        key = self._make_dedup_key(
                            str(item.get("message_id", "")),
                            str(item.get("sender", "")),
                            str(item.get("subject", "")),
                        )

                        with self._seen_lock:
                            if key in self._seen_keys:
                                continue

                        self.process_email_payload(item, from_webhook=True)

                for ev in reversed(
                    memory.get_recent_email_events(limit=5)
                ):

                    key = self._make_dedup_key(
                        str(ev.get("message_id", "")),
                        str(ev.get("sender", "")),
                        str(ev.get("subject", "")),
                    )

                    with self._seen_lock:

                        if key in self._seen_keys:
                            continue

                        self._seen_keys.add(key)

                    ev_notify = dict(ev)
                    ev_notify["force_speak"] = not bool(ev.get("silent", False))
                    self._dispatch_alert_callbacks(ev_notify)

            except Exception as e:

                _logger.debug(
                    "Email poller iteration error: %s",
                    e,
                )

    def classify_email(
        self,
        sender: str,
        subject: str,
        body: str,
    ) -> Dict[str, str]:
        """Classify incoming emails into useful categories."""

        text = f"{sender} {subject} {body}".lower()
        sender_lower = sender.lower()
        subject_lower = subject.lower()

        is_linkedin = (
            "linkedin" in sender_lower
            or "linkedin" in text
        )

        if is_linkedin:

            if any(x in text for x in [
                "accepted your invitation",
                "accepted your connection",
                "connection acceptance",
                "connection accepted",
                "is now a connection",
                "is now your connection",
            ]):

                return {
                    "category": "linkedin_connection_accepted",
                    "priority": "medium",
                }

            if any(x in text for x in [
                "invited you to connect",
                "wants to connect",
                "invitation to connect",
                "connection request",
            ]):

                return {
                    "category": "linkedin_connection_request",
                    "priority": "medium",
                }

            if any(x in text for x in [
                "new message",
                "sent you a message",
                "inmail",
            ]):

                return {
                    "category": "linkedin_message",
                    "priority": "high",
                }

            if any(x in text for x in [
                "viewed your profile",
                "mentioned you",
            ]):

                return {
                    "category": "linkedin_activity",
                    "priority": "medium",
                }

            return {
                "category": "linkedin_activity",
                "priority": "medium",
            }

        if any(x in text for x in OTP_KEYWORDS):

            return {
                "category": "otp",
                "priority": "high",
            }

        if any(x in text for x in OFFER_KEYWORDS):

            return {
                "category": "job_offer",
                "priority": "high",
            }

        if any(x in text for x in CERTIFICATE_KEYWORDS):

            return {
                "category": "certificate",
                "priority": "high",
            }

        if any(x in text for x in INTERVIEW_KEYWORDS):

            return {
                "category": "interview",
                "priority": "high",
            }

        if any(x in text for x in [
            "placement drive",
            "campus recruitment",
            "job opportunity",
            "shortlisted",
            "recruitment drive",
            "internship opportunity",
            "selection process",
        ]):

            return {
                "category": "placement",
                "priority": "high",
            }

        if any(x in text for x in INVITATION_KEYWORDS):

            return {
                "category": "invitation",
                "priority": "medium",
            }

        if any(x in text for x in URGENT_KEYWORDS):

            return {
                "category": "alert",
                "priority": "high",
            }

        return {
            "category": "general",
            "priority": "normal",
        }

    @staticmethod
    def _short_description(snippet: str, subject: str, max_len: int = 120) -> str:
        """Build a clean, link-free single-sentence short description of an email."""
        import message_summarizer

        clean = message_summarizer.summarize_content(snippet, kind="email", max_chars=max_len, use_ai=False)
        if not clean:
            return ""
        # Avoid repeating the exact subject verbatim
        if clean.lower() == str(subject or "").strip().lower():
            return ""
        return clean

    def _build_notification_text(
        self,
        sender: str,
        subject: str,
        category: str,
        snippet: str = "",
    ) -> str:
        """Generate an immediate, natural spoken notification with a short description."""
        desc = self._short_description(snippet, subject)
        tail = f" {desc}" if desc else ""

        if category == "linkedin_connection_accepted":
            person = re.sub(
                r"\s+(?:accepted your invitation|accepted your connection|is now a connection).*$",
                "",
                subject,
                flags=re.I,
            ).strip()
            if person and person.lower() not in ("linkedin", "linkedin connection acceptance"):
                return f"Sir, you got a new email: {person} has accepted your LinkedIn connection request.{tail}"
            return f"Sir, you got a new email: someone has accepted your LinkedIn connection request.{tail}"

        if category == "linkedin_connection_request":
            return f"Sir, you got a new email: you have a new LinkedIn connection request. {subject}.{tail}"

        if category == "linkedin_message":
            return f"Sir, you got a new LinkedIn message from {sender}: {subject}.{tail}"

        if category == "linkedin_activity":
            return f"Sir, you got a new LinkedIn notification: {subject}.{tail}"

        if category == "otp":
            return f"Sir, you got a new verification or OTP email from {sender}. Please check your inbox securely."

        if category == "job_offer":
            return f"Sir, you got a new email: job or internship offer from {sender}. {subject}.{tail}"

        if category == "certificate":
            return f"Sir, you got a new email from {sender} regarding a certificate: {subject}.{tail}"

        if category == "interview":
            return f"Sir, you got a new email: interview or assessment update from {sender}. {subject}.{tail}"

        if category == "placement":
            return f"Sir, you got a new email: placement opportunity from {sender}. {subject}.{tail}"

        if category == "invitation":
            return f"Sir, you got a new email: invitation from {sender} about {subject}.{tail}"

        if category == "alert":
            return f"Sir, you got a new important alert from {sender}: {subject}.{tail}"

        return f"Sir, you got a new email from {sender} about {subject}.{tail}"

    def _dispatch_alert_callbacks(
        self,
        email_obj: Dict[str, Any],
    ) -> None:

        sender = str(
            email_obj.get("sender", "Unknown Sender")
        ).strip()

        subject = str(
            email_obj.get("subject", "No Subject")
        ).strip()

        category = str(
            email_obj.get("category", "general")
        ).strip()

        priority = str(
            email_obj.get("priority", "normal")
        ).strip()

        snippet = str(
            email_obj.get("snippet", "")
        )[:180]

        notification_text = (
            email_obj.get("notification")
            or self._build_notification_text(
                sender,
                subject,
                category,
                snippet,
            )
        )

        event = {
            "type": "emailAlert",
            "email": {
                "sender": sender,
                "subject": subject,
                "category": category,
                "priority": priority,
                "snippet": snippet,
                "notification": notification_text,
            },
        }

        if self._notify_cb:

            try:
                self._notify_cb(event)

            except Exception as e:

                _logger.debug(
                    "Failed to deliver UI email notification: %s",
                    e,
                )

        should_speak = bool(email_obj.get("force_speak", False)) or (
            priority in ("high", "medium")
            or category.startswith("linkedin_")
        )

        if should_speak and self._speak_cb:

            try:
                self._speak_cb(notification_text)

            except Exception as e:

                _logger.debug(
                    "Failed to speak email announcement: %s",
                    e,
                )

    @staticmethod
    def _coerce_sender(raw_sender: Any) -> str:
        if isinstance(raw_sender, dict):
            if raw_sender.get("text"):
                return str(raw_sender["text"]).strip()
            vals = raw_sender.get("value")
            if isinstance(vals, list) and vals and isinstance(vals[0], dict):
                return str(vals[0].get("name") or vals[0].get("address") or "Unknown Sender").strip()
        return str(raw_sender or "Unknown Sender").strip()

    def process_email_payload(
        self,
        data: Dict[str, Any],
        from_webhook: bool = False,
    ) -> str:
        """Normalize, classify, save and notify an incoming email."""

        if isinstance(data.get("json"), dict):
            data = data["json"]

        raw_sender = (
            data.get("sender")
            or data.get("From")
            or data.get("from")
            or data.get("from_email")
            or data.get("author")
            or "Unknown Sender"
        )
        sender = self._coerce_sender(raw_sender)

        subject = str(
            data.get("subject")
            or data.get("Subject")
            or data.get("title")
            or "No Subject"
        ).strip()

        body = str(
            data.get("body")
            or data.get("text")
            or data.get("textPlain")
            or data.get("snippet")
            or data.get("summary")
            or ""
        ).strip()

        message_id = str(
            data.get("message_id")
            or data.get("id")
            or ""
        ).strip()

        classification = self.classify_email(
            sender,
            subject,
            body,
        )

        category = str(data.get("category") or classification["category"]).strip()
        priority = str(data.get("priority") or classification["priority"]).strip()

        dedup_key = self._make_dedup_key(
            message_id,
            sender,
            subject,
        )

        with self._seen_lock:

            if dedup_key in self._seen_keys:
                return "duplicate"

            self._seen_keys.add(dedup_key)

        notification_text = self._build_notification_text(
            sender,
            subject,
            category,
            body[:180],
        )

        try:

            memory.log_email_event(
                sender=sender,
                subject=subject,
                snippet=body[:200],
                category=category,
                priority=priority,
                message_id=message_id,
                body_text=body[:600],
            )

        except Exception as e:

            _logger.warning(
                "Could not save email event: %s",
                e,
            )

        self._dispatch_alert_callbacks(
            {
                "sender": sender,
                "subject": subject,
                "category": category,
                "priority": priority,
                "snippet": body[:180],
                "notification": notification_text,
                "force_speak": bool(from_webhook and not data.get("silent", False)),
            }
        )

        return "processed"

    def fetch_inbox_emails(
        self,
        limit: int = 5,
        unread_only: bool = True,
        query_filter: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Read-only IMAP fetch of recent inbox emails."""

        addr, pwd, host = _load_email_credentials()

        if not addr or not pwd:

            return {
                "ok": False,
                "imap_configured": False,
                "emails": [],
                "message": "Direct IMAP credentials not configured.",
            }

        conn = None

        try:

            conn = imaplib.IMAP4_SSL(
                host,
                993,
                timeout=10,
            )

            conn.login(addr, pwd)
            conn.select("INBOX", readonly=True)

            criteria = "UNSEEN" if unread_only else "ALL"

            status, msg_nums = conn.search(
                None,
                criteria,
            )

            if (
                status != "OK"
                or not msg_nums
                or not msg_nums[0]
            ):

                return {
                    "ok": True,
                    "imap_configured": True,
                    "emails": [],
                    "message": "No matching emails found.",
                }

            ids = msg_nums[0].split()

            recent_ids = list(
                reversed(ids[-max(limit * 2, limit):])
            )

            emails: List[Dict[str, Any]] = []

            for eid in recent_ids:

                res_status, msg_data = conn.fetch(
                    eid,
                    "(BODY.PEEK[])",
                )

                if res_status != "OK" or not msg_data:
                    continue

                raw_bytes = None

                for part in msg_data:

                    if isinstance(part, tuple) and len(part) >= 2:
                        raw_bytes = part[1]
                        break

                if not raw_bytes:
                    continue

                parsed = py_email.message_from_bytes(
                    raw_bytes
                )

                sender = _decode_mime_text(
                    parsed.get("From", "Unknown")
                )

                subject = _decode_mime_text(
                    parsed.get("Subject", "No Subject")
                )

                date_str = _decode_mime_text(
                    parsed.get("Date", "")
                )

                message_id = _decode_mime_text(
                    parsed.get("Message-ID", "")
                )

                body = _extract_email_body(parsed)

                if query_filter:

                    qf = query_filter.lower()

                    if (
                        qf not in sender.lower()
                        and qf not in subject.lower()
                        and qf not in body.lower()
                    ):
                        continue

                classification = self.classify_email(
                    sender,
                    subject,
                    body,
                )

                emails.append(
                    {
                        "sender": sender,
                        "subject": subject,
                        "snippet": body[:240],
                        "body": body[:600],
                        "category": classification["category"],
                        "priority": classification["priority"],
                        "message_id": message_id,
                        "created_at": date_str,
                        "source": "imap",
                    }
                )

                if len(emails) >= limit:
                    break

            return {
                "ok": True,
                "imap_configured": True,
                "emails": emails,
                "message": (
                    f"Fetched {len(emails)} email(s) via IMAP."
                ),
            }

        except Exception as e:

            _logger.warning(
                "IMAP check failed: %s",
                e,
            )

            return {
                "ok": False,
                "imap_configured": True,
                "emails": [],
                "message": (
                    f"Could not connect to mailbox "
                    f"({type(e).__name__})."
                ),
            }

        finally:

            if conn is not None:

                try:
                    conn.logout()

                except Exception:
                    pass

    def check_emails(
        self,
        unread_only: bool = False,
        category: Optional[str] = None,
        limit: int = 5,
    ) -> Dict[str, Any]:
        """
        Check emails across IMAP and Supabase.
        Returns structured results and a concise spoken summary.
        """

        combined: List[Dict[str, Any]] = []

        imap_res = self.fetch_inbox_emails(
            limit=limit,
            unread_only=unread_only,
        )

        imap_ok = bool(imap_res.get("ok"))
        imap_configured = bool(
            imap_res.get("imap_configured")
        )

        if imap_ok:

            for item in imap_res.get("emails", []):

                memory.log_email_event(
                    sender=item["sender"],
                    subject=item["subject"],
                    snippet=item["snippet"],
                    category=item["category"],
                    priority=item["priority"],
                    message_id=item.get("message_id", ""),
                    body_text=item.get("body", ""),
                )

                combined.append(item)

        try:

            query_cat = None if (category and category.lower() == "placement") else category
            stored = memory.get_recent_email_events(
                limit=limit * 3,
                category=query_cat,
            )

            for ev in stored:
                combined.append(ev)

        except Exception as e:

            _logger.warning(
                "Could not retrieve stored email events: %s",
                e,
            )

        if category and category.lower() not in ("all", ""):

            cat_l = category.lower()
            allowed_cats = (
                {"placement", "interview", "job_offer"}
                if cat_l == "placement"
                else {cat_l}
            )

            combined = [
                e for e in combined
                if str(
                    e.get("category", "")
                ).lower() in allowed_cats
            ]

        deduped: List[Dict[str, Any]] = []
        seen = set()

        for item in combined:

            key = self._make_dedup_key(
                str(item.get("message_id", "")),
                str(item.get("sender", "")),
                str(item.get("subject", "")),
            )

            if key not in seen:

                seen.add(key)
                deduped.append(item)

                if len(deduped) >= limit:
                    break

        if not deduped:

            if imap_configured and not imap_ok:

                summary = (
                    "I couldn't reach your mailbox right now "
                    "and no recent n8n email alerts were logged, sir."
                )

            elif unread_only:

                summary = "You have no unread emails right now, sir."

            else:

                summary = (
                    "No recent emails found from your inbox "
                    "or n8n webhook, sir."
                )

            return {
                "ok": True,
                "emails": [],
                "total": 0,
                "high_priority_count": 0,
                "summary": summary,
                "details_text": summary,
                "imap_configured": imap_configured,
            }

        high_count = sum(
            1 for e in deduped
            if str(e.get("priority", "")).lower() == "high"
        )

        latest = deduped[0]

        latest_sender = latest.get(
            "sender",
            "Unknown",
        )

        latest_subject = latest.get(
            "subject",
            "No Subject",
        )

        if high_count > 0:

            summary = (
                f"You have {len(deduped)} recent emails, sir, "
                f"including {high_count} important updates. "
                f"Latest from {latest_sender}: {latest_subject}."
            )

        else:

            summary = (
                f"You have {len(deduped)} recent emails, sir. "
                f"Latest is from {latest_sender} "
                f"about {latest_subject}."
            )

        lines = []

        for idx, e in enumerate(deduped, 1):

            tag = (
                f"[{str(e.get('category', 'general')).upper()}]"
            )

            if str(
                e.get("priority", "")
            ).lower() == "high":

                tag += " [IMPORTANT]"

            notification = self._build_notification_text(
                str(e.get("sender", "Unknown")),
                str(e.get("subject", "No Subject")),
                str(e.get("category", "general")),
            )

            lines.append(
                f"{idx}. {tag}\n"
                f"   {notification}\n"
                f"   From: {e.get('sender', 'Unknown')}\n"
                f"   Subject: {e.get('subject', 'No Subject')}\n"
                f"   Preview: {e.get('snippet', '')[:180]}"
            )

        return {
            "ok": True,
            "emails": deduped,
            "total": len(deduped),
            "high_priority_count": high_count,
            "summary": summary,
            "details_text": "\n\n".join(lines),
            "imap_configured": imap_configured,
        }

    def read_email(
        self,
        query: Optional[str] = None,
        index: int = 0,
    ) -> Dict[str, Any]:
        """Retrieve a specific or latest email."""

        res = self.check_emails(
            unread_only=False,
            limit=10,
        )

        emails: List[Dict[str, Any]] = res.get(
            "emails",
            [],
        )

        if not emails:

            msg = (
                "There are no recent emails to read right now, sir."
            )

            return {
                "ok": False,
                "email": None,
                "summary": msg,
                "details_text": msg,
            }

        chosen = None

        if query:

            ql = query.lower()

            for e in emails:

                hay = (
                    f"{e.get('sender', '')} "
                    f"{e.get('subject', '')} "
                    f"{e.get('category', '')} "
                    f"{e.get('snippet', '')}"
                ).lower()

                if ql in hay:
                    chosen = e
                    break

        if chosen is None:

            safe_idx = max(
                0,
                min(index, len(emails) - 1),
            )

            chosen = emails[safe_idx]

        sender = chosen.get("sender", "Unknown")
        subject = chosen.get("subject", "No Subject")

        body = (
            chosen.get("body")
            or chosen.get("snippet")
            or "(No body content available)"
        )

        import message_summarizer

        spoken_preview = message_summarizer.summarize_content(
            body,
            kind="email",
            max_chars=200,
            use_ai=True,
        ) or "(No body content available)"

        summary = (
            f"Email from {sender}, subject {subject}. "
            f"{spoken_preview}"
        )

        details = (
            f"FROM: {sender}\n"
            f"SUBJECT: {subject}\n"
            f"CATEGORY: "
            f"{chosen.get('category', 'general').upper()}\n\n"
            f"{body}"
        )

        return {
            "ok": True,
            "email": chosen,
            "summary": summary,
            "details_text": details,
        }


email_service = EmailService.get_instance()
