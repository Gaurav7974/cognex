# Reproduce the memory comparisons

Run from the repository root in a clean PowerShell 7 session. Use a fresh absolute directory outside the checkout for each trial. Outputs opened exclusively will refuse to overwrite existing files. Keep the datasets, predictions and weights outside Git. Setup requires network access. Scoring uses CPU inference without hosted models.

## Environments

The reference setup used CPython 3.14.5, Windows and Node 24.15.0. These example commands reproduce the package choices. The complete setup sequence from an empty cache is unverified. Transitive dependencies and hardware can affect results.

```powershell
$lab = Join-Path $env:TEMP ("cognex-" + [guid]::NewGuid())
New-Item -ItemType Directory -Path $lab
$env:PYTHONUTF8 = "1"
git archive -o "$lab/before.zip" f89d475
Expand-Archive "$lab/before.zip" "$lab/before"
foreach ($name in "base","modern","compat","released") {
    python -m venv "$lab/$name"
}
$base = "$lab/base/Scripts/python.exe"
$modern = "$lab/modern/Scripts/python.exe"
$compat = "$lab/compat/Scripts/python.exe"
$released = "$lab/released/Scripts/python.exe"
& $base -m pip install "$lab/before" mcp==1.30.0
& $modern -m pip install . mcp==2.3.0
& $compat -m pip install . mcp==1.30.0
& $released -m pip install cognex==0.2.0 mcp==1.30.0
foreach ($py in $base,$modern) {
    & $py -m pip install numpy==2.4.6 onnxruntime==1.26.0 tokenizers==0.23.1
}
& $modern -m eval.fetch_public "$lab"
```

The [fetch script](fetch_public.py) checks SHA-256 for all eight inputs, including files already on disk. It uses [LongMemEval-S cleaned](https://huggingface.co/datasets/xiaowu0162/longmemeval-cleaned), [LoCoMo10](https://github.com/snap-research/locomo/blob/main/data/locomo10.json) and quantized ONNX models with their tokenizers from Xenova. Stop on a checksum mismatch. Keep the branch's evaluation scripts for all interpreters, with no PYTHONPATH override. The baseline is the incoming checkout, distinct from the PyPI wheel used for tool selection.

## Retrieval and end-to-end local QA

```powershell
foreach ($set in "long","locomo") {
    & $base -m eval.public_memory "$lab" $set "$lab/before-$set.jsonl"
    & $modern -m eval.public_memory "$lab" $set "$lab/after-$set.jsonl" --cognex-only
}
```

These runs use MemoryStore directly. LongMemEval has 500 questions, indexed by session per question. LoCoMo has 1,986 questions, indexed by dated speaker turn per conversation. The file control reloads a JSON file and ranks by distinct case-folded word overlap. Both systems supply up to five sources.

Recall@5 averages the fraction of unique gold evidence IDs recovered per eligible question. Hit@5 counts any overlap. Retrieval excludes abstention or adversarial items and questions without evidence. QA includes every question. [DistilBERT SQuAD](https://huggingface.co/Xenova/distilbert-base-cased-distilled-squad) extracts up to 16 tokens from short excerpts. [MobileBERT MNLI](https://huggingface.co/Xenova/mobilebert-uncased-mnli) must predict entailment in both directions between answer and reference. Negative questions require an empty answer. Divide judged_correct by n. Inspect negative_correct separately since a system returning nothing gets free abstentions. The judge sees answer strings alone and can mishandle paraphrases, dates and unsupported answers. Scores cannot be compared directly with official generative evaluations.

## Real MCP stdio

```powershell
npm install --prefix "$lab/context" --ignore-scripts context-mode@2.2.15
npm install --prefix "$lab/official" --ignore-scripts @modelcontextprotocol/server-memory@2.2.3
$context = "$lab/context/node_modules/context-mode/server.mjs"
$official = "$lab/official/node_modules/@modelcontextprotocol/server-memory/dist/index.js"
$data = "$lab/locomo10.json"
& $base -m eval.wire_locomo cognex $data "$lab/wire-baseline.jsonl" --executable $base
& $base -m eval.wire_locomo cognex $data "$lab/wire-final.jsonl" --executable $modern
& $base -m eval.wire_locomo context $data "$lab/wire-context.jsonl" --executable $context
& $base -m eval.wire_locomo official $data "$lab/wire-official.jsonl" --executable $official
& $base -m eval.wire_locomo official $data "$lab/wire-keyword.jsonl" --executable $official --keyword
& $modern -m eval.wire_qa "$lab" "$lab/wire-baseline.jsonl" "$lab/wire-final.jsonl" "$lab/wire-context.jsonl" "$lab/wire-official.jsonl" "$lab/wire-keyword.jsonl"
```

For [Engram 3.7.2](https://github.com/Gentleman-Programming/engram/releases/tag/v3.7.2), verify the release checksum and extract the binary to `$lab/engram/engram.exe`. Run `& $base -m eval.wire_locomo engram $data "$lab/wire-engram.jsonl" --executable "$lab/engram/engram.exe"`. Only score complete runs.

One SDK 1.30 client launches each server with isolated storage per conversation. Replay each text turn, then each original question. The separate keyword sensitivity run uses the longest word. Score the first five distinct returned source IDs. The final printed line is cumulative. Each row repeats the conversation's ingest time, so sum it once per group. Search timing includes the MCP round trip and parsing. Bytes measure the compact serialized result. Wire QA rejoins returned IDs with original turns before applying the same reader and judge. It prints filename, total cases, correct answers and correct negatives. This isolates source selection from differences in snippet length.

## Local regressions and routing

```powershell
foreach ($py in $base,$compat,$modern) {
    foreach ($i in 1..3) { & $py -m eval.compare_memory }
    & $py -m eval.project_recall
}
foreach ($i in 1..3) { & $base -m eval.compare_memory --context-server $context }
& $modern -m eval.check_protocol
& $modern -m eval.tool_selection "$lab/ms-marco-MiniLM-L-6-v2" $released $base $modern
```

The comparison emits separate coding and content-only rows. Compare medians across three trials per workload. Project recall measures exact source recovery and cross-project hits. The protocol probe uses raw 2026-07-28 messages and Tasks. Tool selection uses [MS MARCO MiniLM](https://huggingface.co/Xenova/ms-marco-MiniLM-L-6-v2) to rank tool names and descriptions on 24 fixed intents and 12 supplemental coding cases. The additional cases use modern names. Compare them only between eight-tool versions. The branch challenge prompts were visible during tuning. It does not generate arguments or measure a live agent.
