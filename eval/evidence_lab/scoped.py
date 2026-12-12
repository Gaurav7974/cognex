"""One local SQLite store per conversation. No model, network or server processes."""

import sys
from collections import defaultdict
from pathlib import Path
from statistics import mean
from tempfile import TemporaryDirectory

from cognex import MemoryEntry, MemoryStore
from cognex.evidence import search_evidence
from cognex_mcp.sanitizer import sanitize_query
from corpus import groups


def evaluate(root, linked):
    scores = defaultdict(list)
    for _, keys, turns, docs, cases in groups(root, "loco"):
        with TemporaryDirectory() as tmp:
            store = MemoryStore(Path(tmp) / "trial.db")
            try:
                entries = []
                for i, (key, doc) in enumerate(zip(keys, docs, strict=True)):
                    tags = []
                    if linked:
                        speaker, _ = turns[i][0]
                        tags.append("speaker-" + speaker.lower())
                        if i and keys[i - 1].split(":")[0] == key.split(":")[0]:
                            author, text = turns[i - 1][0]
                            if author != speaker and "?" in text:
                                tags.append("reply-" + entries[-1].id)
                    entries.append(MemoryEntry(project="trial", content=doc, tags=tuple(tags)))
                store.save_many(entries)
                sources = {e.id: key for e, key in zip(entries, keys, strict=True)}
                for question, labels, negative, category in cases:
                    if negative or not labels:
                        continue
                    args = dict(query=sanitize_query(question), project="trial", limit=5)
                    for name, results in (("default", store.search(**args)),
                                          ("evidence", search_evidence(store, **args))):
                        hits = [sources[m.id] for m in results]
                        gold = set(labels)
                        found = gold.intersection(hits)
                        row = (len(found) / len(gold), bool(found), gold <= set(hits),
                               bool(gold.intersection(hits[:1])))
                        for group in ("all", category):
                            scores[group, name].append(row)
            finally:
                store.close()
    print("category mode n recall5 hit5 all5 hit1")
    for label, rows in sorted(scores.items()):
        print(*label, len(rows), *(round(100 * mean(col), 2) for col in zip(*rows)))


if __name__ == "__main__":
    evaluate(Path(sys.argv[1]), "--linked" in sys.argv)
