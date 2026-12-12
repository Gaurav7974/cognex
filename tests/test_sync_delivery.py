from dataclasses import replace
from datetime import timedelta

import pytest

from cognex import MemoryEntry, MemoryStore, migrations
from cognex.models import StateUnit
from cognex_mcp.context import CognexContext
from cognex_sync.client import SyncClient
from cognex_sync.delta import DeltaComputer
from cognex_sync.server import SyncServer


@pytest.fixture
def peers(tmp_path, monkeypatch):
    monkeypatch.setenv("COGNEX_TEST_ENV", "true")
    for key in ("HOME", "USERPROFILE"):
        monkeypatch.setenv(key, str(tmp_path))
    left = CognexContext(str(tmp_path / "left.db"))
    right = CognexContext(str(tmp_path / "right.db"))
    try:
        yield left, right
    finally:
        left.close()
        right.close()


async def test_sync_real_peers_correct_delete_and_replay(peers):
    left, right = peers
    server = SyncServer(port=0, context=left)
    await server.start()
    try:
        client = SyncClient("127.0.0.1", server.server.sockets[0].getsockname()[1], context=right)
        a = left.engine.store
        b = right.engine.store
        first = a.save(MemoryEntry(content="Net 30", project="app", valid_to="2099-01-01"))
        unit = left.unit_store.save(StateUnit(content="Keep history", project="app"))
        decision = left.ledger.record("billing", project="app")
        assert (await client.pull_and_merge())["stats"]["memories"] == 1
        assert b.lookup(first.id).content == "Net 30"
        assert right.unit_store.get(unit.unit_id) == unit
        assert right.ledger.get(decision.id) == decision
        left.ledger.record_outcome(decision.id, "accepted", True)
        current = a.save(MemoryEntry(content="Net 60", project="app"), supersedes=first.id)
        assert (await client.pull_and_merge())["stats"]["memories"] == 2
        assert right.ledger.get(decision.id).outcome_success is True
        assert [m.content for m in b.search(project="app")] == ["Net 60"]
        assert b.lookup(first.id).superseded_by == current.id
        assert b.lookup(current.id).recorded_at == current.recorded_at
        assert (await client.pull_and_merge())["stats"]["memories"] == 0
        assert (await client.push())["stats"]["memories"] == 0
        assert b.delete(current.id)
        assert (await client.push())["stats"]["memories"] == 1
        assert a.lookup(current.id) is None
        assert not a.search(project="app")
        assert (await client.pull_and_merge())["stats"]["memories"] == 0
    finally:
        await server.stop()


def test_bad_delta_keeps_original_and_does_not_advance(peers, monkeypatch):
    left, right = peers
    a, b = left.engine.store, right.engine.store
    first = a.save(MemoryEntry(content="original", project="app", tags=("billing",)))
    args = b, right.ledger, right.unit_store, right.audit
    remote = replace(first, created_at=first.created_at + timedelta(seconds=2), trust=8)
    with pytest.raises(ValueError, match="Trust"):
        DeltaComputer.apply_delta(a, left.ledger, left.unit_store, left.audit,
                                  {"memories": [remote.as_dict()]})
    assert a.lookup(first.id).content == "original"
    delta = DeltaComputer.compute_delta(a, left.ledger, left.unit_store, {})
    DeltaComputer.apply_delta(*args, delta)
    a.save(MemoryEntry(content="replacement", project="app"), supersedes=first.id)
    clock = DeltaComputer.compute_vector_clock(*args[:3])
    changes = DeltaComputer.compute_delta(a, left.ledger, left.unit_store, clock)

    def fail(*args):
        raise RuntimeError("index failure")

    with monkeypatch.context() as patch:
        patch.setattr(b, "_save_chunks", fail)
        with pytest.raises(RuntimeError, match="index failure"):
            DeltaComputer.apply_delta(*args, changes)
    assert DeltaComputer.compute_vector_clock(*args[:3]) == clock
    assert [m.id for m in b.search(query="original", tags=("billing",))] == [first.id]
    assert not b.lookup(first.id).superseded_by
    assert DeltaComputer.apply_delta(*args, changes)["memories"] == 2
    assert DeltaComputer.apply_delta(*args, changes)["memories"] == 0


def test_v24_populated_upgrade(tmp_path, monkeypatch):
    path = tmp_path / "legacy.db"
    with monkeypatch.context() as patch:
        patch.setattr(migrations, "MIGRATIONS", [m for m in migrations.MIGRATIONS if m[0] <= 24])
        legacy = MemoryStore(path)
        first = legacy.save(MemoryEntry(content="v1", project="app"))
        replacement = legacy.save(MemoryEntry(content="v2", project="app"), supersedes=first.id)
        legacy.close()
    ctx = CognexContext(str(path))
    try:
        snapshot = DeltaComputer.compute_delta(ctx.engine.store, ctx.ledger, ctx.unit_store, {})
        assert {item["id"] for item in snapshot["memories"]} == {first.id, replacement.id}
        assert ctx.engine.store.resolve(first.id, "app")[0].id == replacement.id
        assert [m.id for m in ctx.engine.store.search(project="app")] == [replacement.id]
    finally:
        ctx.close()


def test_divergent_corrections_are_rejected_without_partial_import(peers):
    left, right = peers
    a = left.engine.store, left.ledger, left.unit_store
    b = right.engine.store, right.ledger, right.unit_store
    base = a[0].save(MemoryEntry(content="A", project="project"))
    DeltaComputer.apply_delta(*b, right.audit, DeltaComputer.compute_delta(*a, {}))
    left_fact = a[0].save(MemoryEntry(content="B", project="project"), supersedes=base.id)
    right_fact = b[0].save(MemoryEntry(content="C", project="project"), supersedes=base.id)
    for src, dest, audit, expected in ((a, b, right.audit, right_fact), (b, a, left.audit, left_fact)):
        clock = DeltaComputer.compute_vector_clock(*dest)
        changes = DeltaComputer.compute_delta(*src, clock)
        with pytest.raises(ValueError, match="Conflicting corrections"):
            DeltaComputer.apply_delta(*dest, audit, changes)
        assert [m.id for m in dest[0].search()] == [expected.id]
        assert DeltaComputer.compute_vector_clock(*dest) == clock
