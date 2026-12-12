"""Compare lexical retrieval and local extractive QA on two public datasets."""

import argparse
import json
import re
from pathlib import Path
from statistics import mean
from tempfile import TemporaryDirectory
from time import perf_counter

import numpy as np
import onnxruntime as ort
from tokenizers import Tokenizer

from cognex import MemoryEntry, MemoryStore

if __package__:
    from .evidence_lab.corpus import dataset as dataset_records
else:
    from evidence_lab.corpus import dataset as dataset_records


class Model:
    def __init__(self, path, size):
        self.tokens = Tokenizer.from_file(str(path / "tokenizer.json"))
        self.tokens.enable_truncation(max_length=size)
        options = ort.SessionOptions()
        options.intra_op_num_threads = 3
        self.model = ort.InferenceSession(str(path / "model_quantized.onnx"), options)
        self.names = [i.name for i in self.model.get_inputs()]

    def run(self, left, right):
        pair = self.tokens.encode(left, right)
        arrays = (pair.ids, pair.attention_mask, pair.type_ids)
        inputs = {k: np.array([v], dtype=np.int64) for k, v in zip(self.names, arrays)}
        return pair, self.model.run(None, inputs)


def groups(root, dataset):
    if dataset == "long":
        data = dataset_records(root, "long")
        for q in data:
            docs = {}
            for key, date, turns in zip(q["haystack_session_ids"], q["haystack_dates"],
                                        q["haystack_sessions"], strict=True):
                docs[key] = date + "\n" + "\n".join(t["role"] + ": " + t["content"] for t in turns)
            yield docs, [(q["question"], str(q["answer"]), set(q["answer_session_ids"]),
                          q["question_id"].endswith("_abs"))]
    else:
        data = dataset_records(root, "loco")
        for row in data:
            conversation = row["conversation"]
            docs = {}
            for key, turns in conversation.items():
                if re.fullmatch(r"session_\d+", key):
                    for turn in turns:
                        docs[turn["dia_id"]] = (
                            f"{conversation[key + '_date_time']} {turn['speaker']}: {turn['text']}"
                        )
            yield docs, [(q["question"], str(q.get("answer", "")), set(q["evidence"]),
                          q["category"] == 5) for q in row["qa"]]


def terms(text):
    return set(re.findall(r"\w+", text.casefold()))


def file_search(path, query):
    words = terms(query)
    docs = json.loads(path.read_text(encoding="utf-8"))
    scores = {key: len(terms(text) & words) for key, text in docs.items()}
    return sorted((key for key in scores if scores[key]), key=scores.get, reverse=True)[:5]


def answer(model, question, hits):
    if not hits:
        return ""
    words = terms(question)
    passages = []
    for doc in hits:
        windows = [doc[i:i + 270] for i in range(0, len(doc), 200)]
        passages.append(max(windows, key=lambda w: len(words & terms(w)))[:155])
    text = "\n".join(passages)
    pair, (start, end) = model.run(question, text)
    spans = [(start[0, i] + end[0, j], i, j) for i, sid in enumerate(pair.sequence_ids)
             if sid == 1 for j in range(i, min(i + 16, len(pair.ids) - 1))]
    if not spans:
        return ""
    _, i, j = max(spans)
    return text[pair.offsets[i][0]:pair.offsets[j][1]].strip()


def judge(model, predicted, gold, negative):
    if negative:
        return not predicted
    if not predicted or not gold:
        return False
    for a, b in ((predicted, gold), (gold, predicted)):
        _, (logits,) = model.run(a, b)
        if logits[0].argmax() != 0:
            return False
    return True


def evaluate(root, dataset, systems, output):
    reader = Model(root / "distilbert-base-cased-distilled-squad", 256)
    grader = Model(root / "mobilebert-uncased-mnli", 96)
    rows = []
    with output.open("x", encoding="utf-8") as stream:
        for index, (docs, cases) in enumerate(groups(root, dataset)):
            with TemporaryDirectory() as tmp:
                path = Path(tmp) / "notes.json"
                path.write_text(json.dumps(docs), encoding="utf-8")
                store = MemoryStore(Path(tmp) / "eval.db")
                try:
                    store.save_many([MemoryEntry(id=k, content=v) for k, v in docs.items()])
                    for n, (query, gold, evidence, negative) in enumerate(cases):
                        for system in systems:
                            start = perf_counter()
                            if system == "file":
                                keys = file_search(path, query)
                            else:
                                keys = [m.id for m in store.search(query=query, limit=5)]
                            ms = (perf_counter() - start) * 1000
                            prediction = answer(reader, query, [docs[k] for k in keys])
                            row = dict(group=index, case=n, system=system, ms=round(ms, 3),
                                       negative=negative, evidence=len(evidence),
                                       found=len(evidence.intersection(keys)),
                                       prediction=prediction,
                                       correct=judge(grader, prediction, gold, negative))
                            stream.write(json.dumps(row) + "\n")
                            rows.append(row)
                    stream.flush()
                finally:
                    store.close()
    for system in systems:
        subset = [r for r in rows if r["system"] == system]
        if len(subset) != (500 if dataset == "long" else 1986):
            raise ValueError("Incomplete evaluation")
        labeled = [r for r in subset if r["evidence"] and not r["negative"]]
        print(dataset, system, json.dumps(dict(
            n=len(subset), labeled=len(labeled),
            recall5=mean(r["found"] / r["evidence"] for r in labeled),
            hit5=mean(r["found"] > 0 for r in labeled),
            judged_correct=sum(r["correct"] for r in subset),
            negative_correct=sum(r["correct"] and r["negative"] for r in subset),
            p95_ms=float(np.percentile([r["ms"] for r in subset], 95)),
        )), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    parser.add_argument("dataset", choices=["long", "locomo"])
    parser.add_argument("output", type=Path)
    parser.add_argument("--cognex-only", action="store_true")
    args = parser.parse_args()
    evaluate(args.root, args.dataset, ["cognex"] if args.cognex_only else ["file", "cognex"],
             args.output)
