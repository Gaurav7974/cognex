# Agent memory release review

A coding agent returning to an unfamiliar repository needs a few answers before editing. What changed, what remains uncertain, which evidence supports the current decision, and which approach has already failed? The eight MCP tools cover local sessions, explicit memory writes and corrections, evidence retrieval, decisions, questions and signed handoffs. [Tool contracts](tools.md)

## What other projects teach us

GitHub counts below are rounded snapshots from December 12, 2026. They describe reach. Each repository has a different audience and distribution model, so the counts cannot tell us which features caused adoption.

| Project | Design observed | Implication for Cognex |
|---|---|---|
| [Claude-Mem](https://github.com/thedotmack/claude-mem) · 122.7k | Agent lifecycle hooks, SQLite FTS5, compact search, a timeline and expansion by ID | Start with the last checkpoint, then fetch details. Test opt-in end-of-session capture with a preview of what will be persisted. |
| [Mem0](https://github.com/mem0ai/mem0) · 70.4k | Persistent memory with temporal retrieval and optional keyword and entity signals | Compare lexical retrieval with a hybrid variant on paraphrased coding tasks. Track first-write time and model download cost. |
| [Context Mode](https://github.com/mksglu/context-mode) · 37.6k | Per-project SQLite and local processing of large outputs, with published byte measurements | Store an evidence reference and the observed outcome of a test run. Avoid pasting full logs into the next session. |
| [Graphiti](https://github.com/getzep/graphiti) · 33.5k | Temporal relationships with provenance and historical validity | Keep explicit correction links. Distinguish when a requirement took effect from when an agent learned it. |
| [QMD](https://github.com/tobi/qmd) · 32k | Local keyword and vector retrieval, optional reranking and bounded file expansion | Measure whether reranking improves first-choice accuracy enough to justify its latency. |
| [MCP Memory Service](https://github.com/doobidoo/mcp-memory-service) · 2.2k | Agent identifiers, scoped search, multiple backends and explicit handling of superseded beliefs | Record who observed a claim and which repository revision it describes. Test conflicting writers before adding remote sharing. |

## Scenarios to test before wider distribution

| Scenario | Current behavior | Remaining release test |
|---|---|---|
| Returning after a week | Session startup loads the last saved project summary and open questions. Explicit facts survive process restarts. | Change branches and dependency versions while the agent is away. Measure whether it checks the current checkout before executing an old plan. |
| Two agents correct the same requirement | An explicit replacement is atomic. Retrying the same active replacement reuses its ID. A competing stale writer receives an error. | Two independent processes raced successfully in a local test. Repeat with a process killed mid-write and verify history after recovery. |
| An agent rejects a design | Rejections are searchable in the ledger and included in signed handoffs. | Ask a fresh agent to choose a solution without repeating the exact rejected option in the query. |
| Nothing supports the answer | Recall can return no hits. A partial keyword match can still be misleading. | Measure unsupported answers with unrelated project memories, missing evidence and questions with false premises. |
| A team shares a database | Project labels filter results. Separate operating-system users and remote permissions require a separate design. | Keep sensitive workspaces in separate databases. Verify isolation across project names, agents, forks and worktrees before offering hosted sharing. |
| A user wants information erased | Corrections preserve the original for historical lookup. | Define deletion across indexes, embeddings, provenance, signed snapshots and exports before promising erasure. |
| The agent crashes before ending work | Individual completed writes persist. The final summary requires a successful end-session call. | Test interrupted writes and opt-in checkpoints that exclude secrets and raw tool output. |

## How to measure agent value

[LongMemEval](https://arxiv.org/abs/2410.10813) separates updates, temporal reasoning and abstention. [LongMemEval-V2](https://arxiv.org/abs/2605.12493) evaluates reuse of prior agent experience. [LoCoMo](https://aclanthology.org/2024.acl-long.747/) adds long conversations with multi-hop questions. Adapt those task types to repository work. The local evaluation measures retrieval only.

Run the same model and repository revision with memory disabled, with project notes, and with Cognex. Fix the time and tool-call budgets. Repeat across repositories. Record whether the patch passes the task tests, whether the agent repeats an explicitly rejected action, whether it cites a current source, its response bytes and elapsed time. Include cases where the best action is to request evidence. Publish misses and anonymized fixtures alongside the aggregate.

## Adoption experiment

Start with one reproducible public demo. Agent A records a rejected approach and failing test, then closes. Agent B opens a fresh process, finds the decision, checks its evidence and completes the task. Let contributors run this locally without API keys. Track installation success, time to the first verified recall, and repeat usage through voluntary reports. Treat 10,000 GitHub stars as a distribution goal. Test whether the demo converts installs into successful second sessions before adding integrations.
