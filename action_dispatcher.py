"""
action_dispatcher.py — Allowlisted safe action router, confirmation manager, AI brain, and audit logger.

Routes `ParsedIntent` objects strictly through allowlisted Python handlers.
Never executes arbitrary user/voice strings in a shell.
"""

from __future__ import annotations

import ast
import datetime
import json
import logging
import operator
import os
import re
import threading
import time
import webbrowser
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional
from urllib.parse import quote_plus

import requests
import wikipedia

import app_launcher
import doc_handler
import file_analyzer
import file_manager
import message_summarizer
import mobile_sender
import notification_watcher
import pc_control
import reminder_store
import system_control
import whatsapp_automation
from command_engine import ParsedIntent, parse_command
from conversation_manager import context as conv_context
from email_integration import email_service
from gemini_brain import brain as gemini_brain
from memory_manager import memory

BASE_DIR = Path(__file__).resolve().parent
PREFS_FILE = BASE_DIR / "chira_preferences.json"
LOG_FILE = BASE_DIR / "friday_actions.log"

# Audit logger (never logs API keys or passwords)
_logger = logging.getLogger("friday.actions")
if not _logger.handlers:
    _logger.setLevel(logging.INFO)
    try:
        fh = logging.FileHandler(LOG_FILE, encoding="utf-8")
        fh.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(message)s"))
        _logger.addHandler(fh)
    except Exception:
        pass

GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/models/gemini-flash-latest:generateContent"
GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
GROQ_MODEL = "llama3-8b-8192"

FRIDAY_SYSTEM_PROMPT = (
    "You are Friday, a witty and highly intelligent AI assistant inspired by Iron Man's F.R.I.D.A.Y. "
    "You speak concisely and naturally like a real voice assistant, not a chatbot. "
    "Keep responses short (1-3 sentences max) unless the user explicitly asks for detail or a document. "
    "Address the user as 'sir'. Be helpful, smart, and occasionally add dry humour."
)

DOC_SYSTEM_PROMPT = (
    "You are Friday, an AI assistant. Generate comprehensive, well-structured document content. "
    "Use markdown: # for main title, ## for sections, ### for subsections, - for bullets. "
    "Be thorough and informative. Include introduction, main sections, and conclusion."
)

REALTIME_KEYWORDS = (
    "today", "now", "latest", "current", "live", "recently", "just",
    "score", "result", "winner", "match", "final", "ipl", "cricket",
    "news", "happened", "who won", "standings", "2025", "2026",
    "weather", "stock", "price", "update", "election", "release",
    "trending", "launched", "announced",
)


def load_preferences() -> dict:
    try:
        if PREFS_FILE.exists():
            return json.loads(PREFS_FILE.read_text(encoding="utf-8"))
    except Exception:
        pass
    return {}


def _get_secret(prefs: dict, pref_key: str, env_key: str, placeholder_prefix: str = "YOUR_") -> str:
    val = os.environ.get(env_key) or prefs.get(pref_key, "")
    val = str(val).strip()
    if not val or val.startswith(placeholder_prefix):
        return ""
    return val


# ── Safe AST Math Evaluator (no eval) ────────────────────────────────────────

_BIN_OPS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
}

_UNARY_OPS = {
    ast.UAdd: operator.pos,
    ast.USub: operator.neg,
}


def _eval_ast_node(node: ast.AST) -> float:
    if isinstance(node, ast.Expression):
        return _eval_ast_node(node.body)
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
        return float(node.value)
    if isinstance(node, ast.UnaryOp) and type(node.op) in _UNARY_OPS:
        return _UNARY_OPS[type(node.op)](_eval_ast_node(node.operand))
    if isinstance(node, ast.BinOp) and type(node.op) in _BIN_OPS:
        left = _eval_ast_node(node.left)
        right = _eval_ast_node(node.right)
        if isinstance(node.op, ast.Pow) and (abs(right) > 100 or abs(left) > 1e6):
            raise ValueError("Exponent too large")
        return _BIN_OPS[type(node.op)](left, right)
    raise ValueError("Unsupported expression")


def _limit_sentences(text: str, max_sentences: int = 3) -> str:
    """Clamp responses strictly to max_sentences (2-3 sentences max)."""
    if not text:
        return ""
    # Split on sentence terminals while keeping punctuation
    parts = re.split(r"(?<=[.!?])\s+", text.strip())
    if len(parts) <= max_sentences:
        return text.strip()
    return " ".join(parts[:max_sentences]).strip()


def safe_eval_math(raw_expression: str) -> Optional[str]:
    expr = raw_expression.lower()
    expr = expr.replace("divided by", "/").replace("multiplied by", "*").replace("times", "*")
    expr = expr.replace("plus", "+").replace("minus", "-").replace("to the power of", "**").replace("^", "**")
    expr = re.sub(r"(?<=\d)\s*x\s*(?=\d)", "*", expr)
    expr = re.sub(r"\bx\b", "*", expr)
    expr = re.sub(r"[^0-9\+\-\*/\(\)\.\s%]", "", expr).strip()
    if not expr or not re.search(r"\d", expr):
        return None
    try:
        tree = ast.parse(expr, mode="eval")
        val = _eval_ast_node(tree)
        if val.is_integer():
            return f"The answer is {int(val)}."
        return f"The answer is {round(val, 4)}."
    except ZeroDivisionError:
        return "You can't divide by zero, sir."
    except Exception:
        return None


@dataclass
class DispatchResult:
    ok: bool
    intent: str
    action_label: str
    reply: str
    speak_text: str = ""
    provider: str = "system"
    show_fullscreen: bool = False
    fullscreen_title: str = ""
    fullscreen_content: str = ""
    confirmation_required: bool = False
    pending_action: Optional[dict] = None
    data: Dict[str, Any] = None

    def __post_init__(self):
        if self.data is None:
            self.data = {}
        if not self.speak_text:
            self.speak_text = self.reply

    def to_dict(self) -> dict:
        return asdict(self)


class ActionDispatcher:
    """Allowlisted command dispatcher with confirmation gate, AI brain, and live callbacks."""

    def __init__(self, event_callback: Optional[Callable[[dict], None]] = None) -> None:
        self._event_cb = event_callback
        self._lock = threading.Lock()
        self._history: List[dict] = []
        self._max_history = 10
        self._last_created_doc: Optional[str] = None
        self._last_screenshot: Optional[str] = None
        self._pending_confirmation: Optional[dict] = None
        self._pending_whatsapp_open: Optional[dict] = None
        self._pending_whatsapp_reply: Optional[dict] = None
        self._unread_whatsapp_queue: List[str] = []
        self._unread_whatsapp_idx: int = 0
        self._prompt_file_picker_cb: Optional[Callable[[], Optional[str]]] = None
        self._exit_cb: Optional[Callable[[], None]] = None
        self._ui_mode_cb: Optional[Callable[[str], None]] = None
        self._fullscreen_cb: Optional[Callable[[str, str], None]] = None
        self._voice_enroll_cb: Optional[Callable[[], None]] = None
        self._voice_recalibrate_cb: Optional[Callable[[], None]] = None
        self._youtube_driver = None

    def set_event_callback(self, cb: Optional[Callable[[dict], None]]) -> None:
        self._event_cb = cb

    def set_hooks(
        self,
        file_picker_cb: Optional[Callable[[], Optional[str]]] = None,
        exit_cb: Optional[Callable[[], None]] = None,
        ui_mode_cb: Optional[Callable[[str], None]] = None,
        fullscreen_cb: Optional[Callable[[str, str], None]] = None,
        voice_enroll_cb: Optional[Callable[[], None]] = None,
        voice_recalibrate_cb: Optional[Callable[[], None]] = None,
    ) -> None:
        self._prompt_file_picker_cb = file_picker_cb
        self._exit_cb = exit_cb
        self._ui_mode_cb = ui_mode_cb
        self._fullscreen_cb = fullscreen_cb
        self._voice_enroll_cb = voice_enroll_cb
        self._voice_recalibrate_cb = voice_recalibrate_cb

    def _emit(self, event: dict) -> None:
        if self._event_cb:
            try:
                self._event_cb(event)
            except Exception:
                pass

    def _emit_stage(self, state: str, status: str, **extra: Any) -> None:
        self._emit({"type": "state", "state": state})
        self._emit({"type": "status", "text": status})
        if extra:
            self._emit({"type": "executionStage", "state": state, "status": status, **extra})

    # ── AI & Search ─────────────────────────────────────────────────────────

    def _fetch_web_context(self, query: str) -> Optional[str]:
        try:
            url = f"https://api.duckduckgo.com/?q={quote_plus(query)}&format=json&no_html=1&skip_disambig=1"
            resp = requests.get(url, timeout=8, headers={"User-Agent": "FridayAssistant/2.0"})
            data = resp.json()
            snippets = []
            if data.get("AbstractText"):
                snippets.append(data["AbstractText"])
            for item in data.get("RelatedTopics", [])[:4]:
                if isinstance(item, dict) and item.get("Text"):
                    snippets.append(item["Text"])
            if snippets:
                return " | ".join(snippets[:4])

            nr = requests.get(
                f"https://html.duckduckgo.com/html/?q={quote_plus(query)}",
                timeout=8,
                headers={"User-Agent": "Mozilla/5.0"},
            )
            hits = re.findall(r'class="result__snippet"[^>]*>(.*?)</a>', nr.text)
            if hits:
                return " | ".join(re.sub(r"<.*?>", "", h).strip() for h in hits[:3])
        except Exception as e:
            _logger.warning("DuckDuckGo search error: %s", e)
        return None

    def _ask_gemini(
        self,
        message: str,
        system_prompt: Optional[str] = None,
        include_memory: bool = True,
    ) -> Optional[str]:
        # 1. Try modern official GeminiBrain with model fallback
        if gemini_brain.is_available():
            ans = gemini_brain.ask_question(
                message,
                system_prompt or FRIDAY_SYSTEM_PROMPT,
                include_memory=include_memory,
            )
            if ans:
                return ans

        # 2. Legacy REST fallback
        prefs = load_preferences()
        api_key = _get_secret(prefs, "gemini_api_key", "GEMINI_API_KEY")
        if not api_key:
            return None
        try:
            contents = []
            for turn in self._history[-self._max_history :]:
                contents.append({"role": turn["role"], "parts": [{"text": turn["text"]}]})
            contents.append({"role": "user", "parts": [{"text": message}]})

            payload = {
                "system_instruction": {"parts": [{"text": system_prompt or FRIDAY_SYSTEM_PROMPT}]},
                "contents": contents,
            }
            resp = requests.post(
                GEMINI_URL,
                headers={"x-goog-api-key": api_key, "Content-Type": "application/json"},
                json=payload,
                timeout=20,
            )
            resp.raise_for_status()
            parts = resp.json()["candidates"][0]["content"]["parts"]
            return " ".join(p.get("text", "") for p in parts).strip()
        except Exception as e:
            _logger.warning("Gemini request failed: %s", e)
            return None

    def _ask_groq(self, message: str, system_prompt: Optional[str] = None) -> Optional[str]:
        prefs = load_preferences()
        api_key = _get_secret(prefs, "groq_api_key", "GROQ_API_KEY")
        if not api_key:
            return None
        try:
            messages = [{"role": "system", "content": system_prompt or FRIDAY_SYSTEM_PROMPT}]
            for turn in self._history[-self._max_history :]:
                role = "assistant" if turn["role"] == "model" else turn["role"]
                messages.append({"role": role, "content": turn["text"]})
            messages.append({"role": "user", "content": message})

            resp = requests.post(
                GROQ_URL,
                json={"model": GROQ_MODEL, "messages": messages, "max_tokens": 1000, "temperature": 0.7},
                headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
                timeout=15,
            )
            resp.raise_for_status()
            return resp.json()["choices"][0]["message"]["content"].strip()
        except Exception as e:
            _logger.warning("Groq request failed: %s", e)
            return None

    def ask_ai(self, message: str, system_prompt: Optional[str] = None, for_doc: bool = False) -> tuple[str, str]:
        enriched = message
        if not for_doc and any(kw in message.lower() for kw in REALTIME_KEYWORDS):
            self._emit({"type": "status", "text": "Searching live web context..."})
            ctx = self._fetch_web_context(message)
            if ctx:
                enriched = (
                    f"[LIVE WEB DATA]: {ctx}\n\n"
                    f"User question: {message}\n"
                    f"Answer concisely using the data above."
                )

        sp = DOC_SYSTEM_PROMPT if for_doc else (system_prompt or FRIDAY_SYSTEM_PROMPT)
        provider = "gemini-2.0-flash"
        reply = self._ask_gemini(enriched, sp, include_memory=not for_doc)
        if not reply:
            provider = "groq-llama3"
            reply = self._ask_groq(enriched, sp)
        if not reply and not for_doc:
            mems = memory.retrieve_relevant_memories(message, limit=2)
            conv_hits = memory.search_conversations(message, limit=2, exclude_recent=0)
            if mems:
                provider = "memory"
                reply = f"From your saved memory, sir: {mems[0].get('content', '')}"
            elif conv_hits:
                provider = "memory"
                reply = f"Earlier you mentioned: \"{conv_hits[-1].get('user_text', '')}\""
        if not reply:
            provider = "wikipedia"
            try:
                reply = wikipedia.summary(message, sentences=2)
            except Exception:
                provider = "system"
                reply = "I couldn't reach external AI services or find a summary, sir. Check your API keys in chira_preferences.json."

        with self._lock:
            self._history.append({"role": "user", "text": message})
            self._history.append({"role": "model", "text": reply})
            if len(self._history) > self._max_history * 2:
                self._history = self._history[-self._max_history * 2 :]
        return reply, provider

    def get_last_reply(self) -> str:
        for turn in reversed(self._history):
            if turn.get("role") == "model":
                return turn["text"]
        if conv_context.turns:
            return conv_context.turns[-1].assistant_reply
        return "Friday is ready, sir."

    # ── Reminder Parsing ────────────────────────────────────────────────────

    def _parse_reminder_target(self, raw: str) -> tuple[str, Optional[datetime.datetime]]:
        cleaned = re.sub(r"^(?:hey\s+)?(?:friday[\s,]*)?", "", raw.strip(), flags=re.I)
        m_in = re.search(r"remind me to\s+(.+?)\s+in\s+(\d+)\s*(min|minute|minutes|hr|hour|hours)", cleaned, re.I)
        if m_in:
            task = m_in.group(1).strip()
            qty = int(m_in.group(2))
            unit = m_in.group(3).lower()
            delta = datetime.timedelta(hours=qty) if unit.startswith(("hr", "hour")) else datetime.timedelta(minutes=qty)
            return task, datetime.datetime.now() + delta

        m_at = re.search(r"remind me to\s+(.+?)\s+at\s+(\d{1,2}(?::\d{2})?\s*(?:am|pm)?)", cleaned, re.I)
        if m_at:
            task = m_at.group(1).strip()
            tstr = m_at.group(2).strip().upper()
            now = datetime.datetime.now()
            for fmt in ("%I:%M %p", "%I %p", "%H:%M"):
                try:
                    parsed_t = datetime.datetime.strptime(tstr, fmt).time()
                    dt = datetime.datetime.combine(now.date(), parsed_t)
                    if dt <= now:
                        dt += datetime.timedelta(days=1)
                    return task, dt
                except ValueError:
                    continue
        return "", None

    # ── Main Dispatch Entry ─────────────────────────────────────────────────

    def set_pending_whatsapp(self, sender: str) -> None:
        self._pending_whatsapp_open = {"sender": sender, "ts": time.time()}
        conv_context.last_whatsapp_sender = sender
        conv_context.pending_whatsapp_prompt = True

    def dispatch_text(self, raw_text: str) -> DispatchResult:
        self._emit_stage("thinking", f"Understanding: {raw_text}")

        # Handle follow-up message text when FRIDAY asked "What should I reply, sir?"
        parsed = None
        if self._pending_whatsapp_reply:
            if time.time() - self._pending_whatsapp_reply.get("ts", 0) <= 90.0:
                cleaned_rep = re.sub(r"^(?:hey|ok|okay|hi|hello)?\s*friday[\s,:\-]*", "", raw_text.strip(), flags=re.I).strip()
                low_rep = cleaned_rep.lower().strip(" .!?")
                if low_rep in ("close friday", "exit friday", "quit friday", "shutdown friday", "shut down friday"):
                    self._pending_whatsapp_reply = None
                elif low_rep in ("no", "nope", "cancel", "stop", "abort", "never mind", "nevermind"):
                    self._pending_whatsapp_reply = None
                    return DispatchResult(
                        ok=True,
                        intent="CONFIRM_NO",
                        action_label="WhatsApp reply cancelled",
                        reply="Cancelled the WhatsApp reply, sir.",
                    )
                elif cleaned_rep:
                    # Strip optional "reply like/saying ..." prefix if user repeated it
                    msg_body = re.sub(
                        r"^(?:reply(?:\s+(?:like\s+this|saying|like|with|that|as))?\s+)",
                        "",
                        cleaned_rep,
                        flags=re.I,
                    ).strip() or cleaned_rep
                    pending_sender = str(self._pending_whatsapp_reply.get("sender", "")).strip()
                    self._pending_whatsapp_reply = None
                    parsed = ParsedIntent(
                        intent="WHATSAPP_REPLY",
                        entities={"sender": pending_sender, "message": msg_body},
                        raw_text=raw_text,
                        normalized_text=cleaned_rep.lower(),
                    )
            else:
                self._pending_whatsapp_reply = None

        # Handle quick follow-up replies to "Should I open the WhatsApp message?"
        if parsed is None and self._pending_whatsapp_open:
            if time.time() - self._pending_whatsapp_open.get("ts", 0) <= 90.0:
                cleaned = re.sub(r"^(?:hey|ok|okay|hi|hello)?\s*friday[\s,:\-]*", "", raw_text.strip().lower()).strip(" .!?")
                if cleaned in (
                    "open", "open it", "open the message", "open message",
                    "open messages", "open the messages", "open chat", "open whatsapp",
                    "open unread", "open the unread", "open unread chats",
                    "yes", "yeah", "sure", "ok", "okay", "please", "do it", "yes open", "yes please",
                ):
                    parsed = ParsedIntent(
                        intent="WHATSAPP_OPEN_MESSAGE",
                        entities={"sender": self._pending_whatsapp_open.get("sender", "")},
                        raw_text=raw_text,
                        normalized_text=cleaned,
                    )
                elif cleaned in ("next", "open next", "next unread", "open next unread", "next message", "open next message"):
                    parsed = ParsedIntent(
                        intent="WHATSAPP_OPEN_MESSAGE",
                        entities={"sender": "", "next_unread": True},
                        raw_text=raw_text,
                        normalized_text=cleaned,
                    )
                elif cleaned in ("no", "nope", "cancel", "skip", "leave it", "don't", "no thanks", "not now"):
                    self._pending_whatsapp_open = None
                    conv_context.pending_whatsapp_prompt = False
                    return DispatchResult(
                        ok=True,
                        intent="CONFIRM_NO",
                        action_label="WhatsApp open skipped",
                        reply="Okay, I won't open the message, sir.",
                    )
            else:
                self._pending_whatsapp_open = None
                conv_context.pending_whatsapp_prompt = False

        if parsed is None:
            # Fast-path unambiguous WhatsApp & Exit commands cleanly without LLM/Supabase round-trip delay
            rule_parsed = parse_command(raw_text)
            if rule_parsed.intent in (
                "WHATSAPP_CHECK",
                "WHATSAPP_OPEN_MESSAGE",
                "WHATSAPP_READ_MESSAGE",
                "WHATSAPP_REPLY",
                "EXIT",
            ):
                parsed = rule_parsed
            else:
                parsed = gemini_brain.understand_command(raw_text)
        self._emit(
            {
                "type": "intentDetected",
                "command": raw_text,
                "intent": parsed.intent,
                "entities": parsed.entities,
            }
        )
        result = self.dispatch_intent(parsed)
        _logger.info("intent=%s ok=%s action=%s reply=%s", parsed.intent, result.ok, result.action_label, result.reply)

        # Persist meaningful completed interactions cleanly without duplicates
        if parsed.intent not in ("NOOP", "CONFIRM_YES", "CONFIRM_NO", "EXIT") and result.reply.strip():
            conv_context.record_turn(
                user_text=raw_text,
                assistant_reply=result.reply,
                intent=parsed.intent,
                entities=parsed.entities,
            )
            memory.log_conversation_turn(
                user_text=raw_text,
                assistant_reply=result.reply,
                intent=parsed.intent,
                entities=parsed.entities,
            )
            self._maybe_extract_persistent_fact(raw_text, parsed.intent)

        memory.log_action(
            action_type=parsed.intent,
            action_label=result.action_label,
            target=str(parsed.entities.get("target") or parsed.entities.get("apps") or ""),
            ok=result.ok,
            details=result.data or {},
        )
        return result

    def _maybe_extract_persistent_fact(self, raw_text: str, intent: str) -> None:
        """Index high-signal declarative project/preference statements shared in normal chat."""
        if intent != "AI_CHAT":
            return
        t = raw_text.strip()
        tl = t.lower()
        if t.endswith("?") or re.match(r"^(?:what|which|who|where|when|why|how|can|could|would|do|did|is|are)\b", tl):
            return
        fact_markers = (
            "i am building", "i'm building", "i am developing", "i'm developing",
            "i am working on", "i'm working on", "my project", "we are using",
            "we use ", "i prefer ", "my favorite ", "called ", "named ",
        )
        if any(m in tl for m in fact_markers):
            memory.save_memory(t, category="project", importance=4, source="conversation", persistent=True)

    def dispatch_intent(self, parsed: ParsedIntent, confirmed_override: bool = False) -> DispatchResult:
        intent = parsed.intent

        # Handle pending confirmation replies
        if intent == "CONFIRM_YES" and self._pending_confirmation:
            pending = self._pending_confirmation
            if time.time() - pending["ts"] <= 30.0:
                self._pending_confirmation = None
                return self.dispatch_intent(pending["parsed"], confirmed_override=True)
            self._pending_confirmation = None
            return DispatchResult(ok=False, intent="CONFIRM_YES", action_label="Confirmation expired", reply="Confirmation window expired, sir. Please repeat the command.")

        if intent == "CONFIRM_NO" and self._pending_confirmation:
            label = self._pending_confirmation["label"]
            self._pending_confirmation = None
            return DispatchResult(ok=True, intent="CONFIRM_NO", action_label="Cancelled", reply=f"Cancelled {label}, sir.")

        # Gate disruptive actions behind confirmation
        if parsed.requires_confirmation and not confirmed_override:
            label = (
                f"close {parsed.entities.get('target', '')}"
                if intent == "CLOSE_APP"
                else f"{parsed.entities.get('action', '')} PC"
            )
            self._pending_confirmation = {"parsed": parsed, "label": label, "ts": time.time()}
            self._emit_stage("alert", f"Confirmation required: {label}")
            return DispatchResult(
                ok=False,
                intent=intent,
                action_label=f"Confirm {label}",
                reply=f"Please confirm: say yes or confirm to {label}, sir.",
                confirmation_required=True,
                pending_action={"intent": intent, "entities": parsed.entities, "label": label},
            )

        handlers: Dict[str, Callable[[ParsedIntent, bool], DispatchResult]] = {
            "NOOP": lambda p, _: DispatchResult(ok=True, intent="NOOP", action_label="No input", reply=""),
            "CONFIRM_YES": lambda p, _: DispatchResult(ok=True, intent="CONFIRM_YES", action_label="No pending confirmation", reply="Nothing pending confirmation, sir."),
            "CONFIRM_NO": lambda p, _: DispatchResult(ok=True, intent="CONFIRM_NO", action_label="No pending confirmation", reply="Nothing to cancel, sir."),
            "OPEN_APPS": self._handle_open_apps,
            "SWITCH_WINDOW": self._handle_switch_window,
            "CLOSE_APP": self._handle_close_app,
            "OPEN_FOLDER": self._handle_open_folder,
            "OPEN_FILE": self._handle_open_file,
            "SEARCH_FILE": self._handle_search_file,
            "RECENT_DOCS": self._handle_recent_docs,
            "ANALYZE_FILE": self._handle_analyze_file,
            "WEB_OPEN": self._handle_web_open,
            "WEB_SEARCH": self._handle_web_search,
            "YOUTUBE_PLAY": self._handle_youtube_play,
            "VOLUME_CONTROL": self._handle_volume,
            "BRIGHTNESS_CONTROL": self._handle_brightness,
            "SYSTEM_SETTINGS": self._handle_settings,
            "SCREENSHOT": self._handle_screenshot,
            "POWER_ACTION": self._handle_power,
            "REMINDER_ADD": self._handle_reminder_add,
            "REMINDER_LIST": self._handle_reminder_list,
            "REMINDER_DELETE": self._handle_reminder_delete,
            "DOC_CREATE": self._handle_doc_create,
            "DOC_APPEND": self._handle_doc_append,
            "MOBILE_SEND": self._handle_mobile_send,
            "CALL_ANSWER": self._handle_call_answer,
            "CALL_DECLINE": self._handle_call_decline,
            "VOICE_ENROLL": self._handle_voice_enroll,
            "VOICE_RECALIBRATE": self._handle_voice_recalibrate,
            "UI_FULLSCREEN": self._handle_ui_fullscreen,
            "UI_MINIMIZE": self._handle_ui_minimize,
            "UI_COMPACT": self._handle_ui_compact,
            "TIME": self._handle_time,
            "DATE": self._handle_date,
            "WEATHER": self._handle_weather,
            "NEWS": self._handle_news,
            "MATH": self._handle_math,
            "EXIT": self._handle_exit,
            "EMAIL_CHECK": self._handle_email_check,
            "EMAIL_READ": self._handle_email_read,
            "WHATSAPP_CHECK": self._handle_whatsapp_check,
            "WHATSAPP_OPEN_MESSAGE": self._handle_whatsapp_open_message,
            "WHATSAPP_READ_MESSAGE": self._handle_whatsapp_read_message,
            "WHATSAPP_REPLY": self._handle_whatsapp_reply,
            "SAVE_MEMORY": self._handle_save_memory,
            "MEMORY_DELETE": self._handle_memory_delete,
            "CLARIFICATION_REQUIRED": self._handle_clarification,
            "AI_CHAT": self._handle_ai_chat,
        }

        handler = handlers.get(intent, self._handle_ai_chat)
        try:
            return handler(parsed, confirmed_override)
        except Exception as e:
            _logger.exception("Unhandled error in %s", intent)
            self._emit_stage("alert", f"Error executing {intent}: {e}")
            return DispatchResult(
                ok=False,
                intent=intent,
                action_label=f"Error ({intent})",
                reply=f"Sorry sir, something went wrong while executing {intent}: {e}",
            )

    # ── Allowlisted Handlers ────────────────────────────────────────────────

    def _handle_open_apps(self, parsed: ParsedIntent, _: bool) -> DispatchResult:
        apps: List[str] = parsed.entities.get("apps", [])
        if not apps:
            return DispatchResult(ok=False, intent="OPEN_APPS", action_label="Launch app", reply="Which application should I open, sir?")

        self._emit_stage("thinking", f"Launching {', '.join(apps)}...", phase="EXECUTING")
        launched: List[str] = []
        failed: List[str] = []
        details: List[dict] = []

        for app_query in apps:
            res = app_launcher.launch_app(app_query)
            details.append(res.to_dict())
            if res.ok:
                launched.append(res.app_name)
            else:
                failed.append(app_query)

        if launched and not failed:
            names = " and ".join(launched)
            msg = f"{names} launched successfully."
            speak_msg = f"{names} is ready, sir." if len(launched) == 1 else f"Opened {names}, sir."
            return DispatchResult(ok=True, intent="OPEN_APPS", action_label=f"Launch {names}", reply=msg, speak_text=speak_msg, data={"results": details})

        if launched and failed:
            msg = f"Launched {', '.join(launched)}, but couldn't find {', '.join(failed)} installed on this PC."
            return DispatchResult(ok=False, intent="OPEN_APPS", action_label="Partial app launch", reply=msg, data={"results": details})

        missing = ", ".join(failed)
        return DispatchResult(
            ok=False,
            intent="OPEN_APPS",
            action_label=f"Missing: {missing}",
            reply=f"I couldn't find {missing} installed on this PC, sir.",
            data={"results": details},
        )

    def _handle_switch_window(self, parsed: ParsedIntent, _: bool) -> DispatchResult:
        target = parsed.entities.get("target", "")
        self._emit_stage("thinking", f"Switching to {target}...", phase="EXECUTING")
        res = app_launcher.focus_app(target)
        return DispatchResult(ok=res.ok, intent="SWITCH_WINDOW", action_label=f"Focus {target}", reply=res.message, data=res.to_dict())

    def _handle_close_app(self, parsed: ParsedIntent, confirmed: bool) -> DispatchResult:
        _ = confirmed
        target = parsed.entities.get("target", "") or "active_window"
        self._emit_stage("thinking", f"Closing {target}...", phase="EXECUTING")
        res = app_launcher.close_app(target, confirmed=True)
        return DispatchResult(ok=res.ok, intent="CLOSE_APP", action_label=f"Close {target}", reply=res.message, data=res.to_dict())

    def _handle_open_folder(self, parsed: ParsedIntent, _: bool) -> DispatchResult:
        folder = parsed.entities.get("folder", "")
        self._emit_stage("thinking", f"Opening {folder} folder...", phase="EXECUTING")
        res = file_manager.open_folder(folder)
        return DispatchResult(ok=res["ok"], intent="OPEN_FOLDER", action_label=f"Open folder {folder}", reply=res["message"], data=res)

    def _handle_open_file(self, parsed: ParsedIntent, _: bool) -> DispatchResult:
        query = parsed.entities.get("query", "")
        self._emit_stage("thinking", f"Opening {query}...", phase="EXECUTING")
        res = file_manager.open_file(query)
        return DispatchResult(ok=res["ok"], intent="OPEN_FILE", action_label=f"Open file {query}", reply=res["message"], data=res)

    def _handle_search_file(self, parsed: ParsedIntent, _: bool) -> DispatchResult:
        query = parsed.entities.get("query", "")
        self._emit_stage("thinking", f"Searching files for '{query}'...", phase="EXECUTING")
        matches = file_manager.search_files(query, limit=8)
        if not matches:
            return DispatchResult(ok=False, intent="SEARCH_FILE", action_label="Search files", reply=f"No files matching '{query}' found in Desktop, Downloads, or Documents, sir.")
        listing = "\n".join(f"- {m}" for m in matches)
        return DispatchResult(
            ok=True,
            intent="SEARCH_FILE",
            action_label=f"Found {len(matches)} file(s)",
            reply=f"Found {len(matches)} file(s) matching '{query}'. Top match: {Path(matches[0]).name}.",
            show_fullscreen=len(matches) > 1,
            fullscreen_title=f"FILE SEARCH — {query}",
            fullscreen_content=listing,
            data={"matches": matches},
        )

    def _handle_recent_docs(self, _: ParsedIntent, __: bool) -> DispatchResult:
        self._emit_stage("thinking", "Opening most recent document...", phase="EXECUTING")
        msg = pc_control.open_recent_docs()
        return DispatchResult(ok=True, intent="RECENT_DOCS", action_label="Open recent document", reply=msg)

    def _handle_analyze_file(self, parsed: ParsedIntent, _: bool) -> DispatchResult:
        filepath = parsed.entities.get("filepath")
        if not filepath and self._prompt_file_picker_cb:
            self._emit_stage("thinking", "Select a file to analyze...", phase="EXECUTING")
            filepath = self._prompt_file_picker_cb()
        if not filepath or not os.path.isfile(filepath):
            return DispatchResult(ok=False, intent="ANALYZE_FILE", action_label="File analysis cancelled", reply="No file was selected for analysis, sir.")

        self._emit_stage("thinking", f"Analyzing {Path(filepath).name}...", phase="EXECUTING")
        content, mode = file_analyzer.extract_content(filepath)
        if not content:
            return DispatchResult(ok=False, intent="ANALYZE_FILE", action_label="File read error", reply=f"Could not extract readable content from {Path(filepath).name}, sir.")

        prefs = load_preferences()
        if mode == "image":
            api_key = _get_secret(prefs, "gemini_api_key", "GEMINI_API_KEY")
            if not api_key:
                return DispatchResult(ok=False, intent="ANALYZE_FILE", action_label="Gemini key missing", reply="Gemini API key is required for image analysis, sir.")
            ext = Path(filepath).suffix.lower().lstrip(".")
            mime = "image/jpeg" if ext in ("jpg", "jpeg") else f"image/{ext}"
            full_report = file_analyzer.analyze_with_gemini_vision(content, mime, api_key)
            timings = []
            provider = "gemini-2.0-flash"
        else:
            timings = file_analyzer.find_timings(content)
            prompt = f"Analyze this document ({Path(filepath).name}):\n\n{content[:6000]}"
            full_report, provider = self.ask_ai(prompt, system_prompt=file_analyzer.ANALYSIS_SYSTEM_PROMPT)

        short = file_analyzer.get_short_summary(full_report)
        return DispatchResult(
            ok=True,
            intent="ANALYZE_FILE",
            action_label=f"Analyzed {Path(filepath).name}",
            reply=short or full_report[:240],
            provider=provider,
            show_fullscreen=True,
            fullscreen_title=f"FILE ANALYSIS — {Path(filepath).name}",
            fullscreen_content=full_report,
            data={"filepath": filepath, "timings": timings, "fullReport": full_report},
        )

    def _handle_web_open(self, parsed: ParsedIntent, _: bool) -> DispatchResult:
        url = parsed.entities.get("url", "")
        label = parsed.entities.get("label", url)
        if not url.startswith(("http://", "https://")):
            return DispatchResult(ok=False, intent="WEB_OPEN", action_label="Invalid URL", reply="Invalid website URL, sir.")
        self._emit_stage("thinking", f"Opening {label}...", phase="EXECUTING")
        webbrowser.open(url)
        return DispatchResult(ok=True, intent="WEB_OPEN", action_label=f"Open {label}", reply=f"Opening {label}, sir.")

    def _handle_web_search(self, parsed: ParsedIntent, _: bool) -> DispatchResult:
        query = parsed.entities.get("query", "")
        self._emit_stage("thinking", f"Searching Google for {query}...", phase="EXECUTING")
        webbrowser.open(f"https://www.google.com/search?q={quote_plus(query)}")
        return DispatchResult(ok=True, intent="WEB_SEARCH", action_label=f"Google: {query}", reply=f"Searching Google for {query}, sir.")

    def _handle_youtube_play(self, parsed: ParsedIntent, _: bool) -> DispatchResult:
        query = parsed.entities.get("query", "")
        self._emit_stage("thinking", f"Opening YouTube for {query}...", phase="EXECUTING")
        # Prefer safe direct search or Selenium cleanup if requested
        webbrowser.open(f"https://www.youtube.com/results?search_query={quote_plus(query)}")
        return DispatchResult(ok=True, intent="YOUTUBE_PLAY", action_label=f"YouTube: {query}", reply=f"Searching YouTube for {query}, sir.")

    def _handle_volume(self, parsed: ParsedIntent, _: bool) -> DispatchResult:
        action = parsed.entities.get("action")
        level = parsed.entities.get("level")
        self._emit_stage("thinking", "Adjusting master audio...", phase="EXECUTING")
        res = system_control.set_volume(action=action, level=level)
        self._emit({"type": "telemetry", "patch": {"volume": res["volume"], "muted": res["muted"]}})
        return DispatchResult(ok=res["ok"], intent="VOLUME_CONTROL", action_label="Volume control", reply=res["message"], data=res)

    def _handle_brightness(self, parsed: ParsedIntent, _: bool) -> DispatchResult:
        action = parsed.entities.get("action")
        level = parsed.entities.get("level")
        self._emit_stage("thinking", "Adjusting display brightness...", phase="EXECUTING")
        res = system_control.set_brightness(action=action, level=level)
        if res.get("brightness") is not None:
            self._emit({"type": "telemetry", "patch": {"brightness": res["brightness"]}})
        return DispatchResult(ok=res["ok"], intent="BRIGHTNESS_CONTROL", action_label="Brightness control", reply=res["message"], data=res)

    def _handle_settings(self, parsed: ParsedIntent, _: bool) -> DispatchResult:
        section = parsed.entities.get("section", "settings")
        self._emit_stage("thinking", f"Opening {section} settings...", phase="EXECUTING")
        res = system_control.open_settings(section)
        return DispatchResult(ok=res["ok"], intent="SYSTEM_SETTINGS", action_label=f"Open {section} settings", reply=res["message"], data=res)

    def _handle_screenshot(self, _: ParsedIntent, __: bool) -> DispatchResult:
        self._emit_stage("thinking", "Capturing desktop screenshot...", phase="EXECUTING")
        res = system_control.take_screenshot()
        if res["ok"]:
            self._last_screenshot = res["path"]
        return DispatchResult(ok=res["ok"], intent="SCREENSHOT", action_label="Take screenshot", reply=res["message"], data=res)

    def _handle_power(self, parsed: ParsedIntent, confirmed: bool) -> DispatchResult:
        action = parsed.entities.get("action", "")
        self._emit_stage("thinking", f"Executing {action}...", phase="EXECUTING")
        res = system_control.execute_power_action(action, confirmed=confirmed)
        return DispatchResult(ok=res["ok"], intent="POWER_ACTION", action_label=f"Power: {action}", reply=res["message"], data=res)

    def _handle_reminder_add(self, parsed: ParsedIntent, _: bool) -> DispatchResult:
        raw = parsed.entities.get("raw", "")
        task, dt = self._parse_reminder_target(raw)
        if not task or not dt:
            return DispatchResult(
                ok=False,
                intent="REMINDER_ADD",
                action_label="Parse reminder",
                reply="Try: remind me to call Alex in 15 minutes, or at 5:30 PM.",
            )
        item = reminder_store.add_reminder(task, dt)
        self._emit({"type": "remindersUpdated", "reminders": reminder_store.get_all_reminders()})
        return DispatchResult(ok=True, intent="REMINDER_ADD", action_label=f"Reminder: {task}", reply=f"Reminder saved for {item['target']}: {task}.", data={"reminder": item})

    def _handle_reminder_list(self, _: ParsedIntent, __: bool) -> DispatchResult:
        pending = reminder_store.get_pending_reminders()
        if not pending:
            return DispatchResult(ok=True, intent="REMINDER_LIST", action_label="List reminders", reply="No pending reminders, sir.")
        summary = "; ".join(f"{r['text']} at {r['target']}" for r in pending[:4])
        return DispatchResult(
            ok=True,
            intent="REMINDER_LIST",
            action_label="List reminders",
            reply=f"You have {len(pending)} pending reminder(s): {summary}.",
            data={"reminders": pending},
        )

    def _handle_reminder_delete(self, parsed: ParsedIntent, _: bool) -> DispatchResult:
        query = parsed.entities.get("query", "").lower()
        all_items = reminder_store.get_all_reminders()
        removed = 0
        for item in all_items:
            if not query or query in item["text"].lower():
                reminder_store.delete_reminder(item["id"])
                removed += 1
        self._emit({"type": "remindersUpdated", "reminders": reminder_store.get_all_reminders()})
        return DispatchResult(
            ok=removed > 0,
            intent="REMINDER_DELETE",
            action_label="Delete reminder",
            reply=f"Removed {removed} reminder(s), sir." if removed else "No matching reminder found, sir.",
        )

    def _handle_doc_create(self, parsed: ParsedIntent, _: bool) -> DispatchResult:
        topic = parsed.entities.get("topic", "").strip() or "Executive Brief"
        self._emit_stage("thinking", f"Drafting document: {topic}...", phase="EXECUTING")
        content, provider = self.ask_ai(
            f"Write a comprehensive, well-structured document about: {topic}. "
            f"Include an introduction, main sections with ## headers, bullet points, and a conclusion.",
            for_doc=True,
        )
        path = doc_handler.create_doc_from_content(topic.title(), content, open_after=True)
        self._last_created_doc = path
        return DispatchResult(
            ok=True,
            intent="DOC_CREATE",
            action_label=f"Create {Path(path).name}",
            reply=f"Document created and opened: {Path(path).name}.",
            provider=provider,
            show_fullscreen=True,
            fullscreen_title=f"DOCUMENT AI — {Path(path).name}",
            fullscreen_content=content,
            data={"path": path, "filename": Path(path).name, "markdown": content, "title": topic.title()},
        )

    def _handle_doc_append(self, parsed: ParsedIntent, _: bool) -> DispatchResult:
        text = parsed.entities.get("text", "")
        path = doc_handler.append_to_last_doc(text)
        if path:
            return DispatchResult(ok=True, intent="DOC_APPEND", action_label="Append to document", reply=f"Added to {Path(path).name}, sir.")
        return DispatchResult(ok=False, intent="DOC_APPEND", action_label="Append failed", reply="No recent Word document found to append to, sir.")

    def _handle_mobile_send(self, parsed: ParsedIntent, _: bool) -> DispatchResult:
        kind = parsed.entities.get("kind", "file")
        if kind == "text":
            msg = parsed.entities.get("text", "")
            if not msg:
                return DispatchResult(ok=False, intent="MOBILE_SEND", action_label="Send message", reply="What message should I send, sir?")
            res = mobile_sender.send_to_mobile(text=msg)
            return DispatchResult(ok="succeeded" in res, intent="MOBILE_SEND", action_label="Send mobile text", reply=res)

        target_path = self._last_screenshot or self._last_created_doc or doc_handler.get_last_created_doc()
        if not target_path or not os.path.exists(target_path):
            return DispatchResult(ok=False, intent="MOBILE_SEND", action_label="Send file", reply="Nothing to send. Take a screenshot or create a document first, sir.")
        res = mobile_sender.send_to_mobile(filepath=target_path)
        return DispatchResult(ok="succeeded" in res, intent="MOBILE_SEND", action_label=f"Send {Path(target_path).name}", reply=res)

    def _handle_call_answer(self, _: ParsedIntent, __: bool) -> DispatchResult:
        notification_watcher.clear_pending_call()
        pc_control.answer_phone_link_call()
        self._emit({"type": "incomingCall", "call": None})
        return DispatchResult(ok=True, intent="CALL_ANSWER", action_label="Answer Phone Link call", reply="Opening the call for you, sir.")

    def _handle_call_decline(self, _: ParsedIntent, __: bool) -> DispatchResult:
        notification_watcher.clear_pending_call()
        pc_control.dismiss_phone_link_call()
        self._emit({"type": "incomingCall", "call": None})
        return DispatchResult(ok=True, intent="CALL_DECLINE", action_label="Decline Phone Link call", reply="Call declined, sir.")

    def _handle_voice_enroll(self, _: ParsedIntent, __: bool) -> DispatchResult:
        if self._voice_enroll_cb:
            threading.Thread(target=self._voice_enroll_cb, daemon=True).start()
            return DispatchResult(
                ok=True,
                intent="VOICE_ENROLL",
                action_label="Enroll speaker voice",
                reply="Voice enrollment initiated. Please speak three sample phrases clearly when prompted, sir.",
            )
        return DispatchResult(ok=False, intent="VOICE_ENROLL", action_label="Enroll speaker voice", reply="Voice engine is not actively connected for enrollment, sir.")

    def _handle_voice_recalibrate(self, _: ParsedIntent, __: bool) -> DispatchResult:
        if self._voice_recalibrate_cb:
            threading.Thread(target=self._voice_recalibrate_cb, daemon=True).start()
            return DispatchResult(
                ok=True,
                intent="VOICE_RECALIBRATE",
                action_label="Recalibrate voice",
                reply="Recalibrating voice profile. Follow the spoken prompts to calibrate your voice, sir.",
            )
        return DispatchResult(ok=False, intent="VOICE_RECALIBRATE", action_label="Recalibrate voice", reply="Voice engine is not actively connected, sir.")

    def _handle_ui_fullscreen(self, _: ParsedIntent, __: bool) -> DispatchResult:
        last = self.get_last_reply()
        if self._fullscreen_cb:
            self._fullscreen_cb("F.R.I.D.A.Y. — EXPANDED DISPLAY", last)
        return DispatchResult(ok=True, intent="UI_FULLSCREEN", action_label="Expand fullscreen", reply="Showing on the big screen, sir.", show_fullscreen=True, fullscreen_title="F.R.I.D.A.Y. — EXPANDED DISPLAY", fullscreen_content=last)

    def _handle_ui_minimize(self, _: ParsedIntent, __: bool) -> DispatchResult:
        if self._ui_mode_cb:
            self._ui_mode_cb("minimize_overlay")
        return DispatchResult(ok=True, intent="UI_MINIMIZE", action_label="Minimize overlay", reply="Minimized, sir.")

    def _handle_ui_compact(self, _: ParsedIntent, __: bool) -> DispatchResult:
        if self._ui_mode_cb:
            self._ui_mode_cb("compact")
        return DispatchResult(ok=True, intent="UI_COMPACT", action_label="Switch to compact orb", reply="Switching to compact orb mode, sir.")

    def _handle_time(self, _: ParsedIntent, __: bool) -> DispatchResult:
        return DispatchResult(ok=True, intent="TIME", action_label="Current time", reply="It's " + datetime.datetime.now().strftime("%I:%M %p"))

    def _handle_date(self, _: ParsedIntent, __: bool) -> DispatchResult:
        return DispatchResult(ok=True, intent="DATE", action_label="Current date", reply="Today is " + datetime.datetime.now().strftime("%A, %B %d, %Y"))

    def _handle_weather(self, parsed: ParsedIntent, _: bool) -> DispatchResult:
        prefs = load_preferences()
        city = parsed.entities.get("city") or prefs.get("city", "Hyderabad")
        api_key = _get_secret(prefs, "weather_api_key", "OPENWEATHER_API_KEY")
        if not api_key:
            return DispatchResult(ok=False, intent="WEATHER", action_label="Weather key missing", reply="OpenWeather API key is not configured in chira_preferences.json, sir.")
        try:
            url = f"https://api.openweathermap.org/data/2.5/weather?q={quote_plus(city)}&appid={api_key}&units=metric"
            data = requests.get(url, timeout=8).json()
            if str(data.get("cod")) == "200":
                temp = data["main"]["temp"]
                desc = data["weather"][0]["description"]
                return DispatchResult(ok=True, intent="WEATHER", action_label=f"Weather: {city}", reply=f"In {city}, it's {temp}°C with {desc}.")
        except Exception as e:
            _logger.warning("Weather API error: %s", e)
        return DispatchResult(ok=False, intent="WEATHER", action_label="Weather lookup failed", reply=f"Couldn't fetch weather for {city}, sir.")

    def _handle_news(self, parsed: ParsedIntent, _: bool) -> DispatchResult:
        prefs = load_preferences()
        topic = parsed.entities.get("topic", "general")
        api_key = _get_secret(prefs, "news_api_key", "NEWSAPI_KEY")
        if not api_key:
            return DispatchResult(ok=False, intent="NEWS", action_label="News key missing", reply="NewsAPI key is not configured in chira_preferences.json, sir.")
        try:
            url = f"https://newsapi.org/v2/top-headlines?q={quote_plus(topic)}&apiKey={api_key}&pageSize=3"
            data = requests.get(url, timeout=8).json()
            if data.get("status") == "ok" and data.get("articles"):
                titles = ". ".join(a["title"] for a in data["articles"])
                return DispatchResult(ok=True, intent="NEWS", action_label=f"News: {topic}", reply=titles)
        except Exception as e:
            _logger.warning("News API error: %s", e)
        return DispatchResult(ok=False, intent="NEWS", action_label="News lookup failed", reply="Couldn't fetch news headlines right now, sir.")

    def _handle_math(self, parsed: ParsedIntent, _: bool) -> DispatchResult:
        res = safe_eval_math(parsed.entities.get("expression", parsed.raw_text))
        if res:
            return DispatchResult(ok=True, intent="MATH", action_label="Evaluate math", reply=res)
        return self._handle_ai_chat(parsed, False)

    def _hide_overlay_before_desktop_click(self) -> None:
        """Dismiss FRIDAY's fullscreen overlay before focusing/clicking WhatsApp so it never intercepts clicks."""
        if self._ui_mode_cb:
            try:
                self._ui_mode_cb("minimize_overlay")
            except Exception:
                pass

    def _handle_whatsapp_check(self, _: ParsedIntent, __: bool) -> DispatchResult:
        self._emit_stage("thinking", "Opening WhatsApp and checking unread chats...", phase="EXECUTING")
        self._hide_overlay_before_desktop_click()
        scan = whatsapp_automation.get_unread_chats(limit=8, ensure_open=True, activate_unread_filter=True)
        chats = scan.get("chats") or []
        launch_info = scan.get("launched") or {}

        if not chats:
            self._pending_whatsapp_open = None
            self._unread_whatsapp_queue = []
            self._unread_whatsapp_idx = 0
            conv_context.pending_whatsapp_prompt = False
            if scan.get("ok"):
                reply = "I've opened WhatsApp, sir. You don't have any unread messages right now."
            else:
                msg_err = launch_info.get("message", "Could not open WhatsApp.")
                reply = f"I checked for WhatsApp messages, sir, and couldn't open WhatsApp: {msg_err}"
            return DispatchResult(
                ok=bool(scan.get("ok")),
                intent="WHATSAPP_CHECK",
                action_label="Check WhatsApp messages",
                reply=reply,
                data={"launched": launch_info, "messages": [], "source": scan.get("source", "none")},
            )

        unique_senders: List[str] = []
        summary_parts: List[str] = []
        for chat in chats:
            s = str(chat.get("sender", "")).strip()
            if not s or s in unique_senders:
                continue
            unique_senders.append(s)
            cnt = int(chat.get("unread_count", 1) or 1)
            summary_parts.append(f"{s} ({cnt})" if cnt > 1 else s)

        if not unique_senders:
            self._pending_whatsapp_open = None
            conv_context.pending_whatsapp_prompt = False
            return DispatchResult(
                ok=bool(scan.get("ok")),
                intent="WHATSAPP_CHECK",
                action_label="Check WhatsApp messages",
                reply="I've opened WhatsApp, sir. You don't have any unread messages right now.",
                data={"launched": launch_info, "messages": [], "source": scan.get("source", "none")},
            )

        top_sender = unique_senders[0]
        self._unread_whatsapp_queue = list(unique_senders)
        self._unread_whatsapp_idx = 0
        self.set_pending_whatsapp(top_sender)

        top_preview = str(chats[0].get("preview", "")).strip()
        top_summary = message_summarizer.summarize_content(top_preview, kind="WhatsApp message", max_chars=110, use_ai=False) if top_preview else ""

        if len(unique_senders) == 1:
            if top_summary and top_summary.lower().startswith(
                ("a youtube", "an instagram", "a facebook", "a tiktok", "a post on x", "a linkedin", "a github", "a spotify", "a reddit", "a link")
            ):
                reply = f"I've opened WhatsApp, sir. {top_sender} sent {top_summary}. Should I open it?"
            elif top_summary:
                reply = f"I've opened WhatsApp, sir. You have an unread message from {summary_parts[0]}: {top_summary} Should I open it?"
            else:
                reply = f"I've opened WhatsApp, sir. You have an unread message from {summary_parts[0]}. Should I open it?"
        else:
            joined = ", ".join(summary_parts[:4])
            extra = f" and {len(summary_parts) - 4} more" if len(summary_parts) > 4 else ""
            reply = f"I've opened WhatsApp, sir. You have unread messages from {joined}{extra}. Should I open the message from {top_sender}?"

        return DispatchResult(
            ok=True,
            intent="WHATSAPP_CHECK",
            action_label="Check WhatsApp messages",
            reply=reply,
            data={"launched": launch_info, "messages": chats, "senders": unique_senders, "source": scan.get("source", "uia")},
        )

    def _handle_whatsapp_open_message(self, parsed: ParsedIntent, _: bool) -> DispatchResult:
        next_unread = bool(parsed.entities.get("next_unread", False))
        sender = str(parsed.entities.get("sender", "")).strip()

        if not sender and next_unread and self._unread_whatsapp_queue:
            if self._unread_whatsapp_idx + 1 < len(self._unread_whatsapp_queue):
                self._unread_whatsapp_idx += 1
            else:
                self._unread_whatsapp_idx = 0
            sender = self._unread_whatsapp_queue[self._unread_whatsapp_idx]

        if not sender and self._pending_whatsapp_open:
            sender = str(self._pending_whatsapp_open.get("sender", "")).strip()
        if not sender and self._unread_whatsapp_queue:
            idx = min(self._unread_whatsapp_idx, len(self._unread_whatsapp_queue) - 1)
            sender = self._unread_whatsapp_queue[idx]
        if not sender and conv_context.last_whatsapp_sender:
            sender = str(conv_context.last_whatsapp_sender).strip()

        self._pending_whatsapp_open = None
        conv_context.pending_whatsapp_prompt = False

        self._hide_overlay_before_desktop_click()
        self._emit_stage("thinking", f"Opening WhatsApp message{f' from {sender}' if sender else ''}...", phase="EXECUTING")
        res = app_launcher.open_whatsapp_chat(sender or None)
        if res.ok and (res.query or sender) and (res.query or sender).lower() != "whatsapp":
            conv_context.last_whatsapp_sender = res.query or sender
        return DispatchResult(
            ok=res.ok,
            intent="WHATSAPP_OPEN_MESSAGE",
            action_label=f"Open WhatsApp{f': {sender}' if sender else ''}",
            reply=res.message,
            data=res.to_dict(),
        )

    def _handle_whatsapp_read_message(self, parsed: ParsedIntent, _: bool) -> DispatchResult:
        self._hide_overlay_before_desktop_click()
        sender = str(parsed.entities.get("sender", "")).strip()
        if sender:
            self._emit_stage("thinking", f"Reading WhatsApp message from {sender}...", phase="EXECUTING")
            res = app_launcher.open_whatsapp_chat(sender)
            if res.ok and res.query:
                conv_context.last_whatsapp_sender = res.query
            return DispatchResult(
                ok=res.ok,
                intent="WHATSAPP_READ_MESSAGE",
                action_label=f"Read WhatsApp: {sender}",
                reply=res.message,
                data=res.to_dict(),
            )

        self._emit_stage("thinking", "Reading active WhatsApp chat...", phase="EXECUTING")
        info = whatsapp_automation.summarize_active_chat(limit=4)
        if info.get("ok"):
            if info.get("sender"):
                conv_context.last_whatsapp_sender = info["sender"]
            return DispatchResult(
                ok=True,
                intent="WHATSAPP_READ_MESSAGE",
                action_label="Read WhatsApp message",
                reply=info["summary"],
                data=info,
            )

        # Fallback: inspect unread preview if active pane wasn't open yet
        scan = whatsapp_automation.get_unread_chats(limit=1, ensure_open=False, activate_unread_filter=False)
        chats = scan.get("chats") or []
        if chats:
            c = chats[0]
            snd = str(c.get("sender", "")).strip()
            prev = str(c.get("preview", "")).strip()
            if snd:
                conv_context.last_whatsapp_sender = snd
                self.set_pending_whatsapp(snd)
                if prev:
                    msg = f"{message_summarizer.format_sender_summary(snd, prev, use_ai=True)} Should I open it?"
                else:
                    msg = f"You have a message from {snd}. Should I open it?"
                return DispatchResult(ok=True, intent="WHATSAPP_READ_MESSAGE", action_label="Read WhatsApp preview", reply=msg, data=c)

        return DispatchResult(
            ok=False,
            intent="WHATSAPP_READ_MESSAGE",
            action_label="Read WhatsApp message",
            reply=info.get("summary", "No active WhatsApp message found to read, sir."),
        )

    def _handle_whatsapp_reply(self, parsed: ParsedIntent, _: bool) -> DispatchResult:
        self._hide_overlay_before_desktop_click()
        explicit_sender = str(parsed.entities.get("sender", "")).strip()
        message = str(parsed.entities.get("message", "")).strip()

        self._pending_whatsapp_open = None
        conv_context.pending_whatsapp_prompt = False

        active_chat = ""
        if not explicit_sender:
            active_chat = whatsapp_automation.get_active_chat_name()

        target_sender = explicit_sender or active_chat or str(conv_context.last_whatsapp_sender or "").strip()
        if not target_sender and self._unread_whatsapp_queue:
            idx = min(self._unread_whatsapp_idx, len(self._unread_whatsapp_queue) - 1)
            target_sender = self._unread_whatsapp_queue[idx]

        if not message:
            self._pending_whatsapp_reply = {"sender": target_sender, "ts": time.time()}
            ask = f"What should I reply to {target_sender}, sir?" if target_sender else "What should I reply, sir?"
            return DispatchResult(
                ok=True,
                intent="WHATSAPP_REPLY",
                action_label="Await WhatsApp reply text",
                reply=ask,
            )

        self._pending_whatsapp_reply = None
        send_to = explicit_sender if explicit_sender else ("" if active_chat else target_sender)
        self._emit_stage("thinking", f"Sending WhatsApp reply{f' to {send_to or active_chat}' if (send_to or active_chat) else ''}...", phase="EXECUTING")
        res = whatsapp_automation.reply_to_chat(message, sender=send_to or None)
        if res.ok and (res.query or target_sender):
            conv_context.last_whatsapp_sender = res.query or target_sender
        return DispatchResult(
            ok=res.ok,
            intent="WHATSAPP_REPLY",
            action_label=f"Reply WhatsApp{f': {res.query or target_sender}' if (res.query or target_sender) else ''}",
            reply=res.message,
            data=res.to_dict(),
        )

    def _handle_email_check(self, parsed: ParsedIntent, _: bool) -> DispatchResult:
        unread_only = bool(parsed.entities.get("unread_only", False))
        cat = str(parsed.entities.get("category", "all"))
        if cat == "all":
            cat = ""
        limit = int(parsed.entities.get("limit", 5) or 5)
        self._emit_stage("thinking", "Checking incoming emails...", phase="EXECUTING")
        res = email_service.check_emails(unread_only=unread_only, category=cat or None, limit=limit)
        if res.get("emails"):
            conv_context.set_last_email(res["emails"][0])
        return DispatchResult(
            ok=True,
            intent="EMAIL_CHECK",
            action_label="Check emails",
            reply=_limit_sentences(res.get("summary", "No recent emails found, sir."), 3),
            show_fullscreen=bool(res.get("emails")),
            fullscreen_title="F.R.I.D.A.Y. — EMAIL INTELLIGENCE",
            fullscreen_content=res.get("details_text", ""),
            data=res,
        )

    def _handle_email_read(self, parsed: ParsedIntent, _: bool) -> DispatchResult:
        query = str(parsed.entities.get("query", "")).strip() or None
        index = int(parsed.entities.get("index", 0) or 0)
        if not query:
            last_em = conv_context.get_last_email()
            if last_em and last_em.get("subject"):
                query = str(last_em.get("subject"))
        self._emit_stage("thinking", "Reading email...", phase="EXECUTING")
        res = email_service.read_email(query=query, index=index)
        if res.get("email"):
            conv_context.set_last_email(res["email"])
        return DispatchResult(
            ok=bool(res.get("ok")),
            intent="EMAIL_READ",
            action_label="Read email",
            reply=_limit_sentences(res.get("summary", "No email available to read, sir."), 3),
            show_fullscreen=bool(res.get("ok")),
            fullscreen_title="F.R.I.D.A.Y. — EMAIL READER",
            fullscreen_content=res.get("details_text", ""),
            data=res,
        )

    def _handle_save_memory(self, parsed: ParsedIntent, _: bool) -> DispatchResult:
        fact = parsed.entities.get("fact") or parsed.raw_text
        cat = parsed.entities.get("category", "general")
        if cat == "preference":
            pref_key = re.sub(r"[^a-z0-9]+", "_", fact.lower()).strip("_")[:48] or "user_preference"
            memory.save_preference(pref_key, fact, category="user")
        saved = memory.save_memory(fact, category=cat, importance=4, persistent=True)
        reply = parsed.entities.get("ai_response") or "I have committed that to persistent memory, sir."
        return DispatchResult(ok=saved, intent="SAVE_MEMORY", action_label="Save memory", reply=reply)

    def _handle_memory_delete(self, parsed: ParsedIntent, _: bool) -> DispatchResult:
        query = str(parsed.entities.get("query") or parsed.raw_text).strip()
        removed = memory.delete_memory_by_query(query)
        if removed > 0:
            reply = f"I've removed {removed} matching memory record{'s' if removed != 1 else ''}, sir."
        else:
            reply = "I couldn't find any saved memory matching that description, sir."
        return DispatchResult(ok=True, intent="MEMORY_DELETE", action_label="Delete memory", reply=reply)

    def _handle_clarification(self, parsed: ParsedIntent, _: bool) -> DispatchResult:
        question = parsed.entities.get("question") or parsed.entities.get("ai_response") or "Could you please clarify that, sir?"
        conv_context.set_pending_clarification(question, expected_type="clarification", metadata=parsed.entities)
        return DispatchResult(ok=True, intent="CLARIFICATION_REQUIRED", action_label="Clarification needed", reply=question)

    def _handle_exit(self, _: ParsedIntent, __: bool) -> DispatchResult:
        if self._exit_cb:
            threading.Timer(0.8, self._exit_cb).start()
        return DispatchResult(ok=True, intent="EXIT", action_label="Shutdown assistant", reply="Closing Friday. Have a good day, sir.")

    def _handle_ai_chat(self, parsed: ParsedIntent, _: bool) -> DispatchResult:
        ai_resp = parsed.entities.get("ai_response", "").strip()

        # Reject placeholder evasion replies so Friday always gives real answers
        is_placeholder = any(
            phrase in ai_resp.lower()
            for phrase in (
                "i will find the answer",
                "i will find that",
                "let me look that up",
                "searching for that",
                "i can tell you who",
                "i can tell you what",
                "i can answer that",
            )
        )

        if ai_resp and not is_placeholder:
            reply = _limit_sentences(ai_resp, 3)
            with self._lock:
                self._history.append({"role": "user", "text": parsed.raw_text})
                self._history.append({"role": "model", "text": reply})
                if len(self._history) > self._max_history * 2:
                    self._history = self._history[-self._max_history * 2 :]
            return DispatchResult(
                ok=True,
                intent="AI_CHAT",
                action_label="AI response",
                reply=reply,
                provider="gemini",
                show_fullscreen=True,
                fullscreen_title="F.R.I.D.A.Y. — RESPONSE",
                fullscreen_content=ai_resp,
            )

        raw_reply, provider = self.ask_ai(parsed.raw_text)
        reply = _limit_sentences(raw_reply, 3)
        return DispatchResult(
            ok=True,
            intent="AI_CHAT",
            action_label="AI response",
            reply=reply,
            provider=provider,
            show_fullscreen=True,
            fullscreen_title="F.R.I.D.A.Y. — RESPONSE",
            fullscreen_content=raw_reply,
        )
