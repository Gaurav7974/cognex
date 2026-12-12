import json

import pytest

from cognex_mcp.server import _prompt


def prompt_text(name, **args):
    return _prompt(name, args).messages[0].content.text


def test_topic_query_is_quoted_and_scoped():
    topic = 'retries "after timeout"'
    text = prompt_text("what-do-you-know", project="billing", topic=topic)
    assert "filters.project" in text and '"billing"' in text
    assert json.dumps(topic) in text
    assert "source IDs" in text


def test_standup_checks_dated_project_evidence():
    text = prompt_text("daily-standup", project="payments")
    assert "filters.project" in text and '"payments"' in text
    assert "recall" in text and "dates" in text
    assert "query=" not in text


def test_missing_project_requires_scope_before_recall():
    for name in ("what-do-you-know", "daily-standup"):
        text = prompt_text(name)
        assert "session_handle" in text
        assert "project before searching" in text


def test_resume_requires_manifest_and_keeps_it_as_quoted_data():
    with pytest.raises(ValueError, match="manifest_json"):
        prompt_text("resume-handoff")
    manifest = '{"notes":"verify the queue",\n"project":"billing"}'
    text = prompt_text("resume-handoff", manifest_json=manifest)
    assert "handoff_resume" in text and "ready" in text
    assert json.dumps(manifest) in text
    assert manifest not in text
