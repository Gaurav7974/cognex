import json
from io import StringIO
from pathlib import Path

import pytest

from cognex import DecisionLedger, MemoryEntry, MemoryStore
from cognex_mcp import server
from cognex_mcp.export import export_project


def test_recall_ranks_terms_before_recency(tmp_path):
    ledger = DecisionLedger(tmp_path / "db")
    try:
        expected = ledger.record(
            "cli", reasoning="Queue owns invoice retries", project="p"
        )
        ledger.record("cli", context="Invoice storage", project="p")
        ledger.record("cli", alternatives=("invoice retries",), project="q")
        hits = ledger.find_similar(
            "Why did we choose invoice retries?", project="p", limit=1
        )
        assert [h.id for h in hits] == [expected.id]
        assert not ledger.find_similar("why did we?", project="p")
        assert not ledger.find_similar("% _", project="p")
        assert not ledger.find_similar("voice", project="p")
        assert len(ledger.find_similar("", project="p")) == 2
    finally:
        ledger.close()


def test_markdown_export_is_read_only_and_scoped(tmp_path):
    db = tmp_path / "memory #1.db"
    store = MemoryStore(db)
    ledger = DecisionLedger(db)
    try:
        old = store.save(MemoryEntry(project="p", content="obsolete"))
        store.save(
            MemoryEntry(project="p", content="current\n# untrusted"), supersedes=old.id
        )
        store.save(MemoryEntry(project="q", content="unrelated memory"))
        ledger.record(
            "cli", reasoning="reason", alternatives=("alternative",), project="p"
        )
        ledger.record("cli", reasoning="unrelated decision", project="q")
    finally:
        ledger.close()
        store.close()
    original = db.read_bytes()
    output = StringIO()
    export_project(str(db), "p", output)
    assert db.read_bytes() == original
    text = output.getvalue()
    assert "current\n    # untrusted" in text
    assert "alternative" in text and "reason" in text
    assert "unrelated" not in text and "obsolete" not in text


def test_export_never_initializes_a_missing_db(tmp_path):
    path = tmp_path / "missing.db"
    with pytest.raises(ValueError):
        export_project(str(path), "", StringIO())
    with pytest.raises(FileNotFoundError):
        export_project(str(path), "p", StringIO())
    assert not path.exists()


def test_plugin_events_and_missing_project(tmp_path, monkeypatch):
    plugin = Path(server.__file__).parent / "plugin"
    hooks = json.loads((plugin / "hooks/hooks.json").read_text())["hooks"]
    assert set(hooks) == {"SessionStart", "PreCompact"}
    db = tmp_path / "missing.db"
    monkeypatch.delenv("COGNEX_PROJECT", raising=False)
    monkeypatch.setattr(
        "sys.argv", ["cognex", "hook", "--host", "claude", "--db-path", str(db)]
    )
    with pytest.raises(SystemExit) as error:
        server.main()
    assert error.value.code == 2
    assert not db.exists()
