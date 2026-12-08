import io
import json
import zipfile

import pytest

from app.importers import ImportFormatError, parse_export


def test_claude_export(exports):
    source, convs = parse_export(str(exports[0]))
    assert source == "claude"
    assert len(convs) > 50
    c = convs[0]
    assert c.external_id and c.started and c.messages
    assert {m.role for m in convs[5].messages} <= {"user", "assistant"}
    # Messages whose text lives only in content blocks are still read.
    assert all(m.text for conv in convs for m in conv.messages)


def test_chatgpt_export_follows_kept_branch(exports):
    source, convs = parse_export(str(exports[1]))
    assert source == "chatgpt"
    texts = [m.text for c in convs for m in c.messages]
    assert not any("(draft, discarded)" in t for t in texts)
    assert not any(t == "search results..." for t in texts)  # tool nodes skipped
    roles = {m.role for c in convs for m in c.messages}
    assert roles == {"user", "assistant"}
    assert all(c.started.tzinfo for c in convs)


def _zip(files):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for name, data in files.items():
            z.writestr(name, data if isinstance(data, str) else json.dumps(data))
    buf.seek(0)
    return buf


def test_nested_folder_and_errors():
    conv = {
        "uuid": "a",
        "name": "x",
        "chat_messages": [{"sender": "human", "text": "hi?", "created_at": "2026-01-02T03:04:05Z"}],
    }
    source, convs = parse_export(_zip({"export/conversations.json": [conv]}))
    assert source == "claude" and convs[0].messages[0].text == "hi?"

    with pytest.raises(ImportFormatError):
        parse_export(_zip({"other.json": []}))
    with pytest.raises(ImportFormatError):
        parse_export(_zip({"conversations.json": [{"foo": 1}]}))
    with pytest.raises(ImportFormatError):
        parse_export(io.BytesIO(b"not a zip"))


def test_committed_minimal_fixtures_import():
    from pathlib import Path

    root = Path(__file__).resolve().parents[2] / "fixtures"
    counts = {}
    for name in ("claude-export-minimal.zip", "chatgpt-export-minimal.zip"):
        source, convs = parse_export(str(root / name))
        counts[source] = len(convs)
        assert all(c.messages for c in convs)
    assert counts == {"claude": 19, "chatgpt": 16}
