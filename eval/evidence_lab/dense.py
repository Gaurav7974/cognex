"""Optional LoCoMo dense baseline using a local BGE-small-en-v1.5 ONNX snapshot."""

import sys
from pathlib import Path

import numpy as np
import onnxruntime as ort
from tokenizers import Tokenizer

from corpus import groups


def encode(texts, model, tokenizer):
    order = sorted(range(len(texts)), key=lambda i: len(texts[i]))
    result = np.empty((len(texts), 384), dtype=np.float32)
    for start in range(0, len(order), 32):
        idx = order[start:start + 32]
        pairs = tokenizer.encode_batch([texts[j] for j in idx])
        ids = np.array([p.ids for p in pairs], dtype=np.int64)
        mask = np.array([p.attention_mask for p in pairs], dtype=np.int64)
        vectors = model.run(None, dict(input_ids=ids, attention_mask=mask,
                                       token_type_ids=np.zeros_like(ids)))[0][:, 0]
        result[idx] = vectors / np.linalg.norm(vectors, axis=1, keepdims=True)
    return result


if __name__ == "__main__":
    root, out, path = map(Path, sys.argv[1:])
    tokenizer = Tokenizer.from_file(str(path / "tokenizer.json"))
    tokenizer.enable_padding()
    tokenizer.enable_truncation(max_length=256)
    options = ort.SessionOptions()
    options.intra_op_num_threads = 4
    model = ort.InferenceSession(str(path / "onnx/model.onnx"), options)
    for i, _, turns, _, cases in groups(root, "loco"):
        docs = [f"{s}: {t}" for [(s, t)] in turns]
        queries = [q for q, *_ in cases]
        vec = encode(queries + docs, model, tokenizer)
        n = len(queries)
        np.save(out / f"bge{i}.npy", vec[:n] @ vec[n:].T)
        print(i, len(docs), flush=True)
