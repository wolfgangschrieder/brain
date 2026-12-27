import tempfile
import unittest
from pathlib import Path

from astra_brain.memory import MemoryStore


class MemoryStoreTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.store = MemoryStore(Path(self.temp.name) / "memory.db")
        self.store.initialize()

    def tearDown(self):
        self.temp.cleanup()

    def test_write_search_reopen(self):
        event = self.store.record_event("SQLite работает", source="owner")
        mid = self.store.remember(
            "ASTRA использует SQLite", event_ids=(event,), evidence_state="owner_confirmed"
        )
        self.assertEqual(self.store.search("SQLite")[0]["id"], mid)
        reopened = MemoryStore(self.store.path)
        self.assertEqual(reopened.get_memory(mid)["text"], "ASTRA использует SQLite")

    def test_provenance_required(self):
        with self.assertRaises(ValueError):
            self.store.remember("unattributed memory")

    def test_domain_isolation(self):
        eid = self.store.record_event("Факт", source="owner", domain="work")
        mid = self.store.remember("Секретное правило", event_ids=(eid,), domain="work")
        self.assertEqual(self.store.search("Секретное", domain="personal"), [])
        self.assertEqual(self.store.search("Секретное", domain="work")[0]["id"], mid)
        self.assertIsNone(self.store.get_memory(mid, domain="personal"))
        with self.assertRaises(ValueError):
            self.store.remember("Перекрёстная ссылка", event_ids=(eid,), domain="personal")

    def test_supersession(self):
        e1 = self.store.record_event("RAM 16 GB", source="owner")
        old = self.store.remember("RAM 16 GB", event_ids=(e1,))
        e2 = self.store.record_event("RAM 32 GB", source="owner")
        new = self.store.remember("RAM 32 GB", event_ids=(e2,), supersedes_id=old)
        self.assertEqual(self.store.get_memory(old)["status"], "superseded")
        self.assertEqual(self.store.get_memory(new)["supersedes_id"], old)
        self.assertEqual(self.store.search("RAM 16"), [])
        self.assertEqual(len(self.store.search("RAM 32")), 1)

    def test_disputed_not_returned(self):
        e = self.store.record_event("example", source="owner")
        m = self.store.remember("Сомнительный факт", event_ids=(e,))
        self.store.set_status(m, "disputed")
        self.assertEqual(self.store.search("Сомнительный"), [])

    def test_validation(self):
        e = self.store.record_event("source", source="owner")
        with self.assertRaises(ValueError):
            self.store.remember("x", category="wrong", event_ids=(e,))
        with self.assertRaises(ValueError):
            self.store.remember("x", event_ids=("unknown",))
        with self.assertRaises(ValueError):
            self.store.search("x", limit=0)

    def test_search_quotes_are_safe(self):
        e = self.store.record_event("source", source="owner")
        self.store.remember('Он сказал "здравствуй"', event_ids=(e,))
        self.assertEqual(len(self.store.search('"здравствуй"')), 1)


if __name__ == "__main__":
    unittest.main()
