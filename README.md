# Cognex

> Your AI forgets everything. Cognex doesn't.

Save project decisions, correct outdated facts and resume unfinished work with another coding agent using local SQLite.

[![PyPI version](https://badge.fury.io/py/cognex.svg)](https://pypi.org/project/cognex/)
[![Version](https://img.shields.io/badge/version-0.2.0-blue.svg)](https://pypi.org/project/cognex/)
[![PyPI Downloads](https://static.pepy.tech/personalized-badge/cognex?period=total&units=INTERNATIONAL_SYSTEM&left_color=BLACK&right_color=GREEN&left_text=downloads)](https://pepy.tech/projects/cognex)
[![Python 3.10+](https://img.shields.io/badge/python-3.10+-blue.svg)](https://www.python.org/downloads/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)
[![MCP Compatible](https://img.shields.io/badge/MCP-Compatible-green.svg)](https://modelcontextprotocol.io)

---

## Try a fresh session

From a checkout, run the example with the same Python environment used for Cognex.

```bash
python -m pip install .
python examples/fresh_session.py
```

The example saves an architecture decision, closes the MCP server, starts a new server against the same temporary database, and checks the source ID returned by project-scoped recall. It prints the decision and the serialized response size.


---

## What's New in v0.2.0

- **Three-Tier Memory Hierarchy:** Episodic memories consolidate into clusters (`memory_clusters`) and promote to behavioral schemas (`memory_schemas`).
- **Session Arc Abstraction:** Sessions within 7 days are grouped into arcs (`session_arcs`) with multi-session narrative summaries.
- **Peer-to-Peer Sync (`cognex_sync`):** Delta sync over TCP with `pull_and_merge` and `push`, using Ed25519 challenge-response auth for peer verification.
- **Hybrid Retrieval (RRF):** BM25 lexical search combined with semantic vector search via Reciprocal Rank Fusion.
- **Local Embeddings:** The default install uses SQLite FTS5. Install `python -m pip install ".[semantic]"` for local sentence-transformer embeddings. The model needs to be available locally or downloaded on first use.
- **Trust-Gated Conflict Resolution:** Last-writer-wins and confidence-weighted merge rules.
- **Outcome Feedback:** Retroactive memory relevance adjustment based on your ledger decision outcomes.
- **State Replication:** Explicit epistemic status on State Units, signed Merkle integrity roots, compact handoff manifests, and reconciliation conflict tracking.
- **Provenance Graph:** Origin and impact traces through the Python provenance store.

---

## Features

| Feature | What It Does |
|---------|-------------|
| **Persistent Memory** | Remembers preferences, facts, and patterns across sessions |
| **Three-Tier Memory** | Consolidates single facts into behavioral schemas |
| **Decision Ledger** | Tracks choices made and their outcomes |
| **Trust Engine** | Learns which tools you approve vs deny |
| **State Transfer** | Export your state and load it on another machine (Ed25519 signed) |
| **P2P Sync** | Synchronize memories directly across machines over TCP |
| **Session Arcs** | Connects related sessions into long-running narratives |
| **Auto-Installer** | One command setup for 7+ AI platforms |

---

## Quick Install

### Option A — Auto-installer (Recommended)

```bash
uvx cognex --install
```

Detects your AI tool (Claude Code, OpenCode, Cursor, VS Code, etc.) and writes the correct config automatically.

### Option B — One command (Terminal)

**Mac/Linux:**
```bash
curl -fsSL https://raw.githubusercontent.com/Gaurav7974/cognex/main/install.sh | sh
```

**Windows (PowerShell):**
```powershell
irm https://raw.githubusercontent.com/Gaurav7974/cognex/main/install.ps1 | iex
```

---

## Check Your Status

Inspect your memory bank without starting the server:

```bash
cognex --status
```

Output:
```
Cognex v0.2.0
─────────────────────────
Memories:       142
Decisions:       38
Trust records:   21
DB path:        ~/.cognex.db/cognex.db

Configured tools:
  ✓ Claude Code
  ✓ OpenCode
```

---

## Supported AI Tools

| Tool | Works? |
|------|--------|
| Claude Code | ✅ |
| Claude Desktop | ✅ |
| OpenCode | ✅ |
| Cursor | ✅ |
| Codex | ✅ |
| VS Code (Copilot) | ✅ |
| Cline | ✅ |
| Windsurf | ✅ |
| Zed | ✅ |
| Any MCP-compatible tool | ✅ |

---

## Configuration by AI Tool

### Claude Code
```bash
claude mcp add cognex -- uvx cognex
```

### OpenCode
Config file: `~/.config/opencode/opencode.json`
```json
{
  "$schema": "https://opencode.ai/config.json",
  "mcp": {
    "cognex": {
      "type": "local",
      "command": ["uvx", "cognex"],
      "enabled": true
    }
  }
}
```

### Cursor
Config: `~/.cursor/mcp.json`
```json
{
  "mcpServers": {
    "cognex": {
      "command": "uvx",
      "args": ["cognex"]
    }
  }
}
```

---

## Eight MCP tools

| When an agent needs to… | Call |
|---|---|
| Return to a repository next week | `cognex_start_session` with the same project and a new session ID |
| Save progress, tests, blockers and next steps | `cognex_end_session` |
| Save or correct a fact, preference or lesson | `memory_add` |
| Find evidence or expand one source by ID | `recall` |
| Preserve a decision, rejection, assumption, constraint or question | `note_reasoning` |
| Link an answer to an open question | `question_resolve` |
| Give another agent a signed snapshot of unfinished work | `handoff_create` |
| Verify that snapshot on the same installation | `handoff_resume` |

Use a stable project name for each repository. The next session can read the previous summary and open questions from the same database without a manual handoff. [Tool reference](docs/tools.md) · [Coding workflows](docs/examples.md)

---

## Where Data Lives

All data stays local in SQLite under the centralized `~/.cognex.db/` directory in your user home folder:

```
~/.cognex.db/
├── cognex.db     — unified database (memories, sessions, units, trust, ledger, logs)
└── keys/
    ├── signing_key.pem  — Ed25519 private key
    └── signing_key.pub  — Ed25519 public key
```

---

## Development

```bash
git clone https://github.com/Gaurav7974/cognex
cd cognex
pip install -e ".[dev]"
pytest tests/ -v
```

---

## License

MIT — free to use, modify, and distribute.

---

## Need Help?

- Issues: https://github.com/Gaurav7974/cognex/issues
- PyPI: https://pypi.org/project/cognex/