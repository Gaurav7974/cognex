<div align="center">

# Cognex

**Local engineering memory for coding agents.**

*Persist project decisions, rejected alternatives, traceable corrections, and signed handoffs in a single local SQLite file—zero cloud accounts, API keys, or model downloads.*

[![PyPI](https://img.shields.io/pypi/v/cognex?color=0F766E&label=pypi)](https://pypi.org/project/cognex/)
[![Downloads](https://static.pepy.tech/personalized-badge/cognex?period=total&units=INTERNATIONAL_SYSTEM&left_color=black&right_color=0F766E&left_text=downloads)](https://pepy.tech/projects/cognex)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-3776AB)](https://www.python.org/downloads/)
[![CI](https://img.shields.io/github/actions/workflow/status/Gaurav7974/cognex/ci.yml?branch=main&label=tests)](https://github.com/Gaurav7974/cognex/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/github/license/Gaurav7974/cognex?color=blue)](https://github.com/Gaurav7974/cognex/blob/main/LICENSE)

[Highlights](#highlights) · [Quickstart](#quickstart) · [Features](#features) · [Architecture](#architecture) · [MCP Tools](#mcp-tools) · [Benchmarks](#benchmarks) · [CLI & Hooks](#cli--hooks) · [Docs](#documentation)

</div>

---

Coding agents start every new session from scratch. Static instruction files (`AGENTS.md`, `CLAUDE.md`) capture stable conventions well, but engineering decisions evolve every week—and pasting raw chat history wastes context.

<table>
<tr>
<th width="50%">❌ Without Cognex</th>
<th width="50%">✅ With Cognex</th>
</tr>
<tr>
<td>

1. **Last week:** You delete a worker retry loop because the queue already retries failed invoices.
2. **Today:** A fresh agent inspects the worker, assumes retries are missing, and adds the loop back.
3. **Outcome:** Duplicate invoice charges—and you re-explain the same architecture decision again.

</td>
<td>

1. **Last week:** The agent stores the decision, rationale, and pending test in local SQLite.
2. **Today:** The new agent calls `recall("invoice retries")`, cites ID `9726a776e827`, and leaves the worker untouched.
3. **Outcome:** Verifiable continuity across sessions, clients, and agent handoffs.

</td>
</tr>
</table>

---

## Highlights

- **Single-file local storage** — Runs on SQLite (`WAL` + `FTS5`) with no cloud, API keys, or model downloads.
- **Focused 8-tool MCP server** — Explicit session, recall, reasoning, and handoff tools over stdio.
- **Token-budgeted recall** — Pull IDs, snippets, or full records selectively so context stays lean.
- **Traceable corrections** — Supersede outdated decisions without breaking old citations or date history.
- **Reasoning & open questions** — Capture why alternatives were rejected and carry open questions across chats.
- **Signed handoffs & quarantine** — Verify agent transfers with Ed25519 and gate external writes for local review.

---

## Quickstart

### 1. Install

Install the `cognex` CLI and MCP server globally (recommended for coding agents):

```bash
# uv (recommended)
uv tool install cognex

# or pip
pip install cognex
```

Or add `cognex` as a Python library dependency in your project:

```bash
# uv
uv add cognex

# or pip
pip install cognex
```

<details>
<summary>Installing from a local checkout (or inside a dedicated venv)</summary>

Clone and install from source with `uv`:

```bash
git clone https://github.com/Gaurav7974/cognex.git
cd cognex
uv tool install .
```

Or install into a dedicated virtual environment with `pip`:

```bash
python3 -m venv "$HOME/.venvs/cognex"
. "$HOME/.venvs/cognex/bin/activate"      # Windows PowerShell: & "$HOME/.venvs/cognex/Scripts/Activate.ps1"
python -m pip install .
```

Upgrading an existing `0.2.0` database? [Back up `~/.cognex.db/` and your keys](https://github.com/Gaurav7974/cognex/blob/main/docs/upgrade-0.3.md) before starting `0.3.0`. See [Client Configuration](https://github.com/Gaurav7974/cognex/blob/main/docs/configuration.md#prepare-a-python-environment) for details.

</details>

### 2. Connect your coding agent

Auto-configure detected clients (`Claude Code`, `Claude Desktop`, `Cursor`, `VS Code`, `Windsurf`, `Cline`, `OpenCode`):

```bash
cognex-install              # preview first with: cognex-install --dry-run
```

Or register `cognex` directly in your CLI client, then restart it:

```bash
# Claude Code
claude mcp add --transport stdio cognex -- cognex

# Codex
codex mcp add cognex -- cognex

# VS Code
code --add-mcp '{"name":"cognex","command":"cognex"}'
```

> **Optional:** Pass `--project <name>` to pin a client to one repository; otherwise the agent sets `project` per chat. On Windows PowerShell, quote `"--"` in Claude Code (`claude mcp add --transport stdio cognex "--" cognex`).

<details>
<summary>Manual JSON / TOML setup (Cursor · Claude Desktop · Windsurf · Cline · Codex · OpenCode)</summary>

If `cognex` is installed inside a virtual environment rather than globally on `PATH`, replace `"cognex"` with the full path from `python -c "import shutil; print(shutil.which('cognex'))"` (or use `"command": "uvx", "args": ["cognex"]`):

- **Cursor · Claude Desktop · Windsurf · Cline (`mcpServers`):**

  ```json
  {
    "mcpServers": {
      "cognex": {
        "command": "cognex"
      }
    }
  }
  ```

- **Codex (`config.toml`):**

  ```toml
  [mcp_servers.cognex]
  command = "cognex"
  ```

- **VS Code (`servers`):**

  ```json
  {
    "servers": {
      "cognex": {
        "type": "stdio",
        "command": "cognex"
      }
    }
  }
  ```

- **OpenCode (`mcp`):**

  ```json
  {
    "mcp": {
      "cognex": {
        "type": "local",
        "command": ["cognex"],
        "enabled": true
      }
    }
  }
  ```

See [Client Configuration](https://github.com/Gaurav7974/cognex/blob/main/docs/configuration.md#client-support) for the full client matrix and troubleshooting.

</details>

<details>
<summary>Using Cognex directly from Python</summary>

Use `MemoryStore` in scripts or pipelines with no MCP server required ([`examples/basic_usage.py`](https://github.com/Gaurav7974/cognex/blob/main/examples/basic_usage.py)):

```python
from pathlib import Path
from tempfile import TemporaryDirectory

from cognex import MemoryEntry, MemoryStore

with TemporaryDirectory() as directory:
    store = MemoryStore(Path(directory) / "example.db")
    try:
        store.save(MemoryEntry(
            id="build-cache",
            project="build-tools",
            content="Use SQLite for the offline build cache.",
        ))
        for hit in store.search(query="offline", project="build-tools", limit=5):
            print(hit.id, hit.content)
    finally:
        store.close()
```

</details>

### 3. Verify across two chats

- **Chat 1 — Save a decision and next task:**

  ```text
  Start a new Cognex session for payments. Use memory_add to save this fact
  and show me its ID. The queue owns invoice retries because a second retry
  in the worker could duplicate a charge. End the session with the summary
  "Test duplicate deliveries."
  ```

- **Chat 2 — Recover in a fresh session:**

  ```text
  Start a fresh Cognex session for payments. Use recall with kind memory
  and query "invoice retries". Cite the ID, explain why the worker skips
  retries and tell me what the last session left to test.
  ```

Check that the ID matches, the rationale cites duplicate charges, and the next step lists duplicate deliveries—or run the scripted two-process check directly via [`examples/session_workflow.py`](https://github.com/Gaurav7974/cognex/blob/main/examples/session_workflow.py).

---

## Features

### Traceable Corrections & Bi-Temporal Queries

Decisions change over time. Instead of deleting old entries or leaving conflicting facts active, chain replacements using `supersedes`:

```mermaid
flowchart LR
    V1["v1 · id: 9726a776e827\nQueue owns invoice retries"] -->|supersedes| V2["v2 · id: a41c902b110f\nScheduler owns invoice retries"]
    Cite["Old citation in code comment"] -.->|"resolve_current = true"| V2
```

- **Follow outdated citations:** Pass `source_id` with `resolve_current=true` to resolve an old ID to its latest version, or inspect `superseded_by` history.
- **Time-travel queries:** Filter `recall` with ISO 8601 `valid_at` and `known_at` to reconstruct what applied on a past date.

```json
{"kind": "memory", "filters": {"project": "payments"}, "source_id": "9726a776e827", "resolve_current": true, "detail": "full"}
```

See [Retrieval and corrections](https://github.com/Gaurav7974/cognex/blob/main/docs/tools.md#retrieval-and-corrections) for conflict detection and temporal windows.

### Decision & Rejection Ledger

Facts record *what* is true; the ledger records **why alternatives were rejected** and tracks open questions until they are answered:

- **Capture reasoning (`note_reasoning`):** Store `decision`, `rejection`, `assumption`, `constraint`, or `question` records with optional `refs`.
- **Resolve open questions (`question_resolve`):** Link a question ID to a saved `answer_ref`; unresolved questions surface on session start.

```json
{"project": "payments", "kind": "rejection", "content": "Rejected worker retries because the queue already retries failed invoices."}
```

### Token-Budgeted Progressive Recall

Keep context lean by requesting identifiers before full records and bounding responses with `max_tokens` (`>= 64`):

- **Three detail levels:** Request `detail="ids"`, `detail="snippets"`, or `detail="full"` (see token footprints in [MCP Tools](#mcp-tools)).
- **Evidence mode (`evidence=true`):** Ranks complementary terms, exact identifiers (e.g., `api-7` vs. `api-70`), and linked `reply-<id>` / `speaker-<name>` tags.

```json
{"kind": "memory", "filters": {"project": "payments"}, "query": "billing rollout", "evidence": true, "limit": 5, "max_tokens": 512}
```

### Signed Handoffs & Local Write Quarantine

- **Ed25519 handoffs:** `handoff_create` signs active `goal_stack`, `in_flight_ops`, and notes using the local key in `~/.cognex.db/keys/`. `handoff_resume` verifies the manifest signature before continuing.
- **Quarantine gate:** Writes sourced from `web`, `email`, `tool`, `tool_output`, or marked `high_impact=true` are quarantined in `pending_writes` until inspected and approved locally via `cognex review`.

---

## Architecture

Cognex runs entirely on your local filesystem. Both the MCP stdio server and optional CLI hooks share a single WAL-mode SQLite database with FTS5 indexing:

```mermaid
flowchart TB
    Client["Coding Agent\n(Claude Code · Codex · VS Code · Cursor · Windsurf)"]
    Hooks["Opt-in Host Hooks\n(cognex hook · stdin JSON)"]

    Client <-->|"MCP stdio · 8 tools"| Server["Cognex MCP Server\nSession & Write Policy Gate"]

    subgraph Local["Local Storage (~/.cognex.db/)"]
        DB[("cognex.db\nSQLite WAL + FTS5")]
        Keys["keys/\nEd25519 Signing Key"]
        Quarantine["pending_writes\nLocal Review Queue"]
    end

    Server --> DB
    Server --> Keys
    Server --> Quarantine
    Hooks --> DB
```

| Directory | Responsibility |
| :--- | :--- |
| [`src/cognex/`](https://github.com/Gaurav7974/cognex/tree/main/src/cognex) | SQLite WAL/FTS5 store, retriever, evidence ranking, decision ledger, trust, and Ed25519 handoffs |
| [`src/cognex_mcp/`](https://github.com/Gaurav7974/cognex/tree/main/src/cognex_mcp) | MCP server, 8-tool router, write-policy sanitizer, CLI commands, hooks, and bundled plugin |
| [`src/cognex_sync/`](https://github.com/Gaurav7974/cognex/tree/main/src/cognex_sync) | Delta peer synchronization (`cognex-sync`) |
| [`eval/`](https://github.com/Gaurav7974/cognex/tree/main/eval) | Reproducible recall, coding-session restart, tool-cost, and SQLite scale benchmarks |
| [`examples/`](https://github.com/Gaurav7974/cognex/tree/main/examples) | Runnable Python SDK and cross-process MCP recovery examples |

---

## MCP Tools

Cognex exposes **8 default tools** over MCP stdio.

| Tool | Purpose | Key Inputs | Reply Tokens¹ |
| :--- | :--- | :--- | ---: |
| `cognex_start_session` | Recover last summary, open questions, and active arc | `session_id` (unique), `project` | 37 |
| `recall` | Search or look up memories, units, and decisions | `query`, `kind`, `detail`, `filters`, `source_id`, `resolve_current`, `evidence`, `valid_at`, `known_at`, `max_tokens` | 75 / 102 / 114 |
| `memory_add` | Save a fact, workflow, or decision; supersede old IDs | `content`, `memory_type`, `project`, `supersedes`, `valid_from`, `valid_to`, `tags`, `source` | 57 |
| `note_reasoning` | Record decisions, rejections, assumptions, constraints, questions | `kind`, `content`, `project`, `refs` | 25 |
| `question_resolve` | Close an open question with a saved answer ID | `question_id`, `answer_ref` | 28 |
| `handoff_create` | Sign a snapshot of active goals and in-flight work | `project`, `goal_stack`, `in_flight_ops`, `notes` | 342 |
| `handoff_resume` | Verify a signed handoff string and return its briefing | `manifest_json` | 100 |
| `cognex_end_session` | Save session progress, decisions, and next steps | `summary`, `key_decisions`, `tools_used`, `errors` | 56 |

¹ *Measured in [`eval/tool_costs.py`](https://github.com/Gaurav7974/cognex/blob/main/docs/benchmarks/0.3.0.md#tool-response-size) from an empty start and one short memory, rounded at 4 UTF-8 bytes per token (excluding tool schemas and inputs). Longer histories return more tokens.*

See the [MCP Tool Reference](https://github.com/Gaurav7974/cognex/blob/main/docs/tools.md) for full schemas and search ranking details.

---

## Benchmarks

All benchmarks run locally on the 0.3.0 lexical SQLite engine (Windows, CPython 3.14.5) with zero cloud LLMs or external vector services.

### Decision Recall (Cross-Process Restart)

Scripted retrieval across 36 distinct engineering decisions duplicated across two projects, queried after an MCP server restart with no query rewriting ([`eval/decision_recall.py`](https://github.com/Gaurav7974/cognex/blob/main/docs/benchmarks/0.3.0.md#decision-recall)):

| Query Group | Top 1 | Top 5 | Scope Note |
| :--- | ---: | ---: | :--- |
| **Full questions** | 32 / 36 | 35 / 36 | Shared-term ranking across context & rationale |
| **Topic phrases** | 25 / 36 | 28 / 36 | Direct technical terms |
| **Alternate wording** | 16 / 36 | 17 / 36 | Paraphrases without shared vocabulary |

### Public Memory Retrieval

Single-process retrieval over standard long-horizon benchmarks ([methodology & details](https://github.com/Gaurav7974/cognex/blob/main/docs/benchmarks/0.3.0.md#local-question-answering)):

| Dataset & Input Unit | Eligible Qs | Recall@5 | Recall@50 | Recall@200 |
| :--- | ---: | ---: | ---: | ---: |
| **LoCoMo10** (plain turns) | 1,536 | 51.72% | 72.38% | 82.67% |
| **LoCoMo10** (upstream format) | 1,536 | 51.93% | 73.00% | 82.23% |
| **LongMemEval-S** (message pairs) | 470 | 86.71% | 97.79% | 98.87% |

- **LoCoMo10 runtime profile:** `0.458` MRR, `5.01 ms` p50 / `6.98 ms` p95 search latency, `0.97 s` batch ingestion for 5,882 turns, and `10.8 MiB` cumulative database size across ten isolated histories.
- **LongMemEval-S whole sessions:** `90.34%` Recall@5 (`0.894` MRR@10) across 470 eligible questions.

### SQLite Scale (100 to 100,000 Records)

Sequential runs in fresh Python processes ([`eval/scale.py`](https://github.com/Gaurav7974/cognex/blob/main/eval/scale.py), SQLite 3.50.4):

| Records | Ingestion | Exact Ticket p50 / p95 | Topic Search p50 / p95 | Disk | Peak RSS |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 100 | 11,183 /s | 0.41 / 0.57 ms | 0.45 / 0.53 ms | 0.63 MiB | 34.55 MiB |
| 1,000 | 10,390 /s | 0.37 / 0.54 ms | 0.56 / 0.87 ms | 1.22 MiB | 36.03 MiB |
| 10,000 | 11,844 /s | 0.32 / 0.44 ms | 1.42 / 1.64 ms | 6.88 MiB | 47.61 MiB |
| 100,000 | 3,297 /s | 0.44 / 0.56 ms | 11.61 / 16.63 ms | 64.45 MiB | 129.13 MiB |

```bash
# Reproduce local benchmarks from an installed checkout
python -m eval.decision_recall
python -m eval.coding_sessions
python -m eval.scale
python -m eval.score_ranks
```

---

## CLI & Hooks

### CLI Reference

Database commands accept `--db-path PATH` to inspect or isolate a specific SQLite file.

| Command | Purpose |
| :--- | :--- |
| `cognex --status` | Print memory/decision/trust counts, DB path, and detected clients without starting the server. |
| `cognex doctor` | Verify installation health on a disposable DB (8 MCP tools, write, restart, and recall). |
| `cognex export --project payments` | Print active memories, IDs, decisions, and alternatives as read-only Markdown. |
| `cognex review` / `--approve REVIEW_ID` | Inspect quarantined external writes (`web`, `email`, `tool`) and approve them locally. |
| `cognex --project payments --preview-decay 0.95` | Preview confidence decay (`--apply-decay` to commit; `--all-projects` for global scope). |
| `cognex restore --id MEMORY_ID` | Restore a demoted memory back to active search. |
| `cognex dream --project payments` | Consolidate recent sessions (checks session/time thresholds; `--force` to run immediately). |
| `cognex --operations` | Start the MCP server with optional `memory_stats` and `memory_maintenance` enabled. |
| `cognex plugin-path` | Print the path to the bundled Claude Code plugin and `cognex` agent skill. |
| `cognex-install --dry-run` | Preview automatic client configuration changes without editing files. |

### Opt-in Host Hooks & Plugin

Hooks are **opt-in** and never edit host settings unless configured explicitly:

- **Command hook:** `cognex hook --host <claude|codex|gemini> --project <name>` reads JSON from `stdin`, saves `remember:` prompts, and checkpoints up to 5 IDs before compaction.
- **Bundled plugin & skill:** Launch Claude Code with `COGNEX_PROJECT=payments claude --plugin-dir "$(cognex plugin-path)"`, or copy `skills/cognex` into `~/.agents/skills/cognex`.

Read the [Optional Capture Hooks guide](https://github.com/Gaurav7974/cognex/blob/main/docs/hooks.md) for setup snippets and synthetic event testing.

---

## Security & Limits

- **Lexical matching:** Default retrieval relies on shared terms across FTS5 and the decision ledger. Always verify the cited `source_id` before editing code.
- **Signature scope:** Ed25519 keys (`~/.cognex.db/keys/`) verify handoff manifest integrity (`handoff_create` / `handoff_resume`), not encryption—anyone with a manifest can read its text. Individual SQLite rows are unsigned.
- **Project boundaries:** Project slugs filter searches inside a database; they do not enforce access control. Use separate `--db-path` files and OS permissions to isolate untrusted clients.
- **Secret hygiene:** Retrieved memories are sent to your MCP client and may be forwarded to its model provider. Keep secrets, credentials, and raw private logs out of memory.

---

## Documentation

| Guide | Covers |
| :--- | :--- |
| [Client Configuration](https://github.com/Gaurav7974/cognex/blob/main/docs/configuration.md) | Virtual environments, PyPI/uvx setup, client JSON/TOML entries, exports, troubleshooting |
| [MCP Tool Reference](https://github.com/Gaurav7974/cognex/blob/main/docs/tools.md) | Full tool schemas, search ranking, `supersedes`, `valid_at`/`known_at`, `evidence` mode |
| [Agent Prompt Guides](https://github.com/Gaurav7974/cognex/blob/main/docs/guides.md) | Copy-paste prompts for setup, resuming sessions, corrections, and handoffs |
| [Optional Capture Hooks](https://github.com/Gaurav7974/cognex/blob/main/docs/hooks.md) | Claude Code, Codex, and Gemini CLI hooks plus the bundled plugin and skill |
| [Python & Coding Workflows](https://github.com/Gaurav7974/cognex/blob/main/docs/examples.md) | Raw JSON tool payloads and `MemoryStore` Python examples |
| [0.3.0 Upgrade Guide](https://github.com/Gaurav7974/cognex/blob/main/docs/upgrade-0.3.md) | Backup checklist, schema 25 migration, breaking client changes, rollback |
| [0.3.0 Benchmarks](https://github.com/Gaurav7974/cognex/blob/main/docs/benchmarks/0.3.0.md) | Methodology, per-question scoring, and reproduction steps |

---

## Contributing & License

- **Contribute:** See [CONTRIBUTING.md](https://github.com/Gaurav7974/cognex/blob/main/CONTRIBUTING.md) (`pip install -e ".[dev]"` and `pytest -q`).
- **Security:** Report vulnerabilities privately via [SECURITY.md](https://github.com/Gaurav7974/cognex/blob/main/SECURITY.md).
- **Changelog:** Read release notes in [CHANGELOG.md](https://github.com/Gaurav7974/cognex/blob/main/CHANGELOG.md).
- **License:** [MIT License](https://github.com/Gaurav7974/cognex/blob/main/LICENSE) — free to use, modify, and distribute.
