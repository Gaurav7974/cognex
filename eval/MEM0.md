# Local Cognex and Mem0 OSS evaluation

Use a fresh directory outside the checkout. No cloud account is required. This is a retrieval experiment with an optional local extractive QA check. It does not reproduce Mem0's hosted answer accuracy.

## Setup

Run from the Cognex root in PowerShell. The reference environment was Windows, Python 3.14.5, and [memory-benchmarks at 4b61c5d](https://github.com/mem0ai/memory-benchmarks/tree/4b61c5d31b9c668a12b4f5e78064248a02c82d2b). Downloads need network access. The evaluation runs locally. These commands install only into a disposable environment.

```powershell
$work = Join-Path $env:TEMP ("memory-run-" + [guid]::NewGuid())
$lab = Join-Path $work "inputs"
$suite = Join-Path $work "suite"
$py = Join-Path $work "env\Scripts\python.exe"
New-Item -ItemType Directory $work
git clone --filter=blob:none --sparse https://github.com/mem0ai/memory-benchmarks.git $suite
git -C $suite sparse-checkout set benchmarks
git -C $suite checkout 4b61c5d31b9c668a12b4f5e78064248a02c82d2b
python -m venv "$work\env"
& $py -m pip install . -r "$suite\requirements.txt" mem0ai==2.2.1 qdrant-client==1.20.1 numpy==2.5.5 onnxruntime==1.32.0 tokenizers==0.23.3 mcp==2.3.0
& $py -m eval.fetch_public $lab
$model = "$lab\bge-small-en-v1.5"
New-Item -ItemType Directory "$model\onnx" -Force
$base = "https://huggingface.co/BAAI/bge-small-en-v1.5/resolve/5c38ec7c405ec4b44b94cc5a9bb96e735b38267a"
foreach ($f in "tokenizer.json","onnx/model.onnx") {
    Invoke-WebRequest "$base/$f" -OutFile "$model/$f"
}
$env:PYTHONPATH = "$PWD;$suite"
$env:MEM0_DIR = "$work\mem0"
$env:MEM0_TELEMETRY = "false"
$env:HF_HUB_OFFLINE = "1"
$env:TOKENIZERS_PARALLELISM = "false"
$env:OMP_NUM_THREADS = "1"
$env:OPENBLAS_NUM_THREADS = "1"
$env:PYTHONUTF8 = "1"
$env:TQDM_DISABLE = "1"
Set-Location $work
```

The reusable inputs can instead point to existing downloads. The dataset loader rejects mismatched SHA-256 digests. The benchmark installation is separate from the package runtime. Use one command at a time. Each output path must be new.

## Original text and whole sessions

```powershell
& $py -m eval.memory_curve $lab locomo cx-locomo.gz
& $py -m eval.memory_curve $lab locomo mem-locomo.gz --mem0-model $model
& $py -m eval.memory_curve $lab long cx-long.gz
```

Each search requests at most 200 results once. Scoring uses prefixes of the returned order. Every dated LoCoMo turn or full LongMemEval session is one document. Raw text comes from the same loader as [the earlier public evaluation](public_memory.py). The output records evidence ranks and token counts without source text. The last stdout line includes timings, document counts and cumulative database sizes. Setup and insertion time includes opening each history. File sizes exclude shared dependencies and model weights.

## Mem0 benchmark runner

```powershell
& $py -m eval.mem0_adapter locomo $lab run-locomo
& $py -m eval.mem0_adapter locomo $lab memup-locomo --mem0-model $model
& $py -m eval.mem0_adapter longmemeval $lab run-longmemeval
& $py -m eval.score_mem0 locomo $lab run-locomo run-locomo.gz
& $py -m eval.score_mem0 locomo $lab memup-locomo memup-locomo.gz
& $py -m eval.score_mem0 longmemeval $lab run-longmemeval run-longmemeval.gz
& $py -m eval.check_pairs $lab run-longmemeval run-longmemeval.gz cx-long.gz strict-long.gz
```

The adapter runs the pinned upstream CLI in predict-only mode with one worker. It supplies a serial client, disables partial checkpoints and replaces unused hosted model clients. Histories are buffered until the first search. Ignore the upstream latency field because it includes the first write. Entire output folders contain raw dataset content and belong outside Git. The adapter keeps the earliest ordinal for exactly identical dated inputs. Search scores encode rank order only.

The local scorer checks each returned message against its original turn or pair before assigning evidence credit. Multiple pairs from one session earn at most one hit for that session. The reader gets excerpts from five results. The local judge evaluates extracted spans, with no generative LLM. Score files contain counts and booleans, excluding prompts, text and answers.

## Optional extended Mem0 runs

These two LongMemEval comparisons were left out of the laptop run. The message-pair run can take hours. Run each command separately.

```powershell
& $py -m eval.memory_curve $lab long mem-long.gz --mem0-model $model
& $py -m eval.mem0_adapter longmemeval $lab memup-longmemeval --mem0-model $model
& $py -m eval.score_mem0 longmemeval $lab memup-longmemeval memup-longmemeval.gz
```

Use a fresh shell after the experiment so the temporary Python path and environment settings do not carry over.
