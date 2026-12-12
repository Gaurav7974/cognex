# Coding workflows

## Return next week

Start with `cognex_start_session` using a fresh session ID and the same project name each time. For example, save the project fact with `memory_add`.

```json
{"project":"billing","content":"Run migrations with Node 20","tags":["runtime"]}
```

When the requirement changes, pass the original ID to `memory_add`.

```json
{"project":"billing","content":"Run migrations with Node 22","tags":["runtime"],"supersedes":"ORIGINAL_ID"}
```

End the session with `cognex_end_session`. Pass the `session_handle` from startup whenever one was returned. Include the exact test command, the observed result and the next unfinished step in the summary. On a fresh session, inspect the previous summary and use `recall` to verify the current requirement.

```json
{"query":"migrations","kind":"memory","filters":{"project":"billing"}}
```

## Hand off to another coding agent

Use `note_reasoning` to preserve a rejected approach.

```json
{"project":"billing","kind":"rejection","content":"Rejected local retries because the queue already retries failed invoices."}
```

Use `handoff_create` to package pending work.

```json
{"project":"billing","goal_stack":["Finish invoice retries"],"in_flight_ops":["Run duplicate delivery tests"]}
```

On the same installation, pass the entire returned `serialized` string as `manifest_json` to `handoff_resume`. Check the status before continuing. Recheck current evidence with `recall` because a snapshot may predate a correction.

## Try the working demo

From the checkout, run `python -m pip install .` and `python examples/fresh_session.py`. The demo starts two independent MCP processes against a temporary database and checks that the second can find the first process's saved source ID.
