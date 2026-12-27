# ASTRA BRAIN — MNEMOSYNE · Architecture Decision Record 0001

**Stage:** v0.1 foundation. **Language:** Russian. **Status:** implemented subset.

## 1. Stable brain, replaceable intelligence

ASTRA BRAIN owns persistent identity, episodes, facts, goals and future procedures. LLM adapters do not own the database and must return validated candidate operations. The brain validates schema, provenance, scope, validity and permissions before recording a fact. Model output never becomes a confirmed fact solely because the model produced it.

## 2. Nine logical memory categories

| Category | Purpose |
|---|---|
| sensory | Allowed input observations (normally an event, not permanent memory) |
| working | Task-local active context (future expiry policy) |
| episodic | Events and experiences |
| semantic | Facts, rules, knowledge |
| procedural | Approved instructions and reusable methods |
| autobiographical | ASTRA's own verified history |
| social | People and relationships, only with permission |
| prospective | Commitments and future intentions |
| metacognitive | Known model limitations, failure patterns, evaluation results |

The categories are logical tags, not separate database servers. `events` carries raw observations; `memories` carries explicit assertions and links to `events`.

## 3. Record invariants

- Each memory has at least one source event in the same access domain.
- Each memory has `category`, `status`, `evidence_state`, `confidence`, `importance`.
- `supersedes_id` points to a prior memory in the same domain; older versions remain for auditing.
- `valid_from` and `valid_until` represent claims' validity, not ingestion time.
- `created_at` and `updated_at` represent storage time.
- Searching only returns active memories scoped to an explicit domain.
- Provenance is not permission: source ownership and consent must be enforced before ingestion.

## 4. Operations

1. **ENCODE:** authorized input -> `events` -> candidate assertion -> validation -> `memories` + `memory_sources`.
2. **RECALL:** literal FTS5 query -> domain/status filtering -> BM25 rank -> evidence inspection -> bounded context.
3. **REVISE:** append new assertion and link `supersedes_id`; old becomes `superseded`. For competing evidence, mark as `disputed` until adjudicated.
4. **FORGET (future):** explicit deletion policy for source content, derived memories, indexes, backups and remote copies. Current `deleted` status is **soft suppression, not secure erasure**.
5. **CONSOLIDATE (future):** summarize verified related episodes, retaining all underlying provenance; never silently upgrade model inference to a fact.
6. **LEARN (future):** validated outcomes -> candidate procedure -> bounded test -> approved playbook.

## 5. Why SQLite

One application, one writer at a time, local OS. SQLite WAL, FTS5, versioned schema and backups give an inexpensive foundation. No graph DB, distributed task broker or large embedding server at this stage. Later semantic retrieval may use compact multilingual embeddings on CPU with opt-in indexing.

## 6. Security limits

**The repository is public.** All real owner data, ticketing records, credentials, private messages, raw screenshots, memory databases and backups stay outside Git. The prototype's domain filter is a *logical separation*, **not an authorization boundary**. Before connecting untrusted users/tools, implement authenticated principal-to-domain authorization and explicit read/write policies. Encrypt sensitive local files via supported OS/disk facilities and constrain cloud export. A model must not be able to grant itself permissions.

## 7. Source inspiration (not code dependencies)

- ACT-R: declarative/procedural distinction, bounded buffers and retrieval.
- Soar: problem-solving cycles and semantic/episodic memory.
- LIDA: attention and cognitive-cycle organization.
- Mem0: extraction and consolidation of selective long-term memories.
- Letta: separation of current working context and archival memory.
- Graphiti: temporal entity relations, source provenance and recency.

No external system is copied wholesale. See original projects and technical documentation before extending this prototype.

## 8. Acceptance criteria for v0.1

- Fresh initialization works offline.
- Facts survive a new process invocation.
- Source events remain addressable.
- FTS5 indexes insert/update correctly.
- Superseded or disputed facts are not returned by standard recall.
- Cross-domain source references are rejected.
- Local tests run without an API key or an LLM.

## 9. Next milestones

v0.2: migration runner, exact source lookup, temporal query filtering, ACL, delete/export.

v0.3: optional LM Studio JSON candidate extraction, validator, retry queue, privacy gate.

v0.4: relations/temporal graph in SQLite, multi-stage retrieval and relevance evaluation.

v0.5: consolidation and verified playbooks with reversible decisions.
