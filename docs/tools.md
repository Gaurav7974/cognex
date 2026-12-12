# Cognex MCP reference

The server exposes eight tools. Restart the client after upgrading so it refreshes its tool list. The previous trust, audit, planning, replication, sync, transcript extraction, maintenance and search aliases are absent from MCP dispatch. Calls to retired names fail. Python and CLI capabilities have their own entry points.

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

## Retrieval and corrections

Use `filters.project` for repository-specific recall. A running session supplies its project when omitted. Outside a session an omitted filter searches across projects. Use one server process per simultaneous agent and the same database for shared local work. A project label filters results and provides no access control.

Search by `kind` of memory, unit, decision or all. Choose `detail` of ids, snippets or full. For exact lookup pass the hit's `kind`, its ID in `source_id`, and the original project filter. Omit query, tags and type during exact lookup. Unit status describes verification. Treat assumptions as claims to check. A rejection is stored in the decision ledger. A question appears in session startup and handoff.

To correct a memory, pass the old memory ID in `supersedes` with explicit project and complete replacement content and metadata. Current searches exclude the old record. Exact lookup retains its history and returns `superseded_by`. A competing correction fails if another writer has already replaced that version. Read the current record and reconcile the differences. This mechanism applies to memory records. Ledger notes and units use separate storage.

Use `cognex --db-path PATH --preview-decay 0.95` to inspect score changes and deletions. Apply with `--apply-decay 0.95` against the current database state.
