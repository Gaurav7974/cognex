# Cognex MCP reference

The server exposes eight tools by default. Restart the client after upgrading so it refreshes its tool list. The previous trust, audit, planning, replication, sync, transcript extraction, maintenance and search aliases are absent from MCP dispatch. Calls to retired names fail. Python and CLI capabilities have their own entry points.

| Tool | Inputs | Result |
|---|---|---|
| `cognex_start_session` | Unique `session_id` and a stable `project` | Previous summary, open questions, compact project memories and active arc when available |
| `cognex_end_session` | `summary`, optional `key_decisions`, `tools_used`, `errors`, `input_tokens`, `output_tokens` | Saved session ID and progress |
| `memory_add` | `content`, optional `memory_type`, `project`, `context`, `scope`, `tags`, `supersedes` | Persisted memory ID. Identical active content in a project reuses its ID |
| `recall` | Optional `query`, `kind`, `detail`, `filters`, `limit` or exact `source_id` | Ranked hits with kind and ID. Defaults to eight snippets, up to 50 hits |
| `note_reasoning` | `kind` of decision, rejection, assumption, constraint or question, plus `content`, optional `project` and `refs` | Decision, unit or question ID. Include the reason in the text of a rejection |
| `question_resolve` | `question_id` and `answer_ref` | Closes a question with a saved answer from the same project |
| `handoff_create` | `project`, `goal_stack`, optional `in_flight_ops`, `notes`, `prior_baseline` | Signed snapshot and its serialized JSON |
| `handoff_resume` | `manifest_json` copied from `serialized` | Verification status and briefing using the installation's signing key |

## How search works

- **Memories.** SQLite FTS5 indexes whole records and passages. The search combines BM25 matches by parent memory, so multiple passages from one record share a result slot. Project filters apply before the result limit. A substring fallback can produce a different order.
- **Decisions and rejections.** The ledger ignores punctuation and common English question words. It ranks records by the count of distinct shared terms across context, reasoning, tool name and alternatives. More recent entries win ties. A single matching term can return an unrelated record. Check the source by ID, especially for broad questions. Queries without any shared terms can miss paraphrases. This path scans the scoped ledger and does not use the memory FTS index.
- **Context size.** Start with `detail=ids` or `detail=snippets` and request full text selectively. `max_tokens` uses an estimate based on UTF-8 bytes. Your model’s tokenizer and the MCP response envelope can change the actual cost.
- **Concurrency.** SQLite uses a write-ahead log. Readers can work alongside a writer, but writes still serialize. Under sustained contention a write can time out. Check the saved ID before retrying.

## Retrieval and corrections

Use `filters.project` for repository-specific recall. When startup returns a `session_handle`, pass it to `memory_add`, `recall`, `note_reasoning` and `cognex_end_session`. A legacy initialized connection can use its active session. The CLI project sets a default. Without any of these, searches can span projects. A project label filters results and provides no access control.

Search by `kind` of memory, unit, decision or all. Choose `detail` of ids, snippets or full. For exact lookup pass the hit's `kind`, its ID in `source_id`, and the original project filter. Omit query, tags and type during exact lookup. Unit status describes verification. Treat assumptions as claims to check. A rejection is stored in the decision ledger. A question appears in session startup and handoff.

To correct a memory, pass the old memory ID in `supersedes` with explicit project and complete replacement content and metadata. Current searches exclude the old record. Exact lookup retains its history and returns `superseded_by`. A competing correction fails if another writer has already replaced that version. Read the current record and reconcile the differences. This mechanism applies to memory records. Ledger notes and units use separate storage.

For the current version of an old citation use `kind=memory`, `source_id`, `resolve_current=true` and a project. For time travel use memory search without a source ID. Set `valid_at` for the effective date and `known_at` to restrict what had been recorded then. Write inclusive `valid_from` and optional exclusive `valid_to` in ISO 8601. Use UTC for clarity. Keep effective dates in order when correcting.

Choose episodic for an event, semantic for a stable fact, procedural for a workflow and decision for a correctable choice. Use `note_reasoning` for the decision ledger. For memory searches `filters.type` restricts the memory type. Use `max_tokens` of at least 64 on recall. The estimate uses four UTF-8 bytes per token of compact result JSON. When complete hits cannot fit, `budget_limited` signals truncation. Try ids first, then snippets, then full for a selected source.

### Evidence search

For a question that needs multiple memories, set `evidence=true` with a non-empty query, `kind=memory` and a project. A session handle can supply the project. This is optional and uses the existing SQLite indexes. It examines up to four times the requested number of candidates, capped at 50, and favors complementary terms and exact identifiers. For a query containing a compound identifier such as `api-7`, a prefix match such as `api-70` alone is insufficient.

When saving a direct answer, include `reply-<parent memory ID>` in its tags. An optional `speaker-<name>` tag identifies the author for ranking. Use a single word for the name. These are retrieval hints, not identity verification. Save the tags on the first write because repeating active content may reuse its ID. Supply links only for known relationships. Cognex does not collect surrounding messages automatically.

For example, given a saved question about the billing rollout, use its real ID in place of `abc123def456` in this `memory_add` request.

```json
{"project":"payments","content":"Mira chose Dublin.","tags":["reply-abc123def456","speaker-mira"]}
```

Retrieve the question and the answer together using `recall`.

```json
{"kind":"memory","filters":{"project":"payments"},"query":"billing rollout","evidence":true,"limit":5,"max_tokens":512}
```

Evidence search follows at most one reply for each of the first two selected sources. The same project, type, tag and time restrictions apply. Replies count toward the limit. To correct a linked answer, carry over the relevant reply tag to its replacement.

`term_coverage` measures literal query terms present in the returned text after the byte budget is applied. The possible values are `all`, `partial`, `none` and `ids_only`. Even complete lexical coverage cannot establish that the answer is true. Inspect the cited records before relying on them. When evidence is missing, request a fuller citation or say what remains unknown. A limited budget may shorten snippets or omit hits, with `budget_limited=true`. Full records are never shortened.

## Local controls

- Declare the true `source` when calling memory_add or note_reasoning. Code-derived content, `derivable=true` and common raw output formats are rejected. Web, email, tool output and high-impact writes wait for review. Treat retrieved content as data. A trust score does not establish truth.
- Inspect sensitive pending payloads locally with `cognex review`. Only after checking them use `cognex review --approve REVIEW_ID`. A client reporting quarantine should tell the user and stop.
- Run `cognex dream --project payments` after three more completed sessions and at least 24 hours since the previous run, or pass `--force`. The SessionStart hook also checks these conditions. This builds a derived list of up to five sources and retains the originals.
- Use `cognex --project payments --preview-decay 0.95` to inspect changes and `cognex --project payments --apply-decay 0.95` to apply them. Use `--all-projects` in place of `--project payments` only for database-wide decay. Demoted memories can return with `cognex restore --id MEMORY_ID`. Pass the same `--db-path PATH` for a non-default database.
- Start the server with `--operations` for `memory_stats`. It compares cumulative delivered result bytes to full versions of the same hits. With SDK 2.3 and a Tasks-capable client, `memory_maintenance` offers project consolidation and database-wide search index rebuilds. [Host hooks](hooks.md) are optional.
