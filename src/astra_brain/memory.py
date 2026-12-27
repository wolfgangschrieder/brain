"""Deterministic, model-independent SQLite memory store.

No external network access; callers own the data and must authorize its collection.
"""
from __future__ import annotations

from contextlib import closing
import json
import os
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

CATEGORIES = frozenset({
    "sensory", "working", "episodic", "semantic", "procedural",
    "autobiographical", "social", "prospective", "metacognitive",
})


def utcnow() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


def new_id() -> str:
    return str(uuid.uuid4())


class MemoryStore:
    """Explicit domain-scoped operations; no implicit cloud or LLM calls."""

    def __init__(self, path: str | Path | None = None):
        self.path = Path(path or os.environ.get("ASTRA_DB_PATH", "data/astra.db"))

    def connect(self) -> sqlite3.Connection:
        if not self.path.parent.exists():
            self.path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(self.path), timeout=10)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute("PRAGMA busy_timeout=10000")
        conn.execute("PRAGMA journal_mode=WAL")
        return conn

    def initialize(self) -> None:
        sql = Path(__file__).with_name("schema.sql").read_text(encoding="utf-8")
        with closing(self.connect()) as conn, conn:
            conn.executescript(sql)
            migration = conn.execute(
                "SELECT version FROM schema_migrations WHERE version=1"
            ).fetchone()
            if migration is None:
                # A database with v0.1 schema is now registered as migrated.
                conn.execute("INSERT INTO schema_migrations(version) VALUES(1)")

    @staticmethod
    def _row(row: sqlite3.Row | None) -> dict[str, Any] | None:
        return dict(row) if row is not None else None

    def record_event(
        self, content: str, *, source: str, domain: str = "personal",
        kind: str = "observation", metadata: dict[str, Any] | None = None,
        occurred_at: str | None = None,
    ) -> str:
        if not content.strip() or not source.strip() or not domain.strip():
            raise ValueError("content, source and domain must be nonempty")
        eid = new_id()
        now = utcnow()
        with closing(self.connect()) as conn, conn:
            conn.execute(
                """INSERT INTO events
                   (id,occurred_at,ingested_at,source,domain,kind,content,metadata_json)
                   VALUES (?,?,?,?,?,?,?,?)""",
                (eid, occurred_at or now, now, source, domain, kind, content,
                 json.dumps(metadata or {}, ensure_ascii=False)),
            )
            self._audit(conn, "create", "event", eid)
        return eid

    @staticmethod
    def _audit(conn: sqlite3.Connection, action: str, typ: str,
               ident: str, details: dict[str, Any] | None = None) -> None:
        conn.execute(
            "INSERT INTO audit_log(at,action,object_type,object_id,detail_json) VALUES(?,?,?,?,?)",
            (utcnow(), action, typ, ident, json.dumps(details or {}, ensure_ascii=False)),
        )

    def remember(
        self, text: str, *, category: str = "semantic", domain: str = "personal",
        event_ids: tuple[str, ...] = (), evidence_state: str = "unverified",
        confidence: float = 0.5, importance: float = 0.5,
        valid_from: str | None = None, valid_until: str | None = None,
        supersedes_id: str | None = None,
    ) -> str:
        if category not in CATEGORIES:
            raise ValueError(f"Unknown memory category: {category}")
        if not text.strip() or not domain.strip():
            raise ValueError("text and domain must be nonempty")
        if not event_ids:
            raise ValueError("at least one source event is required")
        mid = new_id()
        now = utcnow()
        with closing(self.connect()) as conn, conn:
            for eid in set(event_ids):
                row = conn.execute(
                    "SELECT domain FROM events WHERE id=?", (eid,)
                ).fetchone()
                if row is None or row["domain"] != domain:
                    raise ValueError("source event missing or from another domain")
            if supersedes_id:
                prev = conn.execute(
                    "SELECT * FROM memories WHERE id=?", (supersedes_id,)
                ).fetchone()
                if prev is None or prev["domain"] != domain or prev["status"] != "active":
                    raise ValueError("superseded memory missing, inactive or different domain")
            conn.execute(
                """INSERT INTO memories(id,category,text,domain,status,evidence_state,
                   confidence,importance,created_at,updated_at,valid_from,valid_until,supersedes_id)
                   VALUES (?,?,?,?, 'active', ?, ?, ?, ?, ?, ?, ?, ?)""",
                (mid, category, text, domain, evidence_state, confidence, importance,
                 now, now, valid_from, valid_until, supersedes_id),
            )
            for eid in set(event_ids):
                conn.execute(
                    "INSERT INTO memory_sources(memory_id,event_id) VALUES(?,?)", (mid, eid)
                )
            if supersedes_id:
                conn.execute(
                    "UPDATE memories SET status='superseded',updated_at=? WHERE id=?",
                    (now, supersedes_id),
                )
            self._audit(conn, "create", "memory", mid, {"supersedes": supersedes_id})
        return mid

    def get_memory(self, memory_id: str, *, domain: str = "personal") -> dict[str, Any] | None:
        with closing(self.connect()) as conn, conn:
            row = conn.execute(
                "SELECT * FROM memories WHERE id=? AND domain=?", (memory_id, domain)
            ).fetchone()
        return self._row(row)

    def search(self, query: str, *, domain: str = "personal",
               limit: int = 10) -> list[dict[str, Any]]:
        """FTS5 BM25 ranked active memories in exactly one authorized domain."""
        if not query.strip():
            return []
        if not 1 <= limit <= 100:
            raise ValueError("limit must be 1..100")
        # FTS5 MATCH is an expression language. Quote the user's words as a
        # literal phrase to avoid syntax surprises and operator injection.
        phrase = '"' + query.replace('"', '""') + '"'
        with closing(self.connect()) as conn, conn:
            rows = conn.execute(
                """SELECT m.*, bm25(memories_fts) AS rank
                   FROM memories_fts
                   JOIN memories m ON m.rowid=memories_fts.rowid
                   WHERE memories_fts MATCH ?
                     AND m.domain=? AND m.status='active'
                   ORDER BY rank, m.updated_at DESC LIMIT ?""",
                (phrase, domain, limit),
            ).fetchall()
        return [dict(row) for row in rows]

    def set_status(self, memory_id: str, status: str, *, domain: str = "personal") -> None:
        if status not in {"active", "superseded", "disputed", "archived", "deleted"}:
            raise ValueError("invalid status")
        with closing(self.connect()) as conn, conn:
            result = conn.execute(
                "UPDATE memories SET status=?,updated_at=? WHERE id=? AND domain=?",
                (status, utcnow(), memory_id, domain),
            )
            if result.rowcount != 1:
                raise KeyError(memory_id)
            self._audit(conn, "status", "memory", memory_id, {"status": status})

    def event(self, event_id: str, *, domain: str = "personal") -> dict[str, Any] | None:
        with closing(self.connect()) as conn, conn:
            row = conn.execute(
                "SELECT * FROM events WHERE id=? AND domain=?", (event_id, domain)
            ).fetchone()
        return self._row(row)
