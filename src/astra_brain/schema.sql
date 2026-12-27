PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS schema_migrations (
    version INTEGER PRIMARY KEY,
    applied_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);

CREATE TABLE IF NOT EXISTS events (
    id TEXT PRIMARY KEY,
    occurred_at TEXT NOT NULL,
    ingested_at TEXT NOT NULL,
    source TEXT NOT NULL,
    domain TEXT NOT NULL DEFAULT 'personal',
    kind TEXT NOT NULL DEFAULT 'observation',
    content TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}',
    CHECK (length(trim(content)) > 0)
);

CREATE INDEX IF NOT EXISTS idx_events_domain_time ON events(domain, occurred_at DESC);

CREATE TABLE IF NOT EXISTS memories (
    id TEXT PRIMARY KEY,
    category TEXT NOT NULL CHECK (category IN (
      'sensory','working','episodic','semantic','procedural',
      'autobiographical','social','prospective','metacognitive'
    )),
    text TEXT NOT NULL CHECK (length(trim(text)) > 0),
    domain TEXT NOT NULL DEFAULT 'personal',
    status TEXT NOT NULL DEFAULT 'active' CHECK (status IN
      ('active','superseded','disputed','archived','deleted')),
    evidence_state TEXT NOT NULL DEFAULT 'unverified' CHECK (evidence_state IN
      ('unverified','corroborated','owner_confirmed','hypothesis')),
    confidence REAL NOT NULL DEFAULT 0.5 CHECK (confidence BETWEEN 0 AND 1),
    importance REAL NOT NULL DEFAULT 0.5 CHECK (importance BETWEEN 0 AND 1),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    valid_from TEXT,
    valid_until TEXT,
    supersedes_id TEXT REFERENCES memories(id) ON DELETE SET NULL,
    CHECK (valid_until IS NULL OR valid_from IS NULL OR valid_until >= valid_from)
);

CREATE INDEX IF NOT EXISTS idx_memories_domain_status ON memories(domain,status,updated_at DESC);
CREATE INDEX IF NOT EXISTS idx_memories_category ON memories(category,status);

CREATE TABLE IF NOT EXISTS memory_sources (
    memory_id TEXT NOT NULL REFERENCES memories(id) ON DELETE CASCADE,
    event_id TEXT NOT NULL REFERENCES events(id) ON DELETE RESTRICT,
    PRIMARY KEY (memory_id,event_id)
);

CREATE TABLE IF NOT EXISTS audit_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    at TEXT NOT NULL,
    action TEXT NOT NULL,
    object_type TEXT NOT NULL,
    object_id TEXT NOT NULL,
    detail_json TEXT NOT NULL DEFAULT '{}'
);

CREATE VIRTUAL TABLE IF NOT EXISTS memories_fts USING fts5(
    text, content='memories', content_rowid='rowid', tokenize='unicode61'
);

CREATE TRIGGER IF NOT EXISTS memories_ai AFTER INSERT ON memories BEGIN
    INSERT INTO memories_fts(rowid,text) VALUES (new.rowid,new.text);
END;
CREATE TRIGGER IF NOT EXISTS memories_ad AFTER DELETE ON memories BEGIN
    INSERT INTO memories_fts(memories_fts,rowid,text)
    VALUES ('delete',old.rowid,old.text);
END;
CREATE TRIGGER IF NOT EXISTS memories_au AFTER UPDATE OF text ON memories BEGIN
    INSERT INTO memories_fts(memories_fts,rowid,text)
    VALUES ('delete',old.rowid,old.text);
    INSERT INTO memories_fts(rowid,text) VALUES (new.rowid,new.text);
END;
