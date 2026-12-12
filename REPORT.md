# Cognex evaluation · 12 December 2026

**Better evidence retrieval, weak answers, slower tail latency.** On LoCoMo the checkout improved by 2.40 percentage points in evidence recall over the incoming code and led Context Mode by 2.85 points. The local reader still missed more than nine answers in ten. This does not establish overall superiority or release readiness.

[Baseline](BASELINE.md) · [Plan](PLAN.md) · [Decisions](DECISIONS.md) · [Reproduction](eval/REPRODUCE.md) · [Numbers and selector picks](eval/results/evidence.json) · [Backlog](BACKLOG.md)

## Real MCP calls

[LoCoMo](https://github.com/snap-research/locomo) and [LongMemEval](https://github.com/xiaowu0162/LongMemEval) have public data and published research. [Zep](https://github.com/getzep/zep/blob/main/benchmarks/locomo/README.md), [Mem0](https://github.com/mem0ai/mem0/blob/main/docs/core-concepts/memory-evaluation.mdx) and [Omi](https://github.com/BasedHardware/omi-memory-benchmarks) illustrate industry use. Majority adoption is unverified. Different data subsets, chunk sizes, generators and judges make vendor leaderboard comparisons misleading.

LoCoMo10 through stdio. Each full run attempted 5,882 individual dated text turns, then 1,986 questions across ten isolated conversations. No generated facts, image inference, aliases from answers or cross-conversation index. A hit requires the source turn ID. Recall@5 is mean fraction of gold IDs recovered per eligible question. Hit@k means any correct evidence. There were 1,536 eligible questions after excluding 446 adversarial cases and four without evidence. All searches count toward latency and error rates.

| System | Recall@5 | Hit@1 | Hit@5 | p50 / p95 ms | Mean bytes | Writes/s |
|---|---:|---:|---:|---:|---:|---:|
| Cognex f89d475 | 49.32% | 32.23% | 54.75% | 17.46 / 30.20 | 2,110 | 70.0 |
| Cognex branch | **51.72%** | **35.55%** | **57.49%** | 12.92 / 43.44 | 2,289 | 116.7 |
| [Context Mode 2.2.15](https://github.com/mksglu/context-mode) | 48.87% | 33.01% | 54.17% | 28.82 / 48.17 | 1,148 | 37.3 |
| [Official graph 2.2.3](https://github.com/modelcontextprotocol/servers/tree/main/src/memory), full questions | 0% | 0% | 0% | 13.37 / 24.98 | 152 | 38.6 |
| Same graph, longest keyword | 23.94% | 13.41% | 27.15% | 15.35 / 33.15 | 1,947 | 29.6 |

No observed tool errors in the completed runs. Cognex returned something on every question, including all adversarial ones. The graph server searches substrings. Giving it whole questions yielded 1,986 empty results. The keyword control cut this to 357. The workload tests raw text lookup and omits graph construction and agent query reformulation. CPU load varied substantially during overlapping runs. Wall-clock figures include client parsing, exclude startup and cannot establish a speed advantage. Retrieval runs preceded description-only changes.

### Where Cognex lost

| LoCoMo category | Eligible | Before | Branch | Context Mode |
|---|---:|---:|---:|---:|
| Multi-hop | 282 | 15.92% | 17.99% | **19.47%** |
| Temporal | 321 | 59.22% | **61.03%** | 57.11% |
| Open domain | 92 | 19.49% | 20.99% | **23.10%** |
| Single-hop | 841 | 60.01% | **62.84%** | 58.40% |

Cognex led Context Mode on aggregate recall in all ten conversations. A paired conversation bootstrap with 10,000 draws, seed 42, resampling ten groups with replacement and weighting by eligible questions, put the central 95% of differences at +1.89 to +3.84 points. Only ten conversations underlie that estimate. Generalization to software work is unverified.

**Partial comparisons only.** On conversation one (199 questions, 150 eligible), branch 50.67%, baseline 48.83%, Context Mode 47.61%, [MCP Memory Service](https://github.com/doobidoo/mcp-memory-service) 13.3.0 with MiniLM 36.00%, [Engram](https://github.com/Gentleman-Programming/engram) 3.7.2 default 0%. Service collapsed 419 writes to 338 distinct labels. Its first run rejected semantic duplicates and the retry hit a Windows directory lock after conversation one. Adapter reverted. Engram's first ingestion took 207.55 seconds. Stopped during the second conversation after prolonged contention. Its default requires all terms. Optional any-term mode remains unverified. Neither partial run belongs in a full ranking. No exhaustive MCP inventory, paid services or hosted agent tests. Basic Memory, Hindsight, Claude-Mem and hosted Mem0 were not run.

## End-to-end local QA

Storage-level retrieval plus the same extractive reader and learned judge on every question. LongMemEval-S uses whole sessions. LoCoMo uses individual text turns. File search rereads JSON and ranks distinct token overlap. Full retrieval metrics for LoCoMo match the separate Cognex wire runs above.

| System | LongMemEval recall@5, 470 eligible | QA / 500 | LoCoMo recall@5, 1,536 eligible | QA / 1,986 |
|---|---:|---:|---:|---:|
| File + search | 80.28% | 46 (9.20%) | 37.92% | 150 (7.55%) |
| f89d475 | 89.80% | 47 (9.40%) | 49.32% | 178 (8.96%) |
| Branch | 90.34% | 49 (9.80%) | 51.72% | 189 (9.52%) |

All three scored **zero correct abstentions** on both datasets. DistilBERT SQuAD extracts from short excerpts. MobileBERT MNLI checks bidirectional answer/reference entailment without the question. It can reject equivalent dates and accept unsupported spans. This is an experimental local judge. Official generative accuracy is unverified. Additional QA over competitor wire IDs was stopped under resource pressure. The empty graph run would get 446 correct abstentions without answering anything. No competitor answer ranking follows from these results. Compressed per-question records under [eval/results](eval/results/) omit answer text.

## Tool selection

[Prompt design and references](docs/prompt-design.md) · [Fixed tasks](eval/tool_selection.py)

| Tool descriptions | Core scenarios | Extra coding scenarios |
|---|---:|---:|
| PyPI 0.2.0 with SDK 1.30, 41 discoverable tools | 19/24 | Unverified |
| Incoming and pre-prompt branch, eight tools | 21/24 | 5/12 on branch |
| First revision | 20/24 | 7/12 |
| Final revision | **22/24** | **8/12** |

The checkout already had eight tools. A static count of 52 overstates actual published discovery. The same local MiniLM ranker selected by name and description. Prompts were visible during development. Combined branch accuracy went from 26/36 to 30/36. It still confused session transitions, raising versus resolving a question, a preference, a past decision and handoff direction. Live autonomous selection and argument accuracy are unverified. The server now separates shared safety instructions, tool intent, parameter constraints and five scoped user workflows.

## Engineering results

- SQLite FTS5 and chunk ranking changed for unscoped questions and identifiers. The unified fixture went from 44/93/99% at 1/3/5 to 54/100/100%, MRR 0.676 to 0.742. Its reported failure rate fell from 55% to 46%. Efficiency harness p95 rose from 13.4 to 42.1 ms.
- Scoped broadening regressed the legacy keyword suite to 24% first and 96% top five. Reverted that path and recovered 30/100/100% at 1/3/5 across 50 cases. Scoped exact first hits on 500/2,000/5,000/grouped fixtures were 62/54/50/59 before and 61/54/50/58 after. All four retained 100/100 at five with zero foreign hits. IDs and duplicate ties vary. These scoped and efficiency runs preceded restoration of repeated timestamp fields, so their final byte sizes are unverified.
- Three-run median, 480 distinct raw documents and 100 queries over stdio. Baseline first/top five 44/98, Context Mode 57/88, branch 59/100 on both SDKs. Reusing schema validators and compact responses accompanied a median SDK 1.30 change from 23.36 to 10.67 ms and 2,003 to 1,497 bytes. **p95 missed the target**, 27.97 to 54.54 ms. SDK 2.3 measured 10.71/47.12 ms and 1,523 bytes. On 12 coding probes first hits were 8, 11 and 10 for baseline, Context Mode and branch. Correct empty responses on six missing facts were 0, 6 and 6.
- The previous sanitizer collapsed project names. Invalid slugs now fail. Historical ID lookup remains available. Explicit current resolution follows corrections in one snapshot. Effective dates and recording cutoffs allow retrospective questions. Hooks restore a small project snapshot. Derived digests, demotion and correction preserve source rows. [Operator reference](docs/tools.md) and [hook setup](docs/hooks.md).
- Typed memory, trust metadata, access counters and review gates protect the main memory and reasoning paths. Rejection heuristics miss disguised or mislabeled inputs. Local approval assumes trusted shell access. The tests cover cross-restart quarantine and high-impact cases. Full MemHarmBench, arbitrary code derivability, hostile local users, all ingestion routes and live hook delivery are unverified. Digests use exact evidence and exclude stale versions. They cannot resolve arbitrary conflicting prose. Only handoffs are signed.
- Added SDK 2.3 stateless discovery and explicit handles while retaining legacy initialization. The probe checks two sessions, scoped restart, correction lookup, invalid arguments, extension gating and both maintenance operations. Independent full protocol conformance is unverified. Task results have a one-hour TTL. Abrupt shutdown can leave a working status until expiry. Cancellation cannot interrupt an already started SQLite transaction.

## Migration

This is an unreleased branch. Keep the previous environment. Stop all writers and back up the database directory including WAL files and signing keys. Run the new server against a copy first. Schema v23 adds temporal and review state. v24 adds session handles and tasks. To roll back, reopen the untouched backup in the previous environment. Preserve the newer database separately for any later writes. A backup predating a change cannot contain that change.

- Install the checkout and run `cognex doctor`. Refresh client discovery. Keep legacy integrations isolated on `cognex==0.2.0` and `mcp==1.30.0` until migrated. The published wheel failed with SDK 2.3.
- Replace memory search, get and context aliases with `recall`. Replace unit and ledger writes with `note_reasoning` where applicable. Raise questions with its question kind. Close them using `question_resolve`. Use `handoff_create` and `handoff_resume` for local transfers.
- Trust administration, replication, sync, extraction, audit and specialized planning have no direct core MCP replacement. Keep the pinned environment if required. Use CLI decay and optional operations for supported maintenance. Pass any returned session handle when continuing or closing work. Use the slug actually stored for older lossy names. Preexisting merged identities need manual review.

No push, publication or client configuration change. New dependencies for benchmarking stayed outside the project environment. See [remaining risks](BACKLOG.md).

## Final verification

Actual command output excerpts on Windows, Python 3.14.5. The original suite had 191 tests. Existing tests were left unchanged. The checkout now declares the SDK's existing jsonschema dependency directly.

```text
python -m pytest -q --tb=line   (SDK 1.30.0)
215 passed in 19.39s
python -m pytest -q --tb=line   (SDK 2.3.0)
215 passed in 29.38s
cognex doctor
{"sqlite": "3.50.4", "fts5": true, "tools": 8, "restart": "ok", "fresh_search": "empty", "protocol": "2026-07-28"}
python -m eval.check_protocol   (SDK 2.3.0, operations enabled)
Restart and explicit session handle OK {'project': 'app', 'calls': 2, 'full_bytes': 847, 'returned_bytes': 753, 'estimated_tokens_saved': 23}
reindex completed [{'type': 'text', 'text': '{"status": "rebuilt"}'}]
consolidate completed [{'type': 'text', 'text': '{"status": "updated", "sources": []}'}]
python examples/fresh_session.py
Use SQLite for the offline build cache. Developers must build on trains.
Source 32bbd0810f28, 560 response bytes
```

The installed status command exited and reported the isolated home under `.cognex.db/cognex.db`. The real published test database copy after migration returned `[('0f84572abae5', 'Published wheel live migration check')]`. No large legacy database was tried. All full wire archives and QA rows were checked for unique question keys, counts and aggregate recall or correct totals. The older async fixture warning remains. An isolated Ruff F/E9 scan reported pre-existing unused imports in context.py and teleport_tools.py. The benchmark and protocol scripts are outside the runtime package.
