import math

import pytest

from eval.scale import measure
from eval.score_ranks import scores


def test_partial_evidence_at_cutoff():
    result = scores(2, [2, 11])
    assert result["recall1"] == 0
    assert result["recall5"] == result["recall10"] == 0.5
    assert result["mrr10"] == 0.5
    assert result["ndcg10"] == pytest.approx(1 / (math.log2(3) + 1))
    assert not any(scores(2, []).values())


@pytest.mark.parametrize("ranks", [[0], [1, 1], [2, 1], [1, 2, 3]])
def test_invalid_evidence_ranks(ranks):
    with pytest.raises(ValueError):
        scores(2, ranks)


def test_small_scale_sample():
    result = measure(100)
    assert result["records"] == 100
    assert result["storage_bytes"] > 0
    for label in ("ticket", "topic"):
        samples = result[label]["ms"]
        assert len(samples) == 50
        assert result[label]["p95_ms"] == sorted(samples)[47]
