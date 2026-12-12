# Cognex

**Local engineering memory for coding agents.** Persist decisions, rejections, and signed handoffs in SQLite—zero cloud or API keys.

[![Latest version on PyPI](https://img.shields.io/pypi/v/cognex)](https://pypi.org/project/cognex/)
[![PyPI Downloads](https://static.pepy.tech/personalized-badge/cognex?period=total&units=INTERNATIONAL_SYSTEM&left_color=BLACK&right_color=GREEN&left_text=downloads)](https://pepy.tech/projects/cognex)
[![Python 3.10 or newer](https://img.shields.io/badge/python-3.10%2B-3776AB)](https://www.python.org/downloads/)
[![Build and tests on main](https://img.shields.io/github/actions/workflow/status/Gaurav7974/cognex/ci.yml?branch=main)](https://github.com/Gaurav7974/cognex/actions/workflows/ci.yml)
[![MIT license](https://img.shields.io/github/license/Gaurav7974/cognex)](https://github.com/Gaurav7974/cognex/blob/main/LICENSE)

[Quickstart](#quickstart) · [MCP Tools](#mcp-tools) · [Benchmarks](#benchmarks) · [Docs](#documentation)

---

Last week you removed a worker retry loop because the queue already retries failed invoices. Today a fresh agent opens the file and proposes adding it back. Cognex gives coding agents a local, queryable record of that decision—and what remains to test—before they edit your code.

| Benchmark | Measured Result | Scope |
| :--- | :--- | :--- |
| **Decision Recall** | **35 / 36** top-5 (`32 / 36` top-1) | Cross-process restart, 36 decisions |
| **LongMemEval-S** | **86.71%** @5 · **98.87%** @200 | 470 eligible questions (message pairs) |
| **Search Latency** | **5.01 ms** p50 (`0.44 ms` exact at 100k) | Local SQLite FTS5, zero vector server |
| **Footprint** | **10.8 MiB** DB · **0.97 s** ingest | 5,882 LoCoMo10 turns across 10 DBs |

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

Install the `cognex` CLI and MCP server globally (recommended for coding agents) with **uv**:

```bash
uv tool install cognex
```

Or install with **pip**:

```bash
pip install cognex
```

Using `cognex` as a Python library in an existing `uv` project:

```bash
uv add cognex
```

<details>
<summary>Installing from a local checkout (or inside a dedicated venv)</summary>

Clone and install from source with `uv`:

```bash
git clone https://github.com/Gaurav7974/cognex.git
cd cognex
uv tool install .
```

Or install into a dedicated virtual environment with `pip` (**macOS / Linux**):

```bash
python3 -m venv "$HOME/.venvs/cognex"
. "$HOME/.venvs/cognex/bin/activate"
python -m pip install .
```

**Windows (PowerShell):**

```powershell
python -m venv "$HOME/.venvs/cognex"
& "$HOME/.venvs/cognex/Scripts/Activate.ps1"
python -m pip install .
```

Upgrading an existing `0.2.0` database? [Back up `~/.cognex.db/` and your keys](https://github.com/Gaurav7974/cognex/blob/main/docs/upgrade-0.3.md) before starting `0.3.0`.

</details>

### 2. Connect your coding agent

Auto-configure detected clients (`Claude Code`, `Claude Desktop`, `Cursor`, `VS Code`, `Windsurf`, `Cline`, `OpenCode`):

```bash
cognex-install
```

Preview changes before writing any settings with `cognex-install --dry-run`. Or register `cognex` directly in your CLI client, then restart it:

**Claude Code:**

```bash
claude mcp add --transport stdio cognex -- cognex
```

**Codex:**

```bash
codex mcp add cognex -- cognex
```

**VS Code:**

```bash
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
  Remember for this project: the queue owns invoice retries because a second
  retry in the worker could duplicate a charge. Before closing, note that our
  next step is to test duplicate deliveries.
  ```

- **Chat 2 — Recover in a fresh session:**

  ```text
  Check Cognex before editing the worker. Why do we skip invoice retries here,
  what decision ID backs it up, and what did the last session leave to test?
  ```

Confirm that the second chat cites the decision ID, explains duplicate charges, and surfaces the pending delivery test—or run the scripted two-process check via [`examples/session_workflow.py`](https://github.com/Gaurav7974/cognex/blob/main/examples/session_workflow.py).

---

## Features

### Correction Chains & Time Travel

Supersede outdated facts instead of overwriting or losing old citations:

```mermaid
flowchart LR
    V1["retry-v1\nWorker retries failed jobs"] -->|supersedes| V2["retry-v2\nQueue owns job retries"]
    Cite["Old citation in code comment"] -.->|"resolve('retry-v1')"| V2
```

```python
store.save(MemoryEntry(id="retry-v1", project="app", content="Worker retries failed jobs."))
store.save(MemoryEntry(id="retry-v2", project="app", content="Queue owns job retries."), supersedes="retry-v1")

current, chain = store.resolve("retry-v1", project="app")
# current.content -> "Queue owns job retries."
# chain           -> ["retry-v1", "retry-v2"]
```

You can also filter `recall` with ISO 8601 `valid_at` and `known_at` timestamps to check what applied on a past date.

### Decision & Rejection Ledger

Facts record *what* exists; the ledger captures **why alternatives were rejected** so future sessions avoid dead ends:

- **Structured reasoning (`note_reasoning`):** Store `decision`, `rejection`, `assumption`, `constraint`, and `question` records separately from raw facts.
- **Open-question tracking (`question_resolve`):** Unresolved questions surface at `cognex_start_session` until linked to a saved `answer_ref`.

### Progressive Token Budgets

Pull only what the current turn needs instead of stuffing transcripts into context:

| Detail Tier | Returns | Sample Tokens |
| :--- | :--- | ---: |
| `ids` | Matching record IDs for lightweight checks | 75 |
| `snippets` | Ranked excerpts (default) | 102 |
| `full` | Complete record text and context | 114 |

Cap total reply size with `max_tokens` (`>= 64`), or set `evidence=true` to prioritize exact compound identifiers (`api-7` vs. `api-70`) and linked `reply-<id>` threads.

### Signed Handoffs & Local Quarantine

Transfer active work across agents while gating untrusted writes out of search:

- **Ed25519 handoffs:** `handoff_create` signs `goal_stack` and `in_flight_ops` with your key in `~/.cognex.db/keys/`; `handoff_resume` verifies the signature before continuing.
- **Quarantine gate:** Writes sourced from `web`, `email`, `tool`, `tool_output`, or `high_impact=true` stay in `pending_writes` until approved via `cognex review`.

---

## Architecture

Cognex runs entirely on your local filesystem. Both the MCP stdio server and optional CLI hooks share a single WAL-mode SQLite database with FTS5 indexing:

![Cognex Local Architecture](https://raw.githubusercontent.com/Gaurav7974/cognex/main/docs/images/architecture.png)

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

¹ *Measured with `eval/tool_costs.py` ([methodology](https://github.com/Gaurav7974/cognex/blob/main/docs/benchmarks/0.3.0.md#tool-response-size)) from an empty start and one short memory, rounded at 4 UTF-8 bytes per token (excluding tool schemas and inputs). Longer histories return more tokens.*

---

## Benchmarks

All benchmarks run locally on SQLite with zero cloud LLMs or external vector services. See [0.3.0 Benchmarks](https://github.com/Gaurav7974/cognex/blob/main/docs/benchmarks/0.3.0.md) for full methodology, per-question scoring, and dataset runs (`Decision Recall`, `LoCoMo10`, and `LongMemEval-S`).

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
| `cognex export --project <project>` | Print active memories, IDs, decisions, and alternatives as read-only Markdown. |
| `cognex review` / `--approve REVIEW_ID` | Inspect quarantined external writes (`web`, `email`, `tool`) and approve them locally. |
| `cognex --project <project> --preview-decay 0.95` | Preview confidence decay (`--apply-decay` to commit; `--all-projects` for global scope). |
| `cognex restore --id MEMORY_ID` | Restore a demoted memory back to active search. |
| `cognex dream --project <project>` | Consolidate recent sessions (checks session/time thresholds; `--force` to run immediately). |
| `cognex --operations` | Start the MCP server with optional `memory_stats` and `memory_maintenance` enabled. |
| `cognex plugin-path` | Print the path to the bundled Claude Code plugin and `cognex` agent skill. |
| `cognex-install --dry-run` | Preview automatic client configuration changes without editing files. |

### Opt-in Host Hooks & Plugin

Hooks are **opt-in** and never edit host settings unless configured explicitly:

- **Command hook:** `cognex hook --host <claude|codex|gemini> --project <project>` reads JSON from `stdin`, saves `remember:` prompts, and checkpoints up to 5 IDs before compaction.
- **Bundled plugin & skill:** Launch Claude Code with `COGNEX_PROJECT=<project> claude --plugin-dir "$(cognex plugin-path)"`, or copy `skills/cognex` into `~/.agents/skills/cognex`.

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
