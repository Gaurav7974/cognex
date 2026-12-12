# Reproduce the memory comparisons

Run from the repository root in a clean PowerShell 7 session. Use a fresh absolute directory outside the checkout for each trial. Outputs opened exclusively will refuse to overwrite existing files. Keep the datasets, predictions and weights outside Git. Setup requires network access. Scoring uses CPU inference without hosted models.

## Environments

The reference setup used CPython 3.14.5, Windows. These example commands reproduce the package choices. The complete setup sequence from an empty cache is unverified. Transitive dependencies and hardware can affect results.

```powershell
$lab = Join-Path $env:TEMP ("cognex-" + [guid]::NewGuid())
New-Item -ItemType Directory -Path $lab
$env:PYTHONUTF8 = "1"
foreach ($name in "modern","compat","released") {
    python -m venv "$lab/$name"
}
$modern = "$lab/modern/Scripts/python.exe"
$compat = "$lab/compat/Scripts/python.exe"
$released = "$lab/released/Scripts/python.exe"
& $modern -m pip install . mcp==2.3.0
& $compat -m pip install . mcp==1.30.0
& $released -m pip install cognex==0.2.0 mcp==1.30.0
& $modern -m pip install numpy==2.4.6 onnxruntime==1.26.0 tokenizers==0.23.1
& $modern -m eval.fetch_public "$lab"
```

The [fetch script](fetch_public.py) checks SHA-256 for all eight inputs, including files already on disk. It uses [LongMemEval-S cleaned](https://huggingface.co/datasets/xiaowu0162/longmemeval-cleaned), [LoCoMo10](https://github.com/snap-research/locomo/blob/main/data/locomo10.json) and quantized ONNX models with their tokenizers from Xenova. Stop on a checksum mismatch.

Run the [release measurements](../docs/benchmarks/0.3.0.md#reproduction) in the same shell. For the separate local comparison, use the [Mem0 instructions](MEM0.md).
