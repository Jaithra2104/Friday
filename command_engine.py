"""
command_engine.py — Natural language command understanding layer.

Separates:
  1. Wake/polite filler normalization
  2. Deterministic rule-based intent classification
  3. Entity extraction (application names, folders, URLs, queries, levels)
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Dict, List


@dataclass
class ParsedIntent:
    intent: str
    entities: Dict[str, Any] = field(default_factory=dict)
    raw_text: str = ""
    normalized_text: str = ""
    confidence: float = 1.0
    requires_confirmation: bool = False

    def to_dict(self) -> dict:
        return {
            "intent": self.intent,
            "entities": self.entities,
            "raw_text": self.raw_text,
            "normalized_text": self.normalized_text,
            "confidence": self.confidence,
            "requires_confirmation": self.requires_confirmation,
        }


_WAKE_PREFIXES = (
    r"^(?:hey|ok|okay|hi|hello)?\s*friday[\s,:\-]*",
)

_POLITE_WRAPPERS = (
    r"^(?:can you|could you|would you|will you|please|kindly)\s+",
    r"\s+(?:for me|please|right now|now)$",
)

_KNOWN_FOLDER_WORDS = (
    "downloads",
    "download",
    "documents",
    "document",
    "desktop",
    "pictures",
    "photos",
    "music",
    "videos",
)

_LAUNCH_PHRASES = (
    r"^(?:open|launch|start|run|bring up|pull up|fire up|load|show)\s+(.+)$",
    r"^i want to use\s+(.+)$",
    r"^i need to use\s+(.+)$",
    r"^let me use\s+(.+)$",
    r"^use\s+(.+)$",
)

_SWITCH_PHRASES = (
    r"^(?:switch to|focus on|focus|go to window|bring .+ to front|activate)\s+(.+)$",
)

_CLOSE_PHRASES = (
    r"^(?:close|quit|exit|terminate|kill)\s+(.+)$",
)

_DOMAIN_RE = re.compile(
    r"^(?:https?://)?([a-z0-9-]+(?:\.[a-z0-9-]+)+)(?:/[^\s]*)?$",
    re.I,
)

# Common speech-to-text mistranscriptions for applications, media, and system terms
TRANSCRIPTION_CORRECTIONS: tuple[tuple[re.Pattern, str], ...] = (
    # WhatsApp variants
    (re.compile(r"\b(?:what\s*sap|whats\s*app|wats\s*app|wat\s*sap|what's\s*app|whatapp|watap)\b", re.I), "whatsapp"),
    # Visual Studio Code variants
    (re.compile(r"\b(?:vs\s*code|v\s*s\s*code|visual\s*code|vis\s*code|vs\s*code\s*editor)\b", re.I), "visual studio code"),
    # YouTube variants
    (re.compile(r"\b(?:you\s*tube|u\s*tube|youtub|you\s*tub)\b", re.I), "youtube"),
    # Chrome browser variants
    (re.compile(r"\b(?:chrome\s*browser|google\s*chrome\s*browser|gchrome)\b", re.I), "google chrome"),
    # Notepad variants
    (re.compile(r"\b(?:note\s*pad|notepadd)\b", re.I), "notepad"),
    # Calculator variants
    (re.compile(r"\b(?:calc|calculate\s*app|calculator\s*app)\b", re.I), "calculator"),
    # WordPad variants
    (re.compile(r"\b(?:word\s*pad)\b", re.I), "wordpad"),
    # Microsoft Edge variants
    (re.compile(r"\b(?:edge\s*browser|ms\s*edge|microsoft\s*edge\s*browser)\b", re.I), "microsoft edge"),
    # File Explorer
    (re.compile(r"\b(?:files\s*explorer|windows\s*explorer)\b", re.I), "file explorer"),
    # Task Manager
    (re.compile(r"\b(?:task\s*mgr|taskmanager)\b", re.I), "task manager"),
    # Settings
    (re.compile(r"\b(?:windows\s*settings|pc\s*settings|system\s*settings)\b", re.I), "settings"),
    # Telegram
    (re.compile(r"\b(?:tele\s*gram)\b", re.I), "telegram"),
    # Spotify
    (re.compile(r"\b(?:spoti\s*fy|spot\s*fy|spoti\s*pie)\b", re.I), "spotify"),
)


def correct_transcription(text: str) -> str:
    """Correct common phonetic and acoustic speech recognition errors."""
    corrected = text
    for pat, repl in TRANSCRIPTION_CORRECTIONS:
        corrected = pat.sub(repl, corrected)
    return corrected


def normalize_command(raw_text: str) -> str:
    text = raw_text.strip()
    # Preserve case-insensitive matching while stripping punctuation tails
    lower = text.lower().strip(" .?!,")
    for pat in _WAKE_PREFIXES:
        lower = re.sub(pat, "", lower).strip(" .?!,")
    for pat in _POLITE_WRAPPERS:
        lower = re.sub(pat, "", lower).strip(" .?!,")
    lower = correct_transcription(lower)
    return re.sub(r"\s+", " ", lower).strip()


def _split_app_targets(target_text: str) -> List[str]:
    cleaned = re.sub(r"\b(app|application|program|software|please|for me)\b", " ", target_text, flags=re.I)
    parts = re.split(r"\s*(?:,|\band\b|\bthen\b)\s*", cleaned)
    return [re.sub(r"\s+", " ", p).strip(" .?!") for p in parts if p.strip(" .?!")]


def _looks_like_math(cmd: str) -> bool:
    has_digit = bool(re.search(r"\d", cmd))
    if not has_digit:
        return False
    return bool(
        re.search(r"(\d\s*[\+\-\*/\^]\s*\d|\b(plus|minus|times|multiplied by|divided by|to the power of)\b|\bx\b)", cmd)
    )


def parse_command(raw_text: str) -> ParsedIntent:
    """Parse raw voice or text input into a structured ParsedIntent."""
    raw = raw_text.strip()
    cmd = normalize_command(raw)

    if not cmd:
        return ParsedIntent(intent="NOOP", raw_text=raw, normalized_text=cmd)

    # ── Confirmation replies ────────────────────────────────────────────────
    if cmd in ("yes", "yeah", "yep", "confirm", "do it", "proceed", "yes please", "go ahead"):
        return ParsedIntent(intent="CONFIRM_YES", raw_text=raw, normalized_text=cmd)

    if cmd in ("no", "nope", "cancel", "abort", "stop", "never mind", "nevermind"):
        return ParsedIntent(intent="CONFIRM_NO", raw_text=raw, normalized_text=cmd)

    # ── Exit assistant (immediate, no confirmation required) ───────────────────
    _EXIT_FRIDAY_PHRASES = (
        "bye",
        "goodbye",
        "exit",
        "exit friday",
        "quit friday",
        "shutdown friday",
        "shut down friday",
        "close friday",
        "close the program",
        "close program",
        "close this program",
        "close the app",
        "close app",
        "close assistant",
        "close the assistant",
        "exit program",
        "exit the program",
        "quit program",
        "quit the program",
        "terminate friday",
        "shut down the program",
        "shutdown the program",
        "turn off friday",
        "stop friday",
    )
    if cmd in _EXIT_FRIDAY_PHRASES or any(
        cmd == f"friday {p}" or cmd == f"{p} friday" for p in ("close", "exit", "quit", "shutdown", "shut down", "terminate")
    ):
        return ParsedIntent(intent="EXIT", raw_text=raw, normalized_text=cmd, requires_confirmation=False)

    # ── Phone Link call actions ─────────────────────────────────────────────
    if any(k in cmd for k in ("pick up", "answer the call", "answer call", "yes pick", "pick the call")):
        return ParsedIntent(intent="CALL_ANSWER", raw_text=raw, normalized_text=cmd)

    if any(k in cmd for k in ("reject", "decline", "ignore the call", "no reject")):
        return ParsedIntent(intent="CALL_DECLINE", raw_text=raw, normalized_text=cmd)

    # ── Speaker Verification & Voice Enrollment ─────────────────────────────
    if any(k in cmd for k in ("enroll my voice", "set up my voice", "setup my voice", "register my voice", "learn my voice", "voice enrollment")):
        return ParsedIntent(intent="VOICE_ENROLL", raw_text=raw, normalized_text=cmd)

    if any(k in cmd for k in ("recalibrate voice", "recalibrate my voice", "reset voice profile", "re-enroll voice")):
        return ParsedIntent(intent="VOICE_RECALIBRATE", raw_text=raw, normalized_text=cmd)

    # ── UI mode controls ────────────────────────────────────────────────────
    if any(k in cmd for k in ("big screen", "full screen", "fullscreen", "maximize", "show me on screen", "large screen")):
        return ParsedIntent(intent="UI_FULLSCREEN", raw_text=raw, normalized_text=cmd)

    if any(k in cmd for k in ("minimize", "small screen", "close screen", "close fullscreen", "close the screen")):
        return ParsedIntent(intent="UI_MINIMIZE", raw_text=raw, normalized_text=cmd)

    if "compact mode" in cmd or "orb mode" in cmd:
        return ParsedIntent(intent="UI_COMPACT", raw_text=raw, normalized_text=cmd)

    # ── Destructive / session power controls ────────────────────────────────
    if re.search(r"\b(shutdown|shut down|turn off|power off)\b", cmd) and any(
        w in cmd for w in ("pc", "computer", "laptop", "system", "windows")
    ):
        return ParsedIntent(
            intent="POWER_ACTION",
            entities={"action": "shutdown"},
            raw_text=raw,
            normalized_text=cmd,
            requires_confirmation=True,
        )

    if re.search(r"\b(restart|reboot)\b", cmd) and any(
        w in cmd for w in ("pc", "computer", "laptop", "system", "windows")
    ):
        return ParsedIntent(
            intent="POWER_ACTION",
            entities={"action": "restart"},
            raw_text=raw,
            normalized_text=cmd,
            requires_confirmation=True,
        )

    if re.search(r"\bsleep\b", cmd) and any(w in cmd for w in ("pc", "computer", "laptop", "system")):
        return ParsedIntent(
            intent="POWER_ACTION",
            entities={"action": "sleep"},
            raw_text=raw,
            normalized_text=cmd,
            requires_confirmation=True,
        )

    if re.search(r"\block\b", cmd) and any(w in cmd for w in ("pc", "computer", "screen", "windows", "workstation")):
        return ParsedIntent(
            intent="POWER_ACTION",
            entities={"action": "lock"},
            raw_text=raw,
            normalized_text=cmd,
            requires_confirmation=False,
        )

    # ── Volume & Brightness ─────────────────────────────────────────────────
    if "unmute" in cmd:
        return ParsedIntent(intent="VOLUME_CONTROL", entities={"action": "unmute"}, raw_text=raw, normalized_text=cmd)

    if "mute" in cmd:
        return ParsedIntent(intent="VOLUME_CONTROL", entities={"action": "mute"}, raw_text=raw, normalized_text=cmd)

    if "volume" in cmd or "louder" in cmd or "quieter" in cmd:
        nums = re.findall(r"\b(\d{1,3})\b", cmd)
        if nums:
            return ParsedIntent(
                intent="VOLUME_CONTROL",
                entities={"level": max(0, min(100, int(nums[0])))},
                raw_text=raw,
                normalized_text=cmd,
            )
        if any(w in cmd for w in ("up", "increase", "raise", "higher", "louder")):
            return ParsedIntent(intent="VOLUME_CONTROL", entities={"action": "up"}, raw_text=raw, normalized_text=cmd)
        if any(w in cmd for w in ("down", "decrease", "lower", "quieter")):
            return ParsedIntent(intent="VOLUME_CONTROL", entities={"action": "down"}, raw_text=raw, normalized_text=cmd)

    if "brightness" in cmd:
        nums = re.findall(r"\b(\d{1,3})\b", cmd)
        if nums:
            return ParsedIntent(
                intent="BRIGHTNESS_CONTROL",
                entities={"level": max(5, min(100, int(nums[0])))},
                raw_text=raw,
                normalized_text=cmd,
            )
        if any(w in cmd for w in ("up", "increase", "raise", "brighter")):
            return ParsedIntent(intent="BRIGHTNESS_CONTROL", entities={"action": "up"}, raw_text=raw, normalized_text=cmd)
        if any(w in cmd for w in ("down", "decrease", "lower", "dim")):
            return ParsedIntent(intent="BRIGHTNESS_CONTROL", entities={"action": "down"}, raw_text=raw, normalized_text=cmd)

    # ── Settings pages (Wi-Fi / Bluetooth / Windows Settings) ───────────────
    if "wifi" in cmd or "wi-fi" in cmd:
        return ParsedIntent(intent="SYSTEM_SETTINGS", entities={"section": "wifi"}, raw_text=raw, normalized_text=cmd)

    if "bluetooth" in cmd:
        return ParsedIntent(intent="SYSTEM_SETTINGS", entities={"section": "bluetooth"}, raw_text=raw, normalized_text=cmd)

    if cmd in ("settings", "open settings", "windows settings", "open windows settings"):
        return ParsedIntent(intent="SYSTEM_SETTINGS", entities={"section": "settings"}, raw_text=raw, normalized_text=cmd)

    # ── Screenshot ──────────────────────────────────────────────────────────
    if "screenshot" in cmd or "screen shot" in cmd:
        return ParsedIntent(intent="SCREENSHOT", raw_text=raw, normalized_text=cmd)

    # ── YouTube & Web search ────────────────────────────────────────────────
    if "youtube" in cmd and any(w in cmd for w in ("play", "watch", "listen")):
        query = re.sub(r"\b(play|watch|listen to|on youtube|youtube)\b", " ", cmd).strip()
        return ParsedIntent(intent="YOUTUBE_PLAY", entities={"query": query}, raw_text=raw, normalized_text=cmd)

    if cmd in ("open youtube", "launch youtube", "youtube"):
        return ParsedIntent(intent="WEB_OPEN", entities={"url": "https://www.youtube.com", "label": "YouTube"}, raw_text=raw, normalized_text=cmd)

    m_search = re.match(r"^(?:search google for|google search|search for|search|look up)\s+(.+)$", cmd)
    if m_search:
        query = re.sub(r"\bon google\b$", "", m_search.group(1)).strip()
        return ParsedIntent(intent="WEB_SEARCH", entities={"query": query}, raw_text=raw, normalized_text=cmd)

    # ── File Analysis & Document AI ─────────────────────────────────────────
    if any(k in cmd for k in ("analyze this file", "analyze file", "analyse this file", "analyse file", "inspect file")):
        return ParsedIntent(intent="ANALYZE_FILE", raw_text=raw, normalized_text=cmd)

    if any(k in cmd for k in ("make a doc", "create a doc", "write a doc", "make a document", "create a document", "make a report", "write about")):
        topic = ""
        for sw in ("about", "on", "for", "regarding"):
            if f" {sw} " in f" {cmd} ":
                topic = cmd.split(sw, 1)[-1].strip()
                break
        if not topic:
            topic = re.sub(r"\b(make|create|write|a|doc|document|file|report|detailed|full)\b", "", cmd).strip()
        return ParsedIntent(intent="DOC_CREATE", entities={"topic": topic}, raw_text=raw, normalized_text=cmd)

    if cmd.startswith("append") or ("add" in cmd and "doc" in cmd):
        text_to_add = re.sub(r"^(?:append|add to the doc|add to doc)\s*", "", cmd).strip()
        return ParsedIntent(intent="DOC_APPEND", entities={"text": text_to_add}, raw_text=raw, normalized_text=cmd)

    # ── Reminders ───────────────────────────────────────────────────────────
    if "remind me" in cmd:
        return ParsedIntent(intent="REMINDER_ADD", entities={"raw": raw}, raw_text=raw, normalized_text=cmd)

    if any(k in cmd for k in ("list reminders", "list my reminders", "show reminders", "my reminders", "pending reminders")):
        return ParsedIntent(intent="REMINDER_LIST", raw_text=raw, normalized_text=cmd)

    m_del_rem = re.match(r"^(?:delete|remove|clear|cancel)\s+reminder(?:\s+(.+))?$", cmd)
    if m_del_rem:
        return ParsedIntent(
            intent="REMINDER_DELETE",
            entities={"query": (m_del_rem.group(1) or "").strip()},
            raw_text=raw,
            normalized_text=cmd,
        )

    # ── WhatsApp Message Checking, Opening & Replying ───────────────────────
    # Handle "send message to X on whatsapp saying Y" / "reply to X saying Y" / "reply like Y"
    _wa_reply_match = None
    _body_raw = re.sub(r"^(?:hey|ok|okay|hi|hello)?\s*friday[\s,:\-]*", "", raw, flags=re.I).strip()
    _body_raw = re.sub(r"^(?:can you|could you|would you|will you|please|kindly)\s+", "", _body_raw, flags=re.I).strip()
    _body_corr = correct_transcription(_body_raw)

    _pronoun_senders = {"him", "her", "them", "this", "that", "it", "the message", "this message", "that message", "unread", "chat", "the chat"}

    # 1) "reply to <sender> [on whatsapp] saying/like/with/that/: <msg>"
    _m_rep_to_msg = re.match(
        r"^(?:send\s+(?:a\s+)?)?(?:whatsapp\s+)?reply(?:\s+on\s+whatsapp)?\s+to\s+([a-z0-9\s._'-]{1,40}?)(?:\s+on\s+whatsapp)?\s+(?:like\s+this|saying|like|with|that|as|:)\s+(.+)$",
        _body_corr,
        re.I,
    )
    if _m_rep_to_msg:
        _snd = _m_rep_to_msg.group(1).strip(" .,:;-")
        if _snd.lower() in _pronoun_senders:
            _snd = ""
        return ParsedIntent(
            intent="WHATSAPP_REPLY",
            entities={"sender": _snd, "message": _m_rep_to_msg.group(2).strip()},
            raw_text=raw,
            normalized_text=cmd,
        )

    # 2) "send [a ]message to <sender> on whatsapp [saying|like] <msg>" or "message <sender> on whatsapp [saying|like] <msg>"
    _m_wa_send = re.match(
        r"^(?:send\s+(?:a\s+)?(?:whatsapp\s+)?message\s+to|message)\s+([a-z0-9\s._'-]{1,40}?)\s+on\s+whatsapp(?:\s+(?:like\s+this|saying|like|with|that|:))?\s+(.+)$",
        _body_corr,
        re.I,
    )
    if _m_wa_send:
        return ParsedIntent(
            intent="WHATSAPP_REPLY",
            entities={"sender": _m_wa_send.group(1).strip(" .,:;-"), "message": _m_wa_send.group(2).strip()},
            raw_text=raw,
            normalized_text=cmd,
        )

    # 3) "reply to <sender>" (without body yet -> prompts what to reply)
    _m_rep_to_only = re.match(
        r"^(?:send\s+(?:a\s+)?)?(?:whatsapp\s+)?reply(?:\s+on\s+whatsapp)?\s+to\s+([a-z0-9\s._'-]{1,40}?)(?:\s+on\s+whatsapp)?[.!?]?$",
        _body_corr,
        re.I,
    )
    if _m_rep_to_only:
        _snd = _m_rep_to_only.group(1).strip(" .,:;-")
        if _snd.lower() in _pronoun_senders:
            _snd = ""
        return ParsedIntent(
            intent="WHATSAPP_REPLY",
            entities={"sender": _snd, "message": ""},
            raw_text=raw,
            normalized_text=cmd,
        )

    # 4) "reply [on whatsapp] [like this|like|saying|with|that|as] <msg>"
    _m_rep_msg = re.match(
        r"^(?:send\s+(?:a\s+)?)?(?:whatsapp\s+)?reply(?:\s+on\s+whatsapp)?(?:\s+(?:like\s+this|saying|like|with|that|as|:))?\s+(.+)$",
        _body_corr,
        re.I,
    )
    if _m_rep_msg:
        _msg_txt = _m_rep_msg.group(1).strip()
        if _msg_txt.lower() not in ("whatsapp", "on whatsapp", "message", "the message"):
            return ParsedIntent(
                intent="WHATSAPP_REPLY",
                entities={"sender": "", "message": _msg_txt},
                raw_text=raw,
                normalized_text=cmd,
            )

    if cmd in ("reply", "reply message", "reply on whatsapp", "send a reply", "send reply", "reply to it", "reply to him", "reply to her"):
        return ParsedIntent(
            intent="WHATSAPP_REPLY",
            entities={"sender": "", "message": ""},
            raw_text=raw,
            normalized_text=cmd,
        )

    if (
        ("whatsapp" in cmd and any(k in cmd for k in ("message", "messages", "msg", "chat", "chats", "check", "any ", "new ", "unread", "who ")))
        or any(k in cmd for k in ("unread messages", "unread chats", "any unread message", "any unread chat", "check unread"))
    ) and not cmd.startswith("send "):
        if any(
            k in cmd
            for k in (
                "open the message",
                "open message",
                "open messages",
                "open chat",
                "open unread",
                "open the unread",
                "open next",
            )
        ):
            m_sender = re.search(r"(?:from|with)\s+([a-z0-9\s._-]+)$", cmd)
            sender = m_sender.group(1).strip() if m_sender else ""
            if sender in ("whatsapp", "unread", "unread chats"):
                sender = ""
            return ParsedIntent(
                intent="WHATSAPP_OPEN_MESSAGE",
                entities={"sender": sender, "next_unread": "next" in cmd},
                raw_text=raw,
                normalized_text=cmd,
            )
        if any(k in cmd for k in ("read ", "summarize ", "summarise ", "what did ")):
            m_sender = re.search(r"(?:from|with)\s+([a-z0-9\s._-]+)$", cmd)
            sender = m_sender.group(1).strip() if m_sender else ""
            if sender in ("whatsapp", "unread", "unread chats"):
                sender = ""
            return ParsedIntent(
                intent="WHATSAPP_READ_MESSAGE",
                entities={"sender": sender},
                raw_text=raw,
                normalized_text=cmd,
            )
        return ParsedIntent(intent="WHATSAPP_CHECK", entities={}, raw_text=raw, normalized_text=cmd)

    if any(
        cmd == p or cmd.startswith(p + " ")
        for p in (
            "open the message",
            "open message",
            "open the messages",
            "open messages",
            "open chat with",
            "open message from",
            "open unread",
            "open the unread",
            "open next message",
            "open next unread",
            "next unread",
            "next message",
        )
    ):
        m_sender = re.search(r"(?:from|with)\s+([a-z0-9\s._-]+)$", cmd)
        return ParsedIntent(
            intent="WHATSAPP_OPEN_MESSAGE",
            entities={"sender": m_sender.group(1).strip() if m_sender else "", "next_unread": "next" in cmd},
            raw_text=raw,
            normalized_text=cmd,
        )

    if any(
        cmd == p or cmd.startswith(p + " ")
        for p in (
            "read the message",
            "read message",
            "read the messages",
            "read whatsapp message",
            "read the whatsapp message",
            "read whatsapp",
            "summarize the message",
            "summarize message",
            "summarize this message",
            "summarize whatsapp",
            "what did he send",
            "what did she send",
            "what did they send",
            "what did he say",
            "what did she say",
            "what did they say",
            "what is the message",
            "whats the message",
            "what's the message",
        )
    ):
        m_sender = re.search(r"(?:from|with)\s+([a-z0-9\s._-]+)$", cmd)
        return ParsedIntent(
            intent="WHATSAPP_READ_MESSAGE",
            entities={"sender": m_sender.group(1).strip() if m_sender else ""},
            raw_text=raw,
            normalized_text=cmd,
        )

    # ── Email Checking & Reading ────────────────────────────────────────────
    if any(
        k in cmd
        for k in (
            "check my email",
            "check email",
            "check emails",
            "check my emails",
            "any new email",
            "any new emails",
            "new emails",
            "check inbox",
            "check my inbox",
            "email updates",
            "placement email",
            "placement emails",
            "internship email",
            "internship emails",
        )
    ):
        cat = "placement" if ("placement" in cmd or "internship" in cmd) else "all"
        unread = "unread" in cmd or "new" in cmd
        return ParsedIntent(
            intent="EMAIL_CHECK",
            entities={"unread_only": unread, "category": cat, "limit": 5},
            raw_text=raw,
            normalized_text=cmd,
        )

    if any(
        k in cmd
        for k in (
            "read my latest email",
            "read latest email",
            "read the email",
            "read that email",
            "read my email",
            "read the placement email",
            "what does that email say",
            "what does the email say",
        )
    ):
        q = "placement" if "placement" in cmd else ""
        return ParsedIntent(
            intent="EMAIL_READ",
            entities={"query": q, "index": 0},
            raw_text=raw,
            normalized_text=cmd,
        )

    # ── Mobile Send ─────────────────────────────────────────────────────────
    if any(k in cmd for k in ("send to my mobile", "send to my phone", "send this to mobile", "send to telegram", "send by email", "send this", "send it to my phone", "send it to mobile")):
        return ParsedIntent(intent="MOBILE_SEND", entities={"kind": "file", "raw": cmd}, raw_text=raw, normalized_text=cmd)

    if cmd.startswith(("send message", "send text")):
        msg = re.sub(r"^(?:send message|send text)\s*", "", cmd).strip()
        return ParsedIntent(intent="MOBILE_SEND", entities={"kind": "text", "text": msg}, raw_text=raw, normalized_text=cmd)

    # ── Recent Docs / File Search / Folder Open ─────────────────────────────
    if any(k in cmd for k in ("open recent", "recent doc", "recent file", "recently opened")):
        return ParsedIntent(intent="RECENT_DOCS", raw_text=raw, normalized_text=cmd)

    m_find = re.match(r"^(?:find|search for|locate)\s+(?:file|document)?\s*(.+)$", cmd)
    if m_find and ("file" in cmd or "document" in cmd):
        return ParsedIntent(intent="SEARCH_FILE", entities={"query": m_find.group(1).strip()}, raw_text=raw, normalized_text=cmd)

    if ("folder" in cmd or "directory" in cmd) or any(
        cmd in (f"open {f}", f"open my {f}", f"go to {f}", f"show {f}") for f in _KNOWN_FOLDER_WORDS
    ):
        target = re.sub(r"^(?:open|show|go to)\s+(?:my|the)?\s*", "", cmd)
        target = re.sub(r"\b(folder|directory)\b", "", target).strip()
        if target:
            return ParsedIntent(intent="OPEN_FOLDER", entities={"folder": target}, raw_text=raw, normalized_text=cmd)

    # ── Window Switching & Closing ──────────────────────────────────────────
    for pat in _SWITCH_PHRASES:
        m = re.match(pat, cmd)
        if m:
            target = m.group(1).replace("to front", "").strip()
            return ParsedIntent(intent="SWITCH_WINDOW", entities={"target": target}, raw_text=raw, normalized_text=cmd)

    for pat in _CLOSE_PHRASES:
        m = re.match(pat, cmd)
        if m:
            target = m.group(1).strip()
            # If target refers to Friday or the program itself, route to immediate EXIT without confirmation
            if target in ("friday", "the program", "program", "this program", "the app", "app", "assistant", "the assistant", "friday assistant"):
                return ParsedIntent(intent="EXIT", raw_text=raw, normalized_text=cmd, requires_confirmation=False)
            if target and target not in ("screen", "fullscreen"):
                return ParsedIntent(
                    intent="CLOSE_APP",
                    entities={"target": target},
                    raw_text=raw,
                    normalized_text=cmd,
                    requires_confirmation=False,
                )

    # ── Web URL or Application Launching ────────────────────────────────────
    for pat in _LAUNCH_PHRASES:
        m = re.match(pat, cmd)
        if m:
            target_str = m.group(1).strip()
            # Check explicit URL/domain (e.g. "open github.com", "open https://example.com")
            dom = _DOMAIN_RE.match(target_str)
            if dom and not target_str.lower().endswith(".exe"):
                url = target_str if target_str.startswith(("http://", "https://")) else f"https://{target_str}"
                return ParsedIntent(
                    intent="WEB_OPEN",
                    entities={"url": url, "label": dom.group(1)},
                    raw_text=raw,
                    normalized_text=cmd,
                )

            # Check if it's a file extension (e.g. "open report.pdf")
            if re.search(r"\.(pdf|docx?|xlsx?|csv|txt|md|png|jpe?g)$", target_str, re.I):
                return ParsedIntent(intent="OPEN_FILE", entities={"query": target_str}, raw_text=raw, normalized_text=cmd)

            apps = _split_app_targets(target_str)
            if apps:
                return ParsedIntent(intent="OPEN_APPS", entities={"apps": apps}, raw_text=raw, normalized_text=cmd)

    # ── Math / Time / Date / Weather / News ─────────────────────────────────
    if _looks_like_math(cmd):
        return ParsedIntent(intent="MATH", entities={"expression": raw}, raw_text=raw, normalized_text=cmd)

    if re.search(r"\btime\b", cmd) and "youtube" not in cmd and "reminder" not in cmd:
        return ParsedIntent(intent="TIME", raw_text=raw, normalized_text=cmd)

    if re.search(r"\bdate\b", cmd) and "update" not in cmd:
        return ParsedIntent(intent="DATE", raw_text=raw, normalized_text=cmd)

    if "weather" in cmd:
        city = cmd.split(" in ")[-1].strip() if " in " in cmd else ""
        return ParsedIntent(intent="WEATHER", entities={"city": city}, raw_text=raw, normalized_text=cmd)

    if "news" in cmd:
        topic = "sports" if "sports" in cmd else "technology" if "tech" in cmd else "general"
        return ParsedIntent(intent="NEWS", entities={"topic": topic}, raw_text=raw, normalized_text=cmd)

    # ── Default: AI Brain ───────────────────────────────────────────────────
    return ParsedIntent(intent="AI_CHAT", entities={"message": raw}, raw_text=raw, normalized_text=cmd, confidence=0.8)
