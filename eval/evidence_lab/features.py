"""Cache lexical features only. One independent vocabulary per conversation."""

import math
import pickle
import re
import sys
from collections import Counter
from pathlib import Path

from corpus import groups


def words(text):
    for term in re.findall(r"[a-z0-9]+", text.lower()):
        if len(term) > 4 and term.endswith("s") and not term.endswith("ss"):
            term = term[:-1]
        yield term


def features(turns, cases):
    queries = [set(words(q)) for q, *_ in cases]
    vocab = set.union(*queries)
    rows, df = [], Counter()
    for session in turns:
        parts = []
        for speaker, text in session:
            terms = list(words(text))
            counts = Counter(w for w in terms if w in vocab)
            parts.append((speaker, len(terms), counts, len(text.encode())))
        rows.append(parts)
        df.update(set().union(*(c.keys() for _, _, c, _ in parts)))
    weights = {w: math.log((len(rows) + 1) / (df[w] + 0.5)) for w in df}
    return rows, weights, queries


if __name__ == "__main__":
    root, out = map(Path, sys.argv[1:])
    for name in ("long", "loco"):
        with (out / f"{name}.pkl").open("wb") as stream:
            for i, keys, turns, docs, cases in groups(root, name):
                pickle.dump((i, keys, cases, features(turns, cases)), stream)
