# Contributing to Cognex

Check [existing issues](https://github.com/Gaurav7974/cognex/issues) before filing a report. Include the version from `cognex --version`, Python version, operating system, client and a minimal reproduction using synthetic data. Redact personal paths, credentials and memory content. Keep databases and signing keys private.

## Local setup

Use a fresh Python 3.10+ virtual environment. From the checkout, run

```bash
python -m pip install -e ".[dev]"
python -m pytest -q
cognex doctor
python examples/fresh_session.py
```

The doctor and restart example use temporary databases. Use a disposable `--db-path` and synthetic records for manual testing.

## Where to work

| Directory | Responsibility |
| --- | --- |
| `src/cognex/` | SQLite storage, retrieval, sessions, trust and handoffs |
| `src/cognex_mcp/` | MCP tool contracts, dispatch, client setup and CLI |
| `src/cognex_sync/` | Peer synchronization |
| `tests/` | Unit, integration and regression tests |
| `docs/` and `examples/` | User guides and runnable examples |
| `eval/` | [Evaluation methods and replication](eval/README.md) |

## Pull requests

Describe the user-visible behavior and how you tested it. Keep changes focused. Add a regression test for a bug fix. For MCP changes, check the [tool reference](docs/tools.md) and client compatibility. Document database migrations, backup steps and rollback limits in the upgrade guide.

For performance claims, include the dataset, eligible question count, retrieval budget and model configuration. Keep raw predictions, datasets and model weights outside the checkout.
