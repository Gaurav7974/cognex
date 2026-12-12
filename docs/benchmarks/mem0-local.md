# Cognex 0.3.0 and Mem0 OSS on local public memory tasks

These Windows runs use Cognex's Python store and the Mem0 2.2.1 Python SDK. The upstream harness uses a separate serial client per run. No cloud model, hosted Mem0 service or MCP transport participates. The [earlier wire test](0.3.0.md) checks Cognex over MCP at five results. The MCP tool caps requests at 50.

[Reproduction instructions](../../eval/MEM0.md) · [Machine-readable summary](../../eval/results/mem0-local/summary.json) · [Per-question evidence ranks and sizes](../../eval/results/mem0-local/)

## Text-only LoCoMo10

Each engine received 5,882 dated speaker turns in ten isolated databases. All 1,986 original questions were searched. The 1,536 eligible questions exclude category 5 and four others without evidence. Each entry is the mean fraction of a question's labeled turn IDs found in the first K results. Empty eligible results count as zero. K is a ceiling. Each row comes from a single request for up to 200 results, scored at different prefixes.

| Engine | @5 | @10 | @20 | @50 | @200 | MRR |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Cognex | 51.72% | 59.12% | 65.19% | 72.38% | 82.67% | 0.458 |
| Mem0 OSS with BGE | 51.14% | 60.35% | 69.01% | 80.00% | 93.55% | 0.436 |

At five results, at least one correct source appeared for 57.49% of questions with Cognex and 57.94% with Mem0. The first relevant hit tends to appear earlier with Cognex as measured by mean reciprocal rank (MRR). Mem0 finds more evidence at wider cutoffs.

| Engine | 512 tokens | 2,000 tokens | 7,000 tokens | Mean tokens @5 | Mean tokens @200 |
| --- | ---: | ---: | ---: | ---: | ---: |
| Cognex | 59.77% | 71.74% | 81.31% | 225 | 7,540 |
| Mem0 OSS with BGE | 61.63% | 79.16% | 92.24% | 216 | 8,238 |

Tokens are untruncated DistilBERT WordPieces from document text. Prompt and transport overhead are excluded. The strict prefix stops at the first document that would overflow, even if a later one fits. This measures full-source coverage. Partial document reading could change the result.

| Engine | Search p50 | Search p95 | Searches within 100 ms | Setup and ingestion | Database bytes |
| --- | ---: | ---: | ---: | ---: | ---: |
| Cognex | 5.01 ms | 6.98 ms | 100% | 0.97 s | 11,300,864 |
| Mem0 OSS with BGE | 20.72 ms | 30.92 ms | 99.90% | 168.01 s | 30,292,134 |

Timings are single sequential observations on one laptop over all questions. The Mem0 search path includes query embedding. Cognex batch-inserts the history and Mem0 adds one record at a time. Startup of the shared BGE encoder is excluded. Byte counts sum closed database folders across histories. Model weights and common caches are excluded. The two engines use different indexing strategies and write APIs, so these timings describe the tested paths.

## Matching the upstream ingestion format

The [pinned Mem0 runner](https://github.com/mem0ai/memory-benchmarks/tree/4b61c5d31b9c668a12b4f5e78064248a02c82d2b) adds available photo descriptions and speaker roles on LoCoMo. It selects categories 1–4 for 1,540 questions. Retrieval still has 1,536 eligible questions. LongMemEval-S cleaned uses chronological message pairs, with credit given once per labeled session. All 500 questions enter QA and 470 enter retrieval. The LongMemEval runner processed 124,345 pairs including any skipped empty pairs. It collapsed 27 identical dated inputs before indexing. No LongMemEval score for Mem0 was measured.

| Engine and task | Recall@5 | @10 | @20 | @50 | @200 | Local QA at five |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Cognex LoCoMo | 51.93% | 58.71% | 66.03% | 73.00% | 82.23% | 173/1,540 (11.23%) |
| Mem0 OSS LoCoMo | 45.64% | 56.09% | 65.17% | 76.24% | 91.35% | 144/1,540 (9.35%) |
| Cognex LongMemEval pairs | 86.71% | 92.14% | 94.96% | 97.79% | 98.87% | 55/500 (11.00%) |

At five results Cognex led in all ten LoCoMo histories with upstream formatting, but only five with plain text. At 200, Mem0 led in all ten under both formats. A paired bootstrap resampled ten entire conversations with replacement 10,000 times (seed 42), recomputing the mean per-question difference. The approximate 95% interval for Cognex minus Mem0 at five was −2.72 to +3.66 percentage points on plain text and +3.90 to +8.81 with upstream formatting. The samples share the same conversations. They are not independent replications.

| Upstream inputs | 512 tokens | 2,000 tokens | 7,000 tokens | Mean tokens @5 |
| --- | ---: | ---: | ---: | ---: |
| Cognex LoCoMo | 56.01% | 69.71% | 78.74% | 311 |
| Mem0 OSS LoCoMo | 54.15% | 72.09% | 87.53% | 279 |
| Cognex LongMemEval pairs | 22.77% | 77.29% | 92.35% | 2,848 |
| Cognex LongMemEval whole sessions (control) | 0.85% | 11.24% | 68.01% | 15,177 |

### Does a retrieved pair actually contain the answer?

Of 470 positive LongMemEval questions, 438 had a turn tagged `has_answer=true` in every required session. On those same questions the [stricter scorer](../../eval/check_pairs.py) requires a retrieved pair to include such a turn before crediting its session. A whole session includes every turn. The annotation is used only after retrieval.

| Cognex input | Recall@5 | 2,000 tokens | 7,000 tokens |
| --- | ---: | ---: | ---: |
| Whole sessions | 92.20% | 12.06% | 70.64% |
| Message pairs, answer-bearing turns required | 79.20% | 68.84% | 87.79% |

The pair format improved strict recall by 56.77 percentage points at 2,000 tokens but lost 13.00 points at five results. The strict prefix can reject the first whole session entirely. A host that excerpts oversized records may perform differently. Dates, role formatting and ingestion order also change between loaders. This motivates a controlled test of small passages linked to their original sessions, with optional expansion by ID. It does not establish the effect of chunk size alone.

Whole sessions scored 90.34% Recall@5 across all 470 eligible questions. Neither format demonstrates reliable abstention. The pair run answered zero of 30 unanswerable cases correctly.

## Configuration and limits

- Mem0 ran locally with Qdrant 1.20.1, BGE-small-en-v1.5 ONNX, normalized CLS vectors, a 256-token embedding limit and `infer=False`. Long documents can lose information at that embedding cutoff. The base install lacked optional FastEmbed BM25 and spaCy features. This measures a dense retrieval configuration. Mem0's managed service and its extraction pipeline can behave differently.
- Cognex used its default lexical store, without semantic embeddings. Both backends saw the same inputs within each comparison. No answer labels or source annotations were passed to search. The scorer checks returned IDs against source text and counts a cited source at most once.
- The local QA check used the same DistilBERT SQuAD reader over short excerpts of five results and the same MobileBERT MNLI judge for both engines. This judge can reject equivalent answers and accept unsupported ones. A low number here can reflect extraction or grading failures. The upstream CLI prints default GPT model names at startup, but the wrapper disables those clients and only runs prediction. No paid calls were made.
- LoCoMo contains only ten histories. Treat small aggregate differences cautiously. The published Mem0 scores use generative answering and a different backend. These runs cannot establish a ranking against hosted Mem0.


## Ranking at small cutoffs

Run `python -m eval.score_ranks` from the checkout to rescore the stored ranks from requests for up to 200 results. MRR@10 averages the reciprocal of the first relevant rank, with zero for a miss. nDCG@10 gives each relevant source binary credit, discounts later ranks and normalizes against the best possible ordering for that question. Token counts are mean WordPieces in the first five retrieved texts.

| Dataset and engine | Recall@1 | Recall@5 | Recall@10 | MRR@10 | nDCG@10 | Tokens @5 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| LoCoMo10 · Cognex | 32.11% | 51.72% | 59.12% | 0.450 | 0.466 | 225 |
| LoCoMo10 · Mem0 OSS with BGE | 27.36% | 51.14% | 60.35% | 0.426 | 0.449 | 216 |
| LongMemEval-S · Cognex | 54.03% | 90.34% | 93.81% | 0.894 | 0.883 | 15,177 |

The LongMemEval-S row uses whole sessions for 470 eligible questions out of 500 after excluding 30 abstention cases. The LoCoMo10 rows use individual turns. Read the token costs alongside recall when choosing a retrieval budget.
