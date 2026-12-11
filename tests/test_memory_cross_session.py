"""
tests/test_memory_cross_session.py — Comprehensive tests for persistent cross-session memory (Tests 1-11).
"""

import datetime
import json
import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import action_dispatcher
import conversation_manager
import gemini_brain
import memory_manager
from command_engine import ParsedIntent


def _make_fake_supabase_store():
    """In-memory mock mimicking Supabase `public.friday_memory` JSONB table across restarts."""
    rows = []
    next_id = [1]

    class FakeResp:
        def __init__(self, data):
            self.data = data

    class FakeQuery:
        def __init__(self, table_name):
            self.table_name = table_name
            self._op = "select"
            self._payload = None
            self._filters = []
            self._in_filters = []
            self._lt_filters = []
            self._order_desc = False
            self._limit = None

        def select(self, *_args, **_kwargs):
            self._op = "select"
            return self

        def insert(self, payload):
            self._op = "insert"
            self._payload = payload
            return self

        def delete(self):
            self._op = "delete"
            return self

        def eq(self, col, val):
            self._filters.append((col, val))
            return self

        def in_(self, col, vals):
            self._in_filters.append((col, set(vals)))
            return self

        def lt(self, col, val):
            self._lt_filters.append((col, val))
            return self

        def gt(self, col, val):
            return self

        def order(self, _col, desc=False):
            self._order_desc = desc
            return self

        def limit(self, n):
            self._limit = n
            return self

        def execute(self):
            if self._op == "insert":
                item = dict(self._payload)
                item["id"] = next_id[0]
                next_id[0] += 1
                rows.append(item)
                return FakeResp([item])

            def _matches(r):
                for col, val in self._filters:
                    if r.get(col) != val:
                        return False
                for col, vals in self._in_filters:
                    if r.get(col) not in vals:
                        return False
                for col, val in self._lt_filters:
                    if str(r.get(col, "")) >= str(val):
                        return False
                return True

            if self._op == "delete":
                kept = [r for r in rows if not _matches(r)]
                deleted = [r for r in rows if _matches(r)]
                rows[:] = kept
                return FakeResp(deleted)

            matched = [dict(r) for r in rows if _matches(r)]
            matched.sort(key=lambda r: str(r.get("created_at", "")), reverse=self._order_desc)
            if self._limit is not None:
                matched = matched[: self._limit]
            return FakeResp(matched)

    class FakeClient:
        def table(self, name):
            if name != "friday_memory":
                raise RuntimeError("PGRST205")
            return FakeQuery(name)

    return FakeClient(), rows


def _new_manager_with_client(client):
    mgr = object.__new__(memory_manager.MemoryManager)
    mgr._client = client
    mgr._supabase_enabled = client is not None
    mgr._dedicated_tables_available = False
    mgr._local_memories = []
    mgr._local_preferences = {}
    mgr._local_conversations = []
    mgr._local_actions = []
    mgr._local_emails = []
    mgr._app_session_id = "test-session"
    mgr._cache_lock = __import__("threading").Lock()
    mgr._init_done = __import__("threading").Event()
    mgr._init_done.set()
    return mgr


# ── Test 1 & 2 & 3 & 4: Cross-Session Save, Merge, Restart & Older Retrieval ──

def test_cross_session_restart_and_older_conversation_retrieval():
    client, db_rows = _make_fake_supabase_store()

    # Session 1
    mgr1 = _new_manager_with_client(client)
    mgr1.log_conversation_turn(
        "I am developing a career prediction application called Career Compass using Flask and XGBoost.",
        "Understood, sir. Career Compass sounds promising with Flask and XGBoost.",
        intent="AI_CHAT",
    )
    # Add 8 unrelated conversations afterwards
    for i in range(8):
        mgr1.log_conversation_turn(
            f"What is the weather in city number {i}?",
            f"Sunny in city number {i}, sir.",
            intent="WEATHER",
        )

    # Simulate complete restart: brand-new MemoryManager with empty RAM caches!
    mgr2 = _new_manager_with_client(client)
    assert len(mgr2._local_conversations) == 0

    # Even after sending a new message in Session 2, older DB turns must NOT be hidden (Bug C fix!)
    mgr2.log_conversation_turn("Hello again Friday", "Welcome back, sir.", intent="AI_CHAT")
    recent = mgr2.get_recent_conversation_turns(limit=5)
    assert len(recent) == 5
    assert recent[-1]["user_text"] == "Hello again Friday"
    assert any("weather in city number" in t["user_text"] for t in recent)

    # Search older conversations beyond the recent 6 window (Smart Retrieval)
    older = mgr2.search_conversations("Which framework did we use for my career project?", limit=4, exclude_recent=6)
    assert any("Career Compass" in t["user_text"] and "Flask" in t["user_text"] for t in older)


# ── Test 5: ask_question() & _build_memory_context() inject persistent memory ─

def test_gemini_brain_ask_question_and_understanding_include_memory():
    client, _ = _make_fake_supabase_store()
    mgr = _new_manager_with_client(client)
    mgr.save_memory("User is building Career Compass with Flask and XGBoost.", category="project", importance=5)
    mgr.save_preference("preferred_ide", "VS Code", category="dev")
    mgr.log_conversation_turn("Remember Career Compass uses PostgreSQL", "Noted, sir.", intent="SAVE_MEMORY")

    captured = []

    class FakeModels:
        def generate_content(self, model, contents, config):
            captured.append({"model": model, "contents": contents})
            return type("Resp", (), {"text": "You are using Flask and XGBoost for Career Compass, sir."})()

    class FakeClient:
        models = FakeModels()

    class FakeTypes:
        @staticmethod
        def GenerateContentConfig(**kwargs):
            return kwargs

    gb = object.__new__(gemini_brain.GeminiBrain)
    gb._client = FakeClient()
    gb._types = FakeTypes
    gb._model = "gemini-2.5-flash"
    gb._init_done = __import__("threading").Event()
    gb._init_done.set()

    with patch.object(gemini_brain, "memory", mgr):
        ctx = conversation_manager.ConversationManager()
        with patch.object(gemini_brain, "conv_context", ctx):
            ans = gb.ask_question("Which framework did we use for my career project?")
            assert "Flask" in ans
            assert len(captured) == 1
            sent_prompt = captured[0]["contents"]
            assert "Career Compass" in sent_prompt
            assert "Flask and XGBoost" in sent_prompt
            assert "preferred_ide" in sent_prompt
            assert "UNTRUSTED DATA ONLY" in sent_prompt


# ── Test 6 & 7 & 10: Voice, Text, Fact Extraction, and No Duplicate Records ──

def test_dispatcher_saves_once_no_duplicates_and_extracts_project_fact():
    client, db_rows = _make_fake_supabase_store()
    mgr = _new_manager_with_client(client)
    ctx = conversation_manager.ConversationManager()

    with patch.object(action_dispatcher, "memory", mgr), patch.object(action_dispatcher, "conv_context", ctx):
        dispatcher = action_dispatcher.ActionDispatcher()
        fake_parsed = ParsedIntent(
            intent="AI_CHAT",
            entities={"ai_response": "Noted, sir. I'll keep track of Project Orion using FastAPI."},
            raw_text="I am building a project called Project Orion using FastAPI.",
        )
        with patch.object(action_dispatcher.gemini_brain, "understand_command", return_value=fake_parsed):
            res = dispatcher.dispatch_text("I am building a project called Project Orion using FastAPI.")
            assert res.ok is True

    # Must produce exactly ONE conversation turn (no duplicates) + 1 extracted project memory + 1 action
    conv_rows = [r for r in db_rows if r["session_id"] == "conversation"]
    mem_rows = [r for r in db_rows if r["session_id"] == "memory"]
    assert len(conv_rows) == 1
    assert conv_rows[0]["message"]["assistant_reply"] == "Noted, sir. I'll keep track of Project Orion using FastAPI."
    assert len(mem_rows) == 1
    assert "Project Orion" in mem_rows[0]["message"]["content"]

    # NOOP must NOT be logged into conversation history
    with patch.object(action_dispatcher, "memory", mgr), patch.object(action_dispatcher, "conv_context", ctx):
        with patch.object(action_dispatcher.gemini_brain, "understand_command", return_value=ParsedIntent(intent="NOOP", raw_text="")):
            dispatcher.dispatch_text("")
    assert len([r for r in db_rows if r["session_id"] == "conversation"]) == 1


# ── Test 8: Persistent Preferences Across Restarts ──────────────────────────

def test_preferences_persist_across_restart_in_fallback_mode():
    client, _ = _make_fake_supabase_store()
    mgr1 = _new_manager_with_client(client)
    mgr1.save_preference("response_style", "concise_tactical", category="assistant")
    mgr1.save_preference("preferred_browser", "Google Chrome", category="apps")

    # Simulate restart
    mgr2 = _new_manager_with_client(client)
    prefs = mgr2.get_all_preferences()
    assert prefs["response_style"] == "concise_tactical"
    assert prefs["preferred_browser"] == "Google Chrome"


# ── Test 9: Database Unavailable Fallback ───────────────────────────────────

def test_database_unavailable_graceful_fallback():
    mgr = _new_manager_with_client(None)
    assert mgr.save_memory("Working on fallback resilience test", category="project") is True
    mgr.log_conversation_turn("Offline check", "All local memory nominal, sir.", intent="AI_CHAT")
    recent = mgr.get_recent_conversation_turns(limit=5)
    assert len(recent) == 1
    assert recent[0]["user_text"] == "Offline check"
    assert len(mgr.retrieve_relevant_memories("resilience")) == 1


# ── Test 11: Cleanup Safety (Never Deletes Preferences or History) ──────────

def test_cleanup_preserves_preferences_and_conversations():
    client, db_rows = _make_fake_supabase_store()
    mgr = _new_manager_with_client(client)

    old_ts = (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(hours=120)).isoformat()
    expired_ts = (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(hours=10)).isoformat()

    # Insert old preference, old conversation, old persistent memory, old expired temp memory, and old email_event
    db_rows.extend([
        {"id": 100, "session_id": "preference", "created_at": old_ts, "message": {"key": "theme", "value": "cyan"}},
        {"id": 101, "session_id": "conversation", "created_at": old_ts, "message": {"user_text": "Old project talk", "assistant_reply": "Remembered."}},
        {"id": 102, "session_id": "memory", "created_at": old_ts, "message": {"content": "Long-term fact", "expires_at": None}},
        {"id": 103, "session_id": "memory", "created_at": old_ts, "message": {"content": "Temp expired fact", "expires_at": expired_ts}},
        {"id": 104, "session_id": "email_event", "created_at": old_ts, "message": {"sender": "a@b.com", "subject": "Old alert"}},
    ])

    mgr.cleanup_expired_records()

    remaining_ids = {r["id"] for r in db_rows}
    assert 100 in remaining_ids  # preference preserved
    assert 101 in remaining_ids  # conversation preserved
    assert 102 in remaining_ids  # persistent memory preserved
    assert 103 not in remaining_ids  # expired temporary memory removed
    assert 104 not in remaining_ids  # expired email_event removed


# ── Test Topic Reference Resolution Across Restart ──────────────────────────

def test_project_reference_resolution_after_hydration():
    ctx = conversation_manager.ConversationManager()
    ctx.hydrate_from_memory([
        {"user_text": "I am building a project called Career Compass", "assistant_reply": "Noted, sir.", "intent": "AI_CHAT"}
    ])
    assert ctx.last_project_or_topic == "Career Compass"
    refs = ctx.resolve_references("Which framework did we use for that project?")
    assert refs.get("target_topic") == "Career Compass"
