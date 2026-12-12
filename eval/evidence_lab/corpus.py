"""Public datasets only. Never pass evidence, question type or source IDs to rankers."""

import hashlib
import json
import re
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

DATASETS = {
    "long": ("longmemeval_s_cleaned.json",
             "d6f21ea9d60a0d56f34a05b609c79c88a451d2ae03597821ea3d5a9678c3a442"),
    "loco": ("locomo10.json",
             "79fa87e90f04081343b8c8debecb80a9a6842b76a7aa537dc9fdf651ea698ff4"),
}


def file_digest(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def stream_records(path, block_size=256 * 1024):
    """Decode a top-level JSON array of objects, retaining one record at a time."""
    decoder = json.JSONDecoder()
    state = "start"
    buffer = ""
    with path.open(encoding="utf8") as stream:
        while True:
            block = stream.read(block_size)
            buffer += block
            pos = 0
            while pos < len(buffer):
                char = buffer[pos]
                if char.isspace():
                    pos += 1
                    continue
                if state == "start" and char == "[":
                    state = "first"
                elif state in ("first", "separator") and char == "]":
                    state = "done"
                elif state == "separator" and char == ",":
                    state = "record"
                elif state in ("first", "record") and char == "{":
                    try:
                        row, pos = decoder.raw_decode(buffer, pos)
                    except json.JSONDecodeError:
                        if not block:
                            raise
                        break
                    yield row
                    state = "separator"
                    continue
                else:
                    raise ValueError("Expected a JSON array of benchmark records")
                pos += 1
            buffer = buffer[pos:]
            if not block:
                if state != "done":
                    raise ValueError("Truncated benchmark dataset")
                return


def dataset(root, name):
    filename, digest = DATASETS[name]
    path = root / filename
    if file_digest(path) != digest:
        raise ValueError("Unexpected benchmark revision")
    return stream_records(path)


def groups(root, name):
    for i, row in enumerate(dataset(root, name)):
        if name == "long":
            keys = row["haystack_session_ids"]
            turns = [[(t["role"], t["content"]) for t in session]
                     for session in row["haystack_sessions"]]
            docs = [date + "\n" + "\n".join(f"{s}: {t}" for s, t in session)
                    for date, session in zip(row["haystack_dates"], turns, strict=True)]
            cases = [(row["question"], row["answer_session_ids"],
                      row["question_id"].endswith("_abs"), row["question_type"])]
        else:
            keys, turns, docs, cases = [], [], [], []
            conv = row["conversation"]
            for k, session in conv.items():
                if re.fullmatch(r"session_\d+", k):
                    for t in session:
                        keys.append(t["dia_id"])
                        turns.append([(t["speaker"], t["text"])])
                        docs.append(f"{conv[k + '_date_time']} {t['speaker']}: {t['text']}")
            for q in row["qa"]:
                cases.append((q["question"], q["evidence"], q["category"] == 5,
                              str(q["category"])))
        yield i, keys, turns, docs, cases


def baseline(root, out):
    from cognex import MemoryEntry, MemoryStore

    for name in ("loco", "long"):
        with (out / f"{name}.jsonl").open("w", encoding="utf8") as stream:
            for i, keys, _, docs, cases in groups(root, name):
                with TemporaryDirectory() as tmp:
                    store = MemoryStore(Path(tmp) / "memory.db")
                    try:
                        store.save_many([MemoryEntry(id=str(j), content=d)
                                         for j, d in enumerate(docs)])
                        hits = [[int(m.id) for m in store.search(query=q, limit=5)]
                                for q, *_ in cases]
                        print(json.dumps(hits), file=stream, flush=True)
                    finally:
                        store.close()
                if i % 50 == 0:
                    print(name, i, flush=True)


if __name__ == "__main__":
    baseline(Path(sys.argv[1]), Path(sys.argv[2]))
