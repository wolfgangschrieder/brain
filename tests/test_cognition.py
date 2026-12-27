from contextlib import closing
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from urllib.error import URLError

from astra_brain.cognition import (
    CognitiveCycle, ContextBuilder, validate_candidates, size, MAX_CONTEXT_BYTES,
)
from astra_brain.intelligence import LMStudioAdapter, IntelligenceError
from astra_brain.memory import MemoryStore


class FakeModel:
    def __init__(self, outputs):
        self.outputs = iter(outputs)
        self.calls = []

    def complete(self, messages, *, max_tokens, temperature):
        self.calls.append((messages, max_tokens))
        result = next(self.outputs)
        if isinstance(result, Exception):
            raise result
        return result


class CognitiveTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.store = MemoryStore(Path(self.temp.name) / "memory.db")
        self.store.initialize()

    def test_persistent_cycle_and_source(self):
        msg = "Я изучаю астрономию."
        model = FakeModel(["Хорошо.", json.dumps([{"quote": msg, "category": "semantic"}])])
        result = CognitiveCycle(self.store, model).turn(msg)
        self.assertEqual(result.answer, "Хорошо.")
        self.assertEqual(len(result.memory_ids), 1)
        mid = result.memory_ids[0]
        self.assertEqual(self.store.get_memory(mid)["evidence_state"], "unverified")
        self.assertEqual(self.store.event(result.event_id)["content"], msg)
        with closing(self.store.connect()) as conn:
            self.assertEqual(conn.execute("SELECT event_id FROM memory_sources WHERE memory_id=?", (mid,)).fetchone()[0], result.event_id)
        reopened = MemoryStore(self.store.path)
        reopened.initialize()
        model2 = FakeModel(["Астрономия.", "[]"])
        CognitiveCycle(reopened, model2).turn("Что я изучаю?")
        self.assertIn(msg, str(model2.calls[0][0]))
        self.assertIn("Хорошо.", str(model2.calls[0][0]))
        self.assertEqual(model2.calls[0][0][-1]["content"], "Что я изучаю?")

    def test_duplicate_and_no_extract(self):
        msg = "Мне нравится физика."
        raw = json.dumps([{"quote": msg, "category": "semantic"}])
        c = CognitiveCycle(self.store, FakeModel(["ok", raw, "ok", raw]))
        self.assertEqual(len(c.turn(msg).memory_ids), 1)
        self.assertEqual(c.turn(msg).memory_ids, ())
        fake = FakeModel(["ok"])
        self.assertEqual(CognitiveCycle(self.store, fake, auto_extract=False).turn("ещё").memory_ids, ())
        self.assertEqual(len(fake.calls), 1)

    def test_invalid_extraction(self):
        for raw in ["not JSON", "{}", '[{"quote":"invented","category":"semantic"}]',
                    '[{"quote":"Факт","category":[]}]',
                    '[{"quote":"Факт","category":"semantic","confidence":1}]',
                    '[{"quote":"Факт","category":"procedural"}]']:
            self.assertEqual(validate_candidates(raw, "Факт"), [])
        self.assertEqual(validate_candidates('[{"quote":"Факт","category":"semantic"}]', "Факт пароль: abc"), [])

    def test_extraction_failure_keeps_answer(self):
        model = FakeModel(["ответ", IntelligenceError("failed")])
        r = CognitiveCycle(self.store, model).turn("Привет")
        self.assertEqual(r.answer, "ответ")
        self.assertTrue(r.extraction_warning)
        with closing(self.store.connect()) as conn:
            self.assertEqual(conn.execute("SELECT count(*) FROM events WHERE kind='chat_assistant'").fetchone()[0], 1)

    def test_generation_failure_preserves_user_event(self):
        with self.assertRaises(IntelligenceError):
            CognitiveCycle(self.store, FakeModel([IntelligenceError("failed")])).turn("Привет")
        with closing(self.store.connect()) as conn:
            self.assertEqual(conn.execute("SELECT count(*) FROM events WHERE kind='chat_user'").fetchone()[0], 1)
            self.assertEqual(conn.execute("SELECT count(*) FROM events WHERE kind='chat_assistant'").fetchone()[0], 0)

    def test_domain_and_context_limit(self):
        e = self.store.record_event("PRIVATE", source="owner", domain="work")
        self.store.remember("PRIVATE", domain="work", event_ids=(e,))
        self.store.record_event("PRIVATE_HISTORY", source="owner", domain="work", kind="chat_user")
        for _ in range(15):
            self.store.record_event("я" * 2000, source="owner", kind="chat_user")
        messages = ContextBuilder(self.store).build("PRIVATE")
        self.assertNotIn("PRIVATE_HISTORY", str(messages))
        self.assertEqual(str(messages).count("PRIVATE"), 1)
        self.assertLessEqual(size(messages), MAX_CONTEXT_BYTES)

    def test_expired_memory_excluded_and_existing_database_compatible(self):
        e = self.store.record_event("Старое", source="owner")
        old = self.store.remember("Старое", event_ids=(e,), valid_until="2000-01-01")
        e2 = self.store.record_event("Новое", source="owner")
        new = self.store.remember("Новое", event_ids=(e2,), evidence_state="owner_confirmed")
        self.store.initialize()
        messages = ContextBuilder(self.store).build("Старое")
        self.assertNotIn(old, str(messages))
        self.assertIn(new, str(messages))
        self.assertIsNotNone(self.store.get_memory(old))

    def test_secret_and_input_bound(self):
        for s in ["", "я" * 3000, "пароль: example"]:
            with self.assertRaises(ValueError):
                CognitiveCycle(self.store, FakeModel([])).turn(s)


class AdapterTests(unittest.TestCase):
    def test_local_only(self):
        for url in ["https://example.com/v1", "http://192.168.1.1/v1", "http://localhost/v1?x=1",
                    "http://user@localhost/v1", "http://localhost/other"]:
            with self.assertRaises(ValueError):
                LMStudioAdapter(url)

    def test_request_and_response(self):
        adapter = LMStudioAdapter()
        with patch.object(adapter.opener, "open") as mock:
            mock.return_value.__enter__.return_value.read.return_value = json.dumps({
                "choices": [{"finish_reason": "stop", "message": {"content": "READY", "reasoning_content": "private"}}]
            }).encode()
            prompt = [{"role": "user", "content": "test"}]
            self.assertEqual(adapter.complete(prompt), "READY")
            request = mock.call_args.args[0]
            self.assertEqual(request.full_url, "http://localhost:1234/v1/chat/completions")
            payload = json.loads(request.data)
            self.assertEqual(payload["model"], "qwen3-8b")
            self.assertTrue(payload["messages"][0]["content"].endswith("/no_think"))
            self.assertEqual(prompt[0]["content"], "test")

    def test_connection_error(self):
        adapter = LMStudioAdapter()
        with patch.object(adapter.opener, "open", side_effect=URLError("test")):
            with self.assertRaises(IntelligenceError):
                adapter.complete([{"role": "user", "content": "test"}])
