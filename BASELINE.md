# Cognex baseline · 12 December 2026

Local branch snapshot `f89d475` preserves the incoming working tree on top of d807ebb. The eight tools, schema v22, optional embedding dependency, project benchmark and 191 tests were already present. Unrelated untracked docs/audit was excluded. These are separate from published Cognex 0.2.0 despite sharing the version string.

Windows, CPython 3.14.5, SQLite 3.50.4, no embedding model. Clean venv, `python -m pip install . pytest pytest-asyncio` built a 106703-byte wheel. Selected mcp 1.30.0, cryptography 51.0.1, pytest 9.2.0 and pytest-asyncio 1.5.0. Actual output excerpts follow.

```text
python -m pip check
No broken requirements found.
python -m pytest -q --tb=line
191 passed in 16.36s
python -m eval run
Recall@1                  |      44.0%
Recall@3                  |      93.0%
Recall@5                  |      99.0%
MRR                       |      0.676
Failure_Rate              |      55.0%
Latency: Median 0.0068s, p95 0.0134s
python eval/harness/run_eval.py
Total cases: 50
  R@1: 30.0%
  R@3: 100.0%
  R@5: 100.0%
```

The suite uses 500 input rows and 100 unscoped queries. Latency above is the efficiency harness. Legacy cases count answer keywords in small isolated databases. Neither measures generation. Pytest warns about the unset default async fixture loop scope.

`python -m eval.project_recall` started real stdio servers. Each row uses 100 queries. Timing for this first run includes other local work, so compare controlled repeats separately.

| Fixture | Stored | First | Top 5 | Foreign hits | p95 ms | Mean result bytes |
|---|---:|---:|---:|---:|---:|---:|
|500|500|62|100|0|16.74|1908|
|2000|1907|54|100|0|17.76|1908|
|5000|4270|50|100|0|27.60|1908|
|500 grouped|500|59|100|0|27.45|2344|

Ordinary target projects have four candidates. Grouping raises this to 40. Queries still contain project IDs. The grouped misses include 25 near duplicates, 14 labeled superseded without actual correction links and two others. Exact source accuracy can penalize equivalent answers.

Independent stdio probe listed eight tools. After three linked versions of Deploy runtime in project ab, both `!!!` and `a/b` returned `'count': 1` and `'project': 'ab'`. A stale source lookup returned `'gist': 'Deploy runtime 16'` and the intermediate ID. Finding runtime 20 takes three calls. The SDK's jsonschema.validate on 200 typical recall requests took 0.414 s versus 0.0042 s reusing the same validator.

## Published install

Separate clean uv environment with Python 3.14.0, `uv pip install cognex==0.2.0` selected mcp 2.3.0. Install succeeded. Running `cognex --version` failed before argument parsing.

```text
ImportError: cannot import name 'McpError' from 'mcp.shared.exceptions'
```

Published default server and benchmarks could not start. No numbers above are attributed to the published wheel.
