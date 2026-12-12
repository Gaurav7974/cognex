# Coding workflows

For instructions you can paste into a chat, use the [agent prompts](guides.md). The JSON below shows tool arguments. When startup returns a `session_handle`, include that value in the calls that accept it.

## Return next week

Start with `cognex_start_session`. Generate a unique session ID each time.

```json
{"project":"payments","session_id":"payments-001"}
```

Save the decision with `memory_add`. Keep the returned ID.

```json
{"project":"payments","memory_type":"decision","source":"user","content":"The queue retries failed invoices. The worker must not retry them independently."}
```

Pass the pending test to `cognex_end_session`.

```json
{"summary":"Test duplicate deliveries."}
```

In a new session, call `cognex_start_session` with a new ID and the same project. Check `previous_session.summary` and use `recall` to verify the decision.

```json
{"kind":"memory","filters":{"project":"payments"},"query":"invoice retries"}
```

## Follow a correction

If the scheduler takes ownership of retries, call `memory_add` again. Replace `ORIGINAL_ID` with the first ID in both examples.

```json
{"project":"payments","memory_type":"decision","source":"user","content":"The scheduler now retries failed invoices. The worker must not retry them independently.","supersedes":"ORIGINAL_ID"}
```

Use `recall` with the original citation. Verify that the returned memory ID matches the replacement. Omit `resolve_current` to inspect the earlier record.

```json
{"kind":"memory","filters":{"project":"payments"},"source_id":"ORIGINAL_ID","resolve_current":true,"detail":"full"}
```

## Hand off to another coding agent

Use `note_reasoning` to preserve a rejected approach.

```json
{"project":"payments","kind":"rejection","content":"Rejected local retries because the scheduler already retries failed invoices."}
```

Use `handoff_create` to package pending work.

```json
{"project":"payments","goal_stack":["Finish invoice retries"],"in_flight_ops":["Run duplicate delivery tests"]}
```

On the same installation, pass the entire returned `serialized` string as `manifest_json` to `handoff_resume`. Check the status before continuing. Recheck current evidence with `recall` because a snapshot may predate a correction.

## Use Cognex from Python

This example creates a temporary database, saves a decision and looks it up by project. Use a persistent file path to keep records across runs.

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

Expected output

```text
build-cache Use SQLite for the offline build cache.
```

## Try the working demo

From the Cognex checkout, run the [session example](../examples/session_workflow.py) in a temporary environment.

```bash
uv run --no-project --with . python examples/session_workflow.py
```

With Cognex already installed in the active Python environment, run `python examples/session_workflow.py` directly. Two separate MCP processes share a temporary database. The example checks the saved and recovered IDs and prints the decision, its reason and the next test.

For a smaller example that reports response size, run `python examples/fresh_session.py` in the same installed environment.
