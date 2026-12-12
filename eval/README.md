# Evaluating Cognex

| Study | What it measures | Reproduce |
| --- | --- | --- |
| [Release measurements](../docs/benchmarks/0.3.0.md) | LoCoMo10 through MCP stdio, LongMemEval-S through the Python store, local question answering and upgrade checks | [Setup](REPRODUCE.md) |
| [Local Mem0 OSS comparison](../docs/benchmarks/mem0-local.md) | Evidence recall at different result and token budgets, local answer quality and the effect of message pairs | [Run instructions](MEM0.md) |

**Recall@K** averages the fraction of each eligible question's labeled sources found in the first K results. **Hit@K** measures whether at least one labeled source appears. Answer accuracy also depends on the reader and judge. Compare measurements only when the dataset, ingestion format, retrieval budget and scoring method match.

The [recorded results](results/) contain compressed per-question measurements. Keep raw predictions, model weights and datasets outside the checkout. Use a fresh output directory for each run.

## Synthetic checks

Run `python -m eval.decision_recall` for [36 decisions and 114 searches](../docs/benchmarks/0.3.0.md#decision-recall). Run `python -m eval.tool_costs` for the [response size example](../docs/benchmarks/0.3.0.md#tool-response-size). Both use temporary databases and the installed Cognex package.

[Run the coding and scale checks](../docs/benchmarks/0.3.0.md#run-the-local-checks) to test recovery across two MCP processes and measure local SQLite performance from 100 to 100,000 records. The scale test processes one database at a time.

The fixtures in `dataset/` and `datasets/` support local regression checks. The 50-case suite is inspired by LongMemEval and uses synthetic records. The public results above use the original external datasets.
