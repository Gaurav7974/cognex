import json

import pytest

from eval.evidence_lab.corpus import stream_records
from eval.evidence_lab.protocol import validated_prefix


def test_streaming_preserves_utf8_and_record_boundaries(tmp_path):
    path = tmp_path / "records.json"
    data = [{"name": "\u0928\u092e", "history": [{"text": 'quoted "],{"'}]}, {"id": 2}]
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf8")
    for size in (1, 7, 2048):
        assert list(stream_records(path, size)) == data
    for malformed in ('[{},]', '[{"text":', '[{}', '{}', '[] extra', '[{}{}]'):
        path.write_text(malformed)
        with pytest.raises(ValueError):
            list(stream_records(path, 1))


def test_resume_rejects_other_build_or_wrong_cases(tmp_path):
    path = tmp_path / "existing.jsonl"
    identity = {"build": "a", "dataset": "d"}
    row = {"run": identity, "group": 0, "case": 0}
    path.write_text(json.dumps(row) + "\n")
    assert validated_prefix(path, identity, iter([(0, 0)])) == 1
    for key in ("dataset", "build"):
        with pytest.raises(ValueError):
            validated_prefix(path, {**identity, key: "other"}, iter([(0, 0)]))
    with pytest.raises(ValueError):
        validated_prefix(path, identity, iter([(0, 1)]))
    path.write_text((json.dumps(row) + "\n") * 2)
    with pytest.raises(ValueError):
        validated_prefix(path, identity, iter([(0, 0), (0, 1)]))
