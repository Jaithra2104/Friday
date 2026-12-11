"""
memory_manager.py — Supabase-backed persistent & temporary memory for FRIDAY 3.0.

Features:
- Dual-strategy Supabase storage:
  * Uses dedicated tables (`friday_preferences`, `friday_conversations`, `friday_actions`, `friday_email_events`) if available.
  * Seamlessly falls back to `public.friday_memory` (JSONB) or thread-safe local cache if offline/unmigrated.
- 72-hour auto-expiration for temporary memories, conversation context, and email events.
- Privacy & safety filter: Rejects greetings, small talk, passwords, API keys, and sensitive tokens.
- Permanent storage for user preferences and system settings.
- Automatic background cleanup of expired records.
"""

from __future__ import annotations

import datetime
import json
import logging
import os
import re
import threading
import time
import uuid
from typing import Any, Dict, List, Optional, Set, Tuple

from config import SUPABASE_SERVICE_ROLE_KEY, SUPABASE_URL

_logger = logging.getLogger("friday.memory")
if not _logger.handlers:
    _logger.setLevel(logging.INFO)
    try:
        from action_dispatcher import LOG_FILE
        fh = logging.FileHandler(LOG_FILE, encoding="utf-8")
        fh.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(message)s"))
        _logger.addHandler(fh)
    except Exception:
        pass

# Sensitive or discard patterns
SENSITIVE_PATTERNS = [
    re.compile(r"(password|passwd|api[_\-\s]?key|secret|token|bearer|auth|private[_\-\s]?key)\s*[:=]\s*\S+", re.IGNORECASE),
    re.compile(r"sk-[a-zA-Z0-9_\-]{20,}", re.IGNORECASE),
    re.compile(r"ghp_[a-zA-Z0-9]{20,}", re.IGNORECASE),
]

DISCARD_PATTERNS = [
    re.compile(r"^(?:hi|hello|hey|good\s+(?:morning|afternoon|evening|night)|friday|ok|okay|thanks|thank\s+you|bye|see\s+ya)(?:\s+(?:friday|assistant|sir|there))?[.!?]*$", re.IGNORECASE),
    re.compile(r"^(?:how\s+are\s+you|what\'?s\s+up|what\s+is\s+up)(?:\s+(?:friday|sir))?[.!?]*$", re.IGNORECASE),
]

_STOPWORDS: Set[str] = {
    "i", "me", "my", "mine", "we", "our", "ours", "you", "your", "yours",
    "he", "she", "it", "its", "they", "them", "their", "this", "that", "these", "those",
    "is", "am", "are", "was", "were", "be", "been", "being", "have", "has", "had",
    "do", "does", "did", "will", "would", "can", "could", "should", "may", "might",
    "a", "an", "the", "and", "or", "but", "if", "as", "at", "by", "for", "from",
    "in", "into", "of", "on", "to", "with", "about", "what", "which", "who",
    "whom", "where", "when", "why", "how", "tell", "friday", "sir", "please",
    "earlier", "before", "previous", "last", "remember", "recall", "mention",
    "mentioned", "discussed", "discuss", "talked", "said", "say", "asked", "ask",
    "working", "using", "used", "use",
}

_CONCEPT_EXPANSIONS: Dict[str, Tuple[str, ...]] = {
    "framework": ("flask", "django", "fastapi", "react", "vite", "next", "xgboost", "pytorch", "tensorflow", "library", "stack", "built"),
    "frameworks": ("flask", "django", "fastapi", "react", "vite", "next", "xgboost", "pytorch", "tensorflow", "library", "stack"),
    "technology": ("python", "flask", "xgboost", "react", "supabase", "postgres", "sqlite", "gemini", "pyside6", "qwebengine", "typescript", "api"),
    "technologies": ("python", "flask", "xgboost", "react", "supabase", "postgres", "sqlite", "gemini", "pyside6", "qwebengine", "typescript", "api"),
    "tech": ("python", "flask", "xgboost", "react", "supabase", "gemini", "typescript"),
    "stack": ("python", "flask", "xgboost", "react", "supabase", "gemini", "typescript"),
    "database": ("supabase", "postgres", "postgresql", "sqlite", "sql", "mongodb", "mysql", "redis"),
    "assistant": ("friday", "ai", "voice", "jarvis", "bot"),
    "language": ("python", "typescript", "javascript", "java", "sql"),
    "tool": ("supabase", "gemini", "n8n", "docker", "git", "vscode", "python"),
    "tools": ("supabase", "gemini", "n8n", "docker", "git", "vscode", "python"),
}


def _extract_keywords(text: str) -> Set[str]:
    tokens = re.findall(r"[a-z0-9]+", text.lower())
    meaningful = {t for t in tokens if len(t) >= 2 and t not in _STOPWORDS}
    return meaningful or {t for t in tokens if len(t) >= 2}


def _score_text_match(query: str, candidate: str) -> float:
    """Compute relevance score between query and candidate text using keywords, prefixes, and concept hints."""
    q_words = _extract_keywords(query)
    if not q_words or not candidate:
        return 0.0

    c_lower = candidate.lower()
    c_words = set(re.findall(r"[a-z0-9]+", c_lower))
    if not c_words:
        return 0.0

    score = 0.0
    # 1. Exact keyword overlap
    exact = q_words & c_words
    score += len(exact) * 3.0

    # 2. Prefix / stem overlap (e.g., develop/developing, career/careers, build/building)
    for qw in q_words:
        if qw in exact:
            continue
        if len(qw) >= 4:
            q_stem = qw[:4]
            if any(cw.startswith(q_stem) or (len(cw) >= 4 and qw.startswith(cw[:4])) for cw in c_words):
                score += 1.8

    # 3. Concept expansion hints (only boost when query explicitly asks about tech/framework/database/etc.
    # or when some keyword/project word already overlaps OR candidate contains strong tech terms)
    for qw in q_words:
        hints = _CONCEPT_EXPANSIONS.get(qw)
        if hints:
            hint_hits = sum(1 for h in hints if h in c_words)
            if hint_hits > 0:
                score += min(3.0, hint_hits * 1.2)

    return score


class MemoryManager:
    """Thread-safe memory manager communicating with Supabase and local cache."""

    _instance: Optional[MemoryManager] = None
    _lock = threading.Lock()

    def __init__(self) -> None:
        self._client: Optional[Any] = None
        self._supabase_enabled = False
        self._dedicated_tables_available = False
        self._local_memories: List[Dict[str, Any]] = []
        self._local_preferences: Dict[str, Any] = {}
        self._local_conversations: List[Dict[str, Any]] = []
        self._local_actions: List[Dict[str, Any]] = []
        self._local_emails: List[Dict[str, Any]] = []
        self._app_session_id: str = uuid.uuid4().hex[:12]
        self._cache_lock = threading.Lock()
        self._init_done = threading.Event()

        threading.Thread(target=self._init_supabase, daemon=True, name="FridaySupabaseInit").start()
        self._start_cleanup_daemon()

    @classmethod
    def get_instance(cls) -> MemoryManager:
        with cls._lock:
            if cls._instance is None:
                cls._instance = cls()
            return cls._instance

    def _init_supabase(self) -> None:
        try:
            if not SUPABASE_URL or not SUPABASE_SERVICE_ROLE_KEY:
                _logger.info("Supabase credentials missing. Operating with local memory cache.")
                return
            try:
                from supabase import create_client
            except ImportError:
                _logger.info("Supabase client library missing. Operating with local memory cache.")
                return

            client = create_client(SUPABASE_URL, SUPABASE_SERVICE_ROLE_KEY)
            self._client = client
            self._supabase_enabled = True
            self._check_schema_availability()
            _logger.info("Supabase client initialized successfully.")
        except Exception as e:
            _logger.warning("Failed to initialize Supabase client: %s. Using local memory fallback.", e)
            self._supabase_enabled = False
        finally:
            self._init_done.set()

    def _ensure_client(self) -> bool:
        self._init_done.wait(timeout=8.0)
        return self._supabase_enabled and self._client is not None

    def _check_schema_availability(self) -> None:
        """Check if dedicated tables exist; otherwise fall back to friday_memory."""
        if not self._client:
            return
        try:
            # Probe friday_preferences
            res = self._client.table("friday_preferences").select("id").limit(1).execute()
            self._dedicated_tables_available = True
        except Exception:
            self._dedicated_tables_available = False
            _logger.info("Dedicated tables not found or inaccessible; utilizing public.friday_memory fallback.")

    def _start_cleanup_daemon(self) -> None:
        def _loop():
            while True:
                time.sleep(3600)  # Check every hour
                try:
                    self.cleanup_expired_records()
                except Exception as e:
                    _logger.error("Error during periodic memory cleanup: %s", e)

        t = threading.Thread(target=_loop, daemon=True, name="FridayMemoryCleanup")
        t.start()

    # ── Safety & Filter Verification ────────────────────────────────────────

    def _is_safe_and_worthwhile(self, text: str) -> bool:
        trimmed = text.strip()
        if len(trimmed) < 4:
            return False
        for p in DISCARD_PATTERNS:
            if p.match(trimmed):
                return False
        for p in SENSITIVE_PATTERNS:
            if p.search(trimmed):
                _logger.warning("Rejected memory storage: Sensitive credential or token pattern detected.")
                return False
        return True

    # ── Temporary Memory (72-hour TTL) ──────────────────────────────────────

    def save_memory(
        self,
        content: str,
        category: str = "general",
        importance: int = 3,
        confidence: float = 1.0,
        source: str = "user",
        persistent: bool = True,
        ttl_hours: Optional[int] = None,
    ) -> bool:
        """
        Save user fact, project detail, or instruction.
        Persistent by default across restarts unless `persistent=False` or `ttl_hours` is provided.
        Importance scored 1 to 5.
        """
        if not self._is_safe_and_worthwhile(content):
            return False

        now = datetime.datetime.now(datetime.timezone.utc)
        eff_ttl = ttl_hours if ttl_hours is not None else (None if persistent else 72)
        expires_at = (now + datetime.timedelta(hours=eff_ttl)).isoformat() if eff_ttl else None

        clean_content = content.strip()
        record = {
            "content": clean_content,
            "category": category,
            "importance": max(1, min(5, importance)),
            "confidence": max(0.0, min(1.0, confidence)),
            "source": source,
            "persistent": bool(expires_at is None),
            "created_at": now.isoformat(),
            "last_accessed_at": now.isoformat(),
            "expires_at": expires_at,
        }

        with self._cache_lock:
            if any(m.get("content", "").strip().lower() == clean_content.lower() for m in self._local_memories):
                return True
            self._local_memories.append(record)
            if len(self._local_memories) > 200:
                self._local_memories = self._local_memories[-200:]

        if not self._ensure_client():
            return True

        try:
            if self._dedicated_tables_available:
                self._client.table("friday_memory").insert(record).execute()
            else:
                payload = {
                    "session_id": "memory",
                    "message": record,
                    "created_at": now.isoformat(),
                }
                self._client.table("friday_memory").insert(payload).execute()
            return True
        except Exception as e:
            _logger.warning("Supabase memory insert error: %s. Persisted in local memory.", e)
            return True

    def retrieve_relevant_memories(self, query: str, limit: int = 6) -> List[Dict[str, Any]]:
        """Retrieve relevant active memories (persistent and non-expired temporary) ranked by match score."""
        now_iso = datetime.datetime.now(datetime.timezone.utc).isoformat()
        candidates: List[Dict[str, Any]] = []

        # 1. Local cache
        with self._cache_lock:
            for m in self._local_memories:
                exp = m.get("expires_at")
                if not exp or exp > now_iso:
                    candidates.append(dict(m))

        # 2. Supabase persistent store
        if self._ensure_client():
            try:
                if self._dedicated_tables_available:
                    resp = (
                        self._client.table("friday_memory")
                        .select("*")
                        .order("importance", desc=True)
                        .limit(100)
                        .execute()
                    )
                    for r in (resp.data or []):
                        exp = r.get("expires_at")
                        if not exp or exp > now_iso:
                            candidates.append(r)
                else:
                    resp = (
                        self._client.table("friday_memory")
                        .select("id, message, created_at")
                        .eq("session_id", "memory")
                        .order("created_at", desc=True)
                        .limit(100)
                        .execute()
                    )
                    for r in (resp.data or []):
                        msg = r.get("message", {})
                        if isinstance(msg, dict) and msg.get("content"):
                            exp = msg.get("expires_at")
                            if not exp or exp > now_iso:
                                item = dict(msg)
                                item["_db_id"] = r.get("id")
                                candidates.append(item)
            except Exception as e:
                _logger.warning("Supabase memory retrieval error: %s", e)

        scored: List[Dict[str, Any]] = []
        for rec in candidates:
            c_text = str(rec.get("content", ""))
            match_score = _score_text_match(query, c_text)
            if match_score > 0:
                total_score = match_score + float(rec.get("importance", 1)) * 0.4
                scored.append({"record": rec, "score": total_score})

        scored.sort(key=lambda x: x["score"], reverse=True)
        deduped: List[Dict[str, Any]] = []
        seen = set()
        for item in scored:
            content = str(item["record"].get("content", "")).strip()
            key = content.lower()
            if content and key not in seen:
                seen.add(key)
                rec_out = {k: v for k, v in item["record"].items() if k != "_db_id"}
                deduped.append(rec_out)
                if len(deduped) >= limit:
                    break

        return deduped

    def delete_memory_by_query(self, query: str) -> int:
        """Delete user-saved memories matching a query/topic (never touches preferences)."""
        q_clean = query.strip().lower()
        if not q_clean:
            return 0

        removed = 0
        with self._cache_lock:
            kept = []
            for m in self._local_memories:
                c = str(m.get("content", ""))
                if _score_text_match(q_clean, c) >= 3.0 or q_clean in c.lower():
                    removed += 1
                else:
                    kept.append(m)
            self._local_memories = kept

        if self._ensure_client():
            try:
                if not self._dedicated_tables_available:
                    resp = (
                        self._client.table("friday_memory")
                        .select("id, message")
                        .eq("session_id", "memory")
                        .order("created_at", desc=True)
                        .limit(100)
                        .execute()
                    )
                    ids_to_del = []
                    for r in (resp.data or []):
                        msg = r.get("message", {})
                        if isinstance(msg, dict):
                            c = str(msg.get("content", ""))
                            if _score_text_match(q_clean, c) >= 3.0 or q_clean in c.lower():
                                ids_to_del.append(r["id"])
                    if ids_to_del:
                        self._client.table("friday_memory").delete().in_("id", ids_to_del).execute()
                        removed = max(removed, len(ids_to_del))
            except Exception as e:
                _logger.warning("Failed to delete memory from Supabase: %s", e)

        return removed

    # ── Permanent User Preferences ──────────────────────────────────────────

    def save_preference(self, key: str, value: Any, category: str = "general") -> bool:
        """Save permanent user preference (e.g., preferred_browser, nickname)."""
        now = datetime.datetime.now(datetime.timezone.utc).isoformat()
        with self._cache_lock:
            self._local_preferences[key] = value

        if not self._ensure_client():
            return True

        try:
            if self._dedicated_tables_available:
                self._client.table("friday_preferences").upsert(
                    {"key": key, "value": json.dumps(value) if not isinstance(value, str) else value, "category": category, "updated_at": now},
                    on_conflict="key",
                ).execute()
            else:
                payload = {
                    "session_id": "preference",
                    "message": {"key": key, "value": value, "category": category, "updated_at": now},
                    "created_at": now,
                }
                self._client.table("friday_memory").insert(payload).execute()
            return True
        except Exception as e:
            _logger.warning("Failed to save preference to Supabase: %s", e)
            return True

    def get_preference(self, key: str, default: Any = None) -> Any:
        with self._cache_lock:
            if key in self._local_preferences:
                return self._local_preferences[key]

        if not self._ensure_client():
            return default

        try:
            if self._dedicated_tables_available:
                resp = self._client.table("friday_preferences").select("value").eq("key", key).limit(1).execute()
                if resp.data:
                    raw = resp.data[0].get("value")
                    try:
                        return json.loads(raw)
                    except Exception:
                        return raw
            else:
                resp = (
                    self._client.table("friday_memory")
                    .select("message")
                    .eq("session_id", "preference")
                    .order("created_at", desc=True)
                    .limit(20)
                    .execute()
                )
                if resp.data:
                    for r in resp.data:
                        msg = r.get("message", {})
                        if isinstance(msg, dict) and msg.get("key") == key:
                            val = msg.get("value")
                            with self._cache_lock:
                                self._local_preferences[key] = val
                            return val
        except Exception as e:
            _logger.debug("Preference lookup error: %s", e)

        return default

    def get_all_preferences(self) -> Dict[str, Any]:
        result: Dict[str, Any] = {}
        if self._ensure_client():
            try:
                if self._dedicated_tables_available:
                    resp = self._client.table("friday_preferences").select("key, value").execute()
                    for r in (resp.data or []):
                        k = r.get("key")
                        v = r.get("value")
                        if k:
                            try:
                                result[k] = json.loads(v)
                            except Exception:
                                result[k] = v
                else:
                    resp = (
                        self._client.table("friday_memory")
                        .select("message")
                        .eq("session_id", "preference")
                        .order("created_at", desc=False)
                        .limit(100)
                        .execute()
                    )
                    for r in (resp.data or []):
                        msg = r.get("message", {})
                        if isinstance(msg, dict) and msg.get("key"):
                            result[msg["key"]] = msg.get("value")
            except Exception as e:
                _logger.warning("Fetch all preferences error: %s", e)

        with self._cache_lock:
            result.update(self._local_preferences)
            self._local_preferences.update(result)

        return result

    # ── Persistent Conversation History ─────────────────────────────────────

    def log_conversation_turn(
        self,
        user_text: str,
        assistant_reply: str,
        intent: str = "GENERAL",
        entities: Optional[Dict[str, Any]] = None,
    ) -> None:
        """Persist a completed conversation turn across sessions."""
        u_clean = str(user_text or "").strip()
        a_clean = str(assistant_reply or "").strip()
        if not u_clean or not a_clean:
            return

        now = datetime.datetime.now(datetime.timezone.utc)
        turn = {
            "user_text": u_clean,
            "assistant_reply": a_clean,
            "intent": intent,
            "entities": entities or {},
            "app_session_id": self._app_session_id,
            "created_at": now.isoformat(),
        }

        with self._cache_lock:
            if self._local_conversations:
                last = self._local_conversations[-1]
                if (
                    last.get("user_text") == u_clean
                    and last.get("assistant_reply") == a_clean
                ):
                    return
            self._local_conversations.append(turn)
            if len(self._local_conversations) > 100:
                self._local_conversations = self._local_conversations[-100:]

        if not self._ensure_client():
            return

        try:
            if self._dedicated_tables_available:
                self._client.table("friday_conversations").insert(turn).execute()
            else:
                payload = {
                    "session_id": "conversation",
                    "message": turn,
                    "created_at": now.isoformat(),
                }
                self._client.table("friday_memory").insert(payload).execute()
        except Exception as e:
            _logger.warning("Supabase conversation turn logging error: %s", e)

    def _fetch_all_conversation_turns(self, max_rows: int = 150) -> List[Dict[str, Any]]:
        """Combine local cache and Supabase persistent conversation history chronologically without duplicates."""
        combined: List[Dict[str, Any]] = []

        if self._ensure_client():
            try:
                if self._dedicated_tables_available:
                    resp = (
                        self._client.table("friday_conversations")
                        .select("*")
                        .order("created_at", desc=True)
                        .limit(max_rows)
                        .execute()
                    )
                    for r in (resp.data or []):
                        if r.get("user_text") and r.get("assistant_reply"):
                            combined.append(dict(r))
                else:
                    resp = (
                        self._client.table("friday_memory")
                        .select("message, created_at")
                        .eq("session_id", "conversation")
                        .order("created_at", desc=True)
                        .limit(max_rows)
                        .execute()
                    )
                    for r in (resp.data or []):
                        msg = r.get("message", {})
                        if isinstance(msg, dict) and msg.get("user_text") and msg.get("assistant_reply"):
                            item = dict(msg)
                            if not item.get("created_at") and r.get("created_at"):
                                item["created_at"] = r["created_at"]
                            combined.append(item)
            except Exception as e:
                _logger.warning("Failed to retrieve conversation turns from Supabase: %s", e)

        with self._cache_lock:
            combined.extend(dict(c) for c in self._local_conversations)

        # Sort chronologically ascending and deduplicate
        combined.sort(key=lambda x: str(x.get("created_at", "")))
        deduped: List[Dict[str, Any]] = []
        seen = set()
        for t in combined:
            ts_prefix = str(t.get("created_at", ""))[:19]
            key = (ts_prefix, str(t.get("user_text", "")).strip(), str(t.get("assistant_reply", "")).strip())
            if key not in seen:
                seen.add(key)
                deduped.append(t)

        return deduped

    def get_recent_conversation_turns(self, limit: int = 6) -> List[Dict[str, Any]]:
        """Return the most recent conversation turns across local and Supabase history."""
        turns = self._fetch_all_conversation_turns(max_rows=max(limit * 3, 30))
        return turns[-limit:] if limit > 0 else []

    def search_conversations(
        self,
        query: str,
        limit: int = 6,
        exclude_recent: int = 6,
    ) -> List[Dict[str, Any]]:
        """Search historical persistent conversations for relevant older context."""
        all_turns = self._fetch_all_conversation_turns(max_rows=150)
        if not all_turns:
            return []

        pool = all_turns[:-exclude_recent] if (exclude_recent > 0 and len(all_turns) > exclude_recent) else all_turns
        scored: List[Tuple[float, int, Dict[str, Any]]] = []
        for idx, t in enumerate(pool):
            combined_text = f"{t.get('user_text', '')} {t.get('assistant_reply', '')}"
            s = _score_text_match(query, combined_text)
            if s > 0:
                scored.append((s, idx, t))

        scored.sort(key=lambda item: (item[0], item[1]), reverse=True)
        top = [item[2] for item in scored[:limit]]
        # Present matched older turns in chronological order
        top.sort(key=lambda x: str(x.get("created_at", "")))
        return top

    # ── Action Audit History ────────────────────────────────────────────────

    def log_action(
        self,
        action_type: str,
        action_label: str,
        target: str = "",
        ok: bool = True,
        details: Optional[Dict[str, Any]] = None,
    ) -> None:
        """Audit log for dispatched actions."""
        now = datetime.datetime.now(datetime.timezone.utc).isoformat()
        entry = {
            "action_type": action_type,
            "action_label": action_label,
            "target": target,
            "ok": ok,
            "details": details or {},
            "created_at": now,
        }

        with self._cache_lock:
            self._local_actions.append(entry)

        if not self._ensure_client():
            return

        try:
            if self._dedicated_tables_available:
                self._client.table("friday_actions").insert(entry).execute()
            else:
                payload = {
                    "session_id": "action",
                    "message": entry,
                    "created_at": now,
                }
                self._client.table("friday_memory").insert(payload).execute()
        except Exception as e:
            _logger.debug("Supabase action logging error: %s", e)

    # ── Email Event Intelligence (72-hour TTL) ─────────────────────────────

    def log_email_event(
        self,
        sender: str,
        subject: str,
        snippet: str = "",
        category: str = "general",
        priority: str = "normal",
        message_id: str = "",
        body_text: str = "",
    ) -> None:
        """Store metadata for recognized incoming emails (72h retention)."""
        now = datetime.datetime.now(datetime.timezone.utc)
        expires_at = now + datetime.timedelta(hours=72)
        event = {
            "sender": sender,
            "subject": subject,
            "snippet": (body_text or snippet)[:600],
            "category": category,
            "priority": priority,
            "message_id": message_id,
            "created_at": now.isoformat(),
            "expires_at": expires_at.isoformat(),
        }

        with self._cache_lock:
            # Avoid duplicate entries in local cache
            dedup_key = message_id or f"{sender.lower()}|{subject.lower()}"
            if not any(
                (e.get("message_id") and e.get("message_id") == message_id)
                or (not message_id and f"{e.get('sender', '').lower()}|{e.get('subject', '').lower()}" == dedup_key)
                for e in self._local_emails
            ):
                self._local_emails.append(event)
                if len(self._local_emails) > 100:
                    self._local_emails = self._local_emails[-100:]

        if not self._ensure_client():
            return

        try:
            if self._dedicated_tables_available:
                db_row = {
                    "sender": sender,
                    "subject": subject,
                    "snippet": (body_text or snippet)[:600],
                    "category": category,
                    "priority": priority,
                    "created_at": now.isoformat(),
                    "expires_at": expires_at.isoformat(),
                }
                self._client.table("friday_email_events").insert(db_row).execute()
            else:
                payload = {
                    "session_id": "email_event",
                    "message": event,
                    "created_at": now.isoformat(),
                }
                self._client.table("friday_memory").insert(payload).execute()
        except Exception as e:
            _logger.debug("Supabase email event logging error: %s", e)

    def get_recent_email_events(
        self,
        limit: int = 10,
        category: Optional[str] = None,
        include_remote: bool = True,
    ) -> List[Dict[str, Any]]:
        """Retrieve non-expired email events from local cache and Supabase, newest first."""
        now_iso = datetime.datetime.now(datetime.timezone.utc).isoformat()
        collected: List[Dict[str, Any]] = []

        with self._cache_lock:
            for e in self._local_emails:
                exp = e.get("expires_at", "")
                if not exp or exp > now_iso:
                    collected.append(dict(e))

        if include_remote and self._ensure_client():
            try:
                if self._dedicated_tables_available:
                    resp = (
                        self._client.table("friday_email_events")
                        .select("*")
                        .gt("expires_at", now_iso)
                        .order("created_at", desc=True)
                        .limit(limit * 2)
                        .execute()
                    )
                    for r in (resp.data or []):
                        collected.append(r)
                else:
                    resp = (
                        self._client.table("friday_memory")
                        .select("message, created_at")
                        .eq("session_id", "email_event")
                        .order("created_at", desc=True)
                        .limit(limit * 2)
                        .execute()
                    )
                    for r in (resp.data or []):
                        msg = r.get("message", {})
                        if isinstance(msg, dict):
                            exp = msg.get("expires_at", "")
                            if not exp or exp > now_iso:
                                collected.append(msg)
            except Exception as e:
                _logger.debug("Supabase email retrieval fallback: %s", e)

        if category and category.lower() not in ("all", "general_all", ""):
            cat_l = category.lower()
            collected = [e for e in collected if str(e.get("category", "")).lower() == cat_l]

        # Sort newest first and deduplicate
        collected.sort(key=lambda x: str(x.get("created_at", "")), reverse=True)
        deduped: List[Dict[str, Any]] = []
        seen = set()
        for item in collected:
            key = item.get("message_id") or f"{str(item.get('sender', '')).lower()}|{str(item.get('subject', '')).lower()}"
            if key not in seen:
                seen.add(key)
                deduped.append(item)
                if len(deduped) >= limit:
                    break
        return deduped

    # ── 72-Hour Automatic Pruning / Cleanup ─────────────────────────────────

    def cleanup_expired_records(self) -> int:
        """Delete only explicitly temporary/expired records (never permanent preferences or persistent history)."""
        now_iso = datetime.datetime.now(datetime.timezone.utc).isoformat()
        deleted_count = 0

        # Clean local cache safely: only remove items with an explicit non-null expires_at <= now_iso
        with self._cache_lock:
            before_mem = len(self._local_memories)
            self._local_memories = [
                m for m in self._local_memories if not m.get("expires_at") or str(m.get("expires_at")) > now_iso
            ]
            deleted_count += before_mem - len(self._local_memories)

            before_email = len(self._local_emails)
            self._local_emails = [
                e for e in self._local_emails if not e.get("expires_at") or str(e.get("expires_at")) > now_iso
            ]
            deleted_count += before_email - len(self._local_emails)

        # Clean Supabase safely without touching preferences, persistent memories, conversations, or actions
        if self._ensure_client():
            try:
                cutoff = (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(hours=72)).isoformat()
                if self._dedicated_tables_available:
                    self._client.table("friday_email_events").delete().lt("expires_at", now_iso).execute()
                    self._client.table("friday_memory").delete().lt("expires_at", now_iso).execute()
                else:
                    # Only auto-expire temporary email_event rows; never blanket-delete preferences or conversations!
                    self._client.table("friday_memory").delete().eq("session_id", "email_event").lt("created_at", cutoff).execute()

                    # Also prune any temporary session_id='memory' items whose embedded expires_at has passed
                    resp = (
                        self._client.table("friday_memory")
                        .select("id, message")
                        .eq("session_id", "memory")
                        .lt("created_at", cutoff)
                        .limit(100)
                        .execute()
                    )
                    expired_mem_ids = [
                        r["id"]
                        for r in (resp.data or [])
                        if isinstance(r.get("message"), dict)
                        and r["message"].get("expires_at")
                        and str(r["message"]["expires_at"]) <= now_iso
                    ]
                    if expired_mem_ids:
                        self._client.table("friday_memory").delete().in_("id", expired_mem_ids).execute()
                        deleted_count += len(expired_mem_ids)
            except Exception as e:
                _logger.warning("Supabase cleanup error: %s", e)

        _logger.info("Memory cleanup completed. Removed %d expired temporary records.", deleted_count)
        return deleted_count


# Module-level singleton helper
memory = MemoryManager.get_instance()
