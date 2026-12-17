import io
import json
import zipfile

import pytest

from app.importers import ImportFormatError, SkippedExport, parse_export


def test_claude_export(exports):
    parsed = parse_export(str(exports[0]))
    source, convs = parsed.source, parsed.conversations
    assert source == "claude"
    assert len(convs) > 50
    c = convs[0]
    assert c.external_id and c.started and c.messages
    assert {m.role for m in convs[5].messages} <= {"user", "assistant"}
    # Messages whose text lives only in content blocks are still read.
    assert all(m.text for conv in convs for m in conv.messages)


def test_chatgpt_export_follows_kept_branch(exports):
    parsed = parse_export(str(exports[1]))
    source, convs = parsed.source, parsed.conversations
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
    parsed = parse_export(_zip({"export/conversations.json": [conv]}))
    assert parsed.source == "claude" and parsed.conversations[0].messages[0].text == "hi?"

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
        parsed = parse_export(str(root / name))
        counts[parsed.source] = len(parsed.conversations)
        assert all(c.messages for c in parsed.conversations)
    assert counts == {"claude": 19, "chatgpt": 16}


def test_split_claude_export_parts(tmp_path, exports):
    """The newer Claude export: conversations-000.zip, projects-000.zip, memories-000.zip, ..."""
    from app.fixtures.synthetic import build_claude_context

    conv_part = tmp_path / "conversations-000.zip"
    with zipfile.ZipFile(exports[0]) as src, zipfile.ZipFile(conv_part, "w") as dst:
        dst.writestr("conversations.json", src.read("conversations.json"))
    parsed = parse_export(str(conv_part))
    assert parsed.source == "claude" and len(parsed.conversations) > 50

    projects, memories = build_claude_context(tmp_path)
    p = parse_export(str(projects))
    assert not p.conversations
    assert [c.title for c in p.context] == ["Learning Rust"]  # starter project skipped
    assert "Instructions:" in p.context[0].text and "parser-notes.md" in p.context[0].text

    m = parse_export(str(memories))
    assert {c.title for c in m.context} == {"Marathon training", "Partner", "Health notes"}
    assert all(c.kind == "memory" and c.updated for c in m.context)


def test_old_memories_json_layout():
    parsed = parse_export(
        _zip(
            {
                "conversations.json": [],
                "projects.json": [{"uuid": "p1", "name": "Wedding plans", "docs": []}],
                "memories.json": [
                    {"conversations_memory": "Likes running.", "project_memories": {"p1": "Venue"}}
                ],
            }
        )
    )
    titles = {c.title for c in parsed.context}
    assert titles == {"Wedding plans", "Memory", "Project memory: Wedding plans"}


def test_unused_and_unknown_parts():
    with pytest.raises(SkippedExport, match="design chats"):
        parse_export(_zip({"design_chats/a.json": {}, "design_chats/b.json": {}}))
    with pytest.raises(SkippedExport, match="login history"):
        parse_export(_zip({"users.json": [], "login_history.json": []}))
    with pytest.raises(ImportFormatError, match="does not recognise.*holds photo.json"):
        parse_export(_zip({"photo.json": {}}))
    with pytest.raises(ImportFormatError, match="empty"):
        parse_export(_zip({}))
