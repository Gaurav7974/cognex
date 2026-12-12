import pytest

from eval.check_pairs import answer_pairs
from eval.mem0_adapter import CognexClient
from eval.memory_curve import metrics


def test_macro_recall_and_strict_prefix():
    rows = [
        {"gold": 2, "negative": False, "ranks": [1, 3], "sizes": [512, 1, 3], "ms": 1},
        {"gold": 1, "negative": False, "ranks": [2], "sizes": [2001, 3], "ms": 2},
        {"gold": 1, "negative": True, "ranks": [], "sizes": [], "ms": 150},
    ]
    result = metrics(rows)
    assert result["eligible"] == 2
    assert result["top5"]["recall"] == 1
    assert result["mrr"] == 0.75
    assert result["prefix512"] == 0.25
    assert result["prefix2000"] == 0.5
    assert result["p95"] == 150
    assert result["empty"] == 1


@pytest.mark.asyncio
async def test_adapter_isolates_histories_and_preserves_roles():
    async with CognexClient() as client:
        await client.add(
            [{"role": "user", "content": "sapphirequartz", "has_answer": True}],
            "alpha",
            timestamp=0,
        )
        with pytest.raises(RuntimeError):
            await client.add([], "beta")
        hits = await client.search("sapphirequartz", "alpha", 5)
        assert hits[0]["memory"] == "1970-01-01T00:00:00+00:00\nuser: sapphirequartz"
        await client.add([{"role": "assistant", "content": "ruby"}], "beta")
        with pytest.raises(ValueError):
            await client.search("sapphirequartz", "alpha", 5)
        assert await client.search("sapphirequartz", "beta", 5) == []
        with pytest.raises(ValueError):
            await client.search("ruby", "beta", 201)


@pytest.mark.asyncio
async def test_duplicate_pairs_keep_first_position():
    async with CognexClient() as client:
        for text in ("alpha", "alpha", "bravo"):
            await client.add([{"role": "user", "content": text}], "a", timestamp=10)
        assert (await client.search("alpha", "a", 5))[0]["id"] == "0"
        assert (await client.search("bravo", "a", 5))[0]["id"] == "2"
        assert client.duplicates == 1
        with pytest.raises(RuntimeError):
            await client.add([], "a")


def test_answer_credit_requires_the_labeled_pair():
    turns = [{"content": text} for text in ("A", "B", "C", "D", "E")]
    turns[2]["has_answer"] = True

    def pairs(messages):
        return [messages[i : i + 2] for i in range(0, len(messages), 2)]

    keys, labeled = answer_pairs([("s1", "", turns), ("s2", "", turns)], pairs, {"s1"})
    assert keys == [None, "s1", None, None, None, None]
    assert labeled == {"s1"}
