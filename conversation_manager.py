"""
conversation_manager.py — Multi-turn conversation context & anaphora resolution for FRIDAY 3.0.

Maintains short-term conversational context across voice and text interactions:
- Tracks last launched app, last focused window, last web search, last file viewed.
- Resolves pronouns and references ("close it", "maximize that", "search for that").
- Handles conversational clarification loops.
- Synchronizes conversation history with `memory_manager`.
"""

from __future__ import annotations

import logging
import re
import threading
import time
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

_logger = logging.getLogger("friday.context")


@dataclass
class ConversationTurn:
    user_text: str
    assistant_reply: str
    intent: str
    entities: Dict[str, Any] = field(default_factory=dict)
    timestamp: float = field(default_factory=time.time)


class ConversationManager:
    """In-memory multi-turn context tracker with pronoun & reference resolution."""

    _instance: Optional[ConversationManager] = None
    _lock = threading.Lock()

    def __init__(self) -> None:
        self.last_app_opened: Optional[str] = None
        self.last_app_closed: Optional[str] = None
        self.last_search_query: Optional[str] = None
        self.last_file_path: Optional[str] = None
        self.last_email: Optional[Dict[str, Any]] = None
        self.last_whatsapp_sender: Optional[str] = None
        self.pending_whatsapp_prompt: bool = False
        self.last_project_or_topic: Optional[str] = None
        self.last_action_intent: Optional[str] = None
        self.active_entities: Dict[str, Any] = {}
        self.pending_clarification: Optional[Dict[str, Any]] = None
        self.turns: List[ConversationTurn] = []
        self._hydrated_from_db: bool = False
        self._mutex = threading.Lock()

    @classmethod
    def get_instance(cls) -> ConversationManager:
        with cls._lock:
            if cls._instance is None:
                cls._instance = cls()
            return cls._instance

    def record_turn(
        self,
        user_text: str,
        assistant_reply: str,
        intent: str,
        entities: Optional[Dict[str, Any]] = None,
    ) -> None:
        """Update context with completed turn."""
        entities = entities or {}
        with self._mutex:
            turn = ConversationTurn(
                user_text=user_text,
                assistant_reply=assistant_reply,
                intent=intent,
                entities=entities,
            )
            self.turns.append(turn)
            if len(self.turns) > 20:
                self.turns = self.turns[-20:]

            self.last_action_intent = intent
            self.active_entities.update(entities)

            # Update specific entity pointers
            if intent == "OPEN_APPS":
                apps = entities.get("apps", [])
                if apps:
                    self.last_app_opened = apps[-1]
            elif intent == "CLOSE_APP":
                target = entities.get("target")
                if target:
                    self.last_app_closed = target
                    if self.last_app_opened and self.last_app_opened.lower() == target.lower():
                        self.last_app_opened = None
            elif intent in ("WEB_SEARCH", "YOUTUBE_PLAY"):
                query = entities.get("query")
                if query:
                    self.last_search_query = query
            elif intent in ("OPEN_FILE", "ANALYZE_FILE"):
                fpath = entities.get("filepath") or entities.get("query")
                if fpath:
                    self.last_file_path = fpath
            elif intent == "SAVE_MEMORY":
                fact = str(entities.get("fact", ""))
                if fact:
                    self.last_project_or_topic = fact[:120]

            # Track project/topic mentions across conversations
            proj_match = re.search(
                r"\b(?:project|application|app|assistant|system|website|tool)\s+(?:called|named)\s+([A-Za-z0-9][A-Za-z0-9\s\-_]{1,35})",
                user_text,
                re.IGNORECASE,
            )
            if proj_match:
                self.last_project_or_topic = proj_match.group(1).strip(" .,!?")
            elif re.search(r"\bworking\s+on\s+([A-Za-z0-9][A-Za-z0-9\s\-_]{1,35})", user_text, re.IGNORECASE):
                m_work = re.search(r"\bworking\s+on\s+([A-Za-z0-9][A-Za-z0-9\s\-_]{1,35})", user_text, re.IGNORECASE)
                if m_work:
                    self.last_project_or_topic = m_work.group(1).strip(" .,!?")

    def hydrate_from_memory(self, mem_turns: List[Dict[str, Any]]) -> None:
        """Populate initial session turns from persistent memory if current session is empty."""
        with self._mutex:
            if self._hydrated_from_db or self.turns:
                self._hydrated_from_db = True
                return
            self._hydrated_from_db = True
            for t in mem_turns[-10:]:
                u = str(t.get("user_text", "")).strip()
                a = str(t.get("assistant_reply", "")).strip()
                if u and a:
                    self.turns.append(
                        ConversationTurn(
                            user_text=u,
                            assistant_reply=a,
                            intent=str(t.get("intent", "AI_CHAT")),
                            entities=t.get("entities") or {},
                        )
                    )
                    proj_m = re.search(
                        r"\b(?:project|application|app|assistant|system)\s+(?:called|named)\s+([A-Za-z0-9][A-Za-z0-9\s\-_]{1,35})",
                        u,
                        re.IGNORECASE,
                    )
                    if proj_m:
                        self.last_project_or_topic = proj_m.group(1).strip(" .,!?")

    def set_pending_clarification(self, question: str, expected_type: str, metadata: Optional[Dict[str, Any]] = None) -> None:
        with self._mutex:
            self.pending_clarification = {
                "question": question,
                "expected_type": expected_type,
                "metadata": metadata or {},
                "created_at": time.time(),
            }

    def clear_pending_clarification(self) -> None:
        with self._mutex:
            self.pending_clarification = None

    def get_pending_clarification(self) -> Optional[Dict[str, Any]]:
        with self._mutex:
            if not self.pending_clarification:
                return None
            # Expire after 60 seconds
            if time.time() - self.pending_clarification.get("created_at", 0) > 60:
                self.pending_clarification = None
                return None
            return dict(self.pending_clarification)

    def set_last_email(self, email_data: Dict[str, Any]) -> None:
        with self._mutex:
            self.last_email = dict(email_data)

    def get_last_email(self) -> Optional[Dict[str, Any]]:
        with self._mutex:
            return dict(self.last_email) if self.last_email else None

    def resolve_references(self, text: str) -> Dict[str, Any]:
        """
        Check for anaphoric pronouns ("it", "that", "the app", "the file", "the result")
        and return resolved references.
        """
        resolved: Dict[str, Any] = {}
        t_lower = text.lower().strip()

        with self._mutex:
            # Check for application pronouns
            app_pronoun_match = re.search(r"\b(it|that|this app|the app|that application|the program|that window)\b", t_lower)
            if app_pronoun_match:
                if self.last_app_opened:
                    resolved["target_app"] = self.last_app_opened

            # Check for file pronouns
            file_pronoun_match = re.search(r"\b(that file|the file|the document|it)\b", t_lower)
            if file_pronoun_match and self.last_file_path:
                resolved["target_file"] = self.last_file_path

            # Check for search pronouns
            search_pronoun_match = re.search(r"\b(that|the same thing|what we just searched)\b", t_lower)
            if search_pronoun_match and self.last_search_query:
                resolved["target_query"] = self.last_search_query

            # Check for project/discussion follow-up references
            topic_pronoun_match = re.search(
                r"\b(that project|the previous one|earlier|we discussed|did we decide|continue where|what database|what framework|what technology|which framework|which technology|what technologies|to it)\b",
                t_lower,
            )
            if topic_pronoun_match and self.last_project_or_topic:
                resolved["target_topic"] = self.last_project_or_topic

            # Check for repeat requests
            if re.search(r"\b(repeat that|what did you say|say that again|repeat)\b", t_lower):
                if self.turns:
                    resolved["repeat_text"] = self.turns[-1].assistant_reply

        return resolved

    def get_context_summary(self) -> Dict[str, Any]:
        """Produce context payload for LLM prompt ingestion."""
        with self._mutex:
            recent_turns = [
                {
                    "user": t.user_text,
                    "friday": t.assistant_reply,
                    "intent": t.intent,
                }
                for t in self.turns[-5:]
            ]
            return {
                "last_app_opened": self.last_app_opened,
                "last_app_closed": self.last_app_closed,
                "last_search_query": self.last_search_query,
                "last_file_path": self.last_file_path,
                "last_whatsapp_sender": self.last_whatsapp_sender,
                "pending_whatsapp_prompt": self.pending_whatsapp_prompt,
                "last_project_or_topic": self.last_project_or_topic,
                "last_action_intent": self.last_action_intent,
                "recent_turns": recent_turns,
                "pending_clarification": self.pending_clarification,
            }

    def reset_session(self) -> None:
        with self._mutex:
            self.last_app_opened = None
            self.last_app_closed = None
            self.last_search_query = None
            self.last_file_path = None
            self.last_email = None
            self.last_whatsapp_sender = None
            self.pending_whatsapp_prompt = False
            self.last_project_or_topic = None
            self.last_action_intent = None
            self.active_entities.clear()
            self.pending_clarification = None
            self.turns.clear()
            self._hydrated_from_db = True


# Module-level singleton
context = ConversationManager.get_instance()
