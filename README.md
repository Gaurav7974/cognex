# Cognex

**Local-first, signed, auditable memory for coding agents.**

Save the reason behind a change. Next week another agent can follow the original memory ID through corrections, inspect what was known on a particular day and verify an Ed25519-signed handoff on the same installation. The signature covers the handoff. Individual SQLite rows are unsigned.

## Try the checkout

Use an isolated Python environment. This branch is unreleased. The PyPI 0.2.0 wheel failed to start with MCP SDK 2.3.0 in our clean install. [Upgrade and rollback](REPORT.md#migration)

```bash
python -m pip install .
cognex doctor
python examples/fresh_session.py
```

Doctor uses a disposable database. It checks empty search, writes a memory, restarts the server and checks the returned ID. Use `cognex --status` for the regular installation. Start the stdio server from your client using the installed executable's absolute path.

```json
{
  "mcpServers": {
    "cognex": {
      "command": "/absolute/path/to/venv/bin/cognex",
      "args": ["--project", "payments"]
    }
  }
}
```

On Windows use the environment's `Scripts/cognex.exe`. Choose a distinct project slug per repository. For isolation between untrusted callers, use separate databases and OS permissions. Project filters alone cannot enforce access control.

## Follow a correction

1. Call `memory_add` with `{"project":"payments","content":"Use signed receipts for replay protection","memory_type":"decision"}`. Keep the returned ID.
2. When that decision changes, supply the old ID in `supersedes` along with the replacement content and project.
3. Call `recall` with `{"kind":"memory","filters":{"project":"payments"},"source_id":"OLD_ID","resolve_current":true,"detail":"full"}` for the replacement and chain. Omit `resolve_current` to inspect the original.

[Benchmark results and limitations](REPORT.md) · [Reproduce the measurements](eval/REPRODUCE.md) · [Optional host hooks](docs/hooks.md)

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

The default SQLite database and handoff keys live in the `~/.cognex.db/` directory in your user home folder:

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