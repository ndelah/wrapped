"""Parsers for AI chat exports. Each maps one export to the common shape below.

Formats follow third-party documentation; check them against a real export of each source.
Unknown fields are ignored; missing required fields raise ImportFormatError with a clear message.
"""

from __future__ import annotations

import json
import zipfile
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import PurePosixPath
from typing import IO, Any


class ImportFormatError(ValueError):
    pass


@dataclass
class NormMessage:
    role: str  # "user" | "assistant"
    text: str
    timestamp: datetime | None


@dataclass
class NormConversation:
    source: str
    external_id: str
    title: str | None
    started: datetime | None
    ended: datetime | None
    messages: list[NormMessage] = field(default_factory=list)


def parse_iso(value: Any) -> datetime | None:
    if not value or not isinstance(value, str):
        return None
    try:
        dt = datetime.fromisoformat(value)
    except ValueError:
        return None
    return dt.astimezone(UTC) if dt.tzinfo else dt.replace(tzinfo=UTC)


def parse_unix(value: Any) -> datetime | None:
    if value is None:
        return None
    try:
        return datetime.fromtimestamp(float(value), tz=UTC)
    except (TypeError, ValueError, OSError):
        return None


@dataclass
class NormContext:
    """Background the person keeps: a Claude memory file or a Claude project."""

    source: str
    kind: str  # "memory" | "project"
    external_id: str
    title: str
    text: str
    updated: datetime | None


@dataclass
class ParsedExport:
    source: str  # "claude" | "chatgpt"
    conversations: list[NormConversation] = field(default_factory=list)
    context: list[NormContext] = field(default_factory=list)
    has_conversations: bool = False


class SkippedExport(Exception):
    pass


# Parts of the split Claude export (one zip each) that Wrapped does not read.
UNUSED_PARTS = {
    "artifacts": "artifacts",
    "design_chats": "design chats",
    "claude_code_cloud": "Claude Code sessions",
    "reflections": "feedback",
    "users.json": "account details",
    "login_history.json": "login history",
}

ACCEPTED = (
    "Wrapped reads conversations-*.zip (every part), projects-*.zip and memories-*.zip "
    "from a Claude export, the older single Claude zip, or a ChatGPT export zip."
)


def _visible(name: str) -> bool:
    parts = PurePosixPath(name).parts
    return (
        not name.endswith("/")
        and not any(p.startswith(("._", "__MACOSX")) for p in parts)
        and PurePosixPath(name).name != ".DS_Store"
    )


def _load(z: zipfile.ZipFile, name: str) -> Any:
    try:
        return json.loads(z.read(name))
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise ImportFormatError(f"{name} is not valid JSON: {exc}") from exc


def _read_zip(fp: IO[bytes] | str) -> tuple[list[Any], list[Any], list[Any], list[str], bool]:
    """Return conversation, project and memory items, every file name, and whether a
    conversations file was present."""
    try:
        z = zipfile.ZipFile(fp)
    except zipfile.BadZipFile as exc:
        raise ImportFormatError("This file is not a zip archive.") from exc
    conversations: list[Any] = []
    projects: list[Any] = []
    memories: list[Any] = []
    with z:
        names = sorted(n for n in z.namelist() if _visible(n))
        found_conversations = False
        for name in names:
            path = PurePosixPath(name)
            if not name.endswith(".json"):
                continue
            if path.name.startswith("conversations") and len(path.parts) <= 2:
                found_conversations = True
                data = _load(z, name)
                if isinstance(data, dict) and "conversations" in data:
                    data = data["conversations"]
                if not isinstance(data, list):
                    raise ImportFormatError(f"{name} should hold a list of conversations.")
                conversations.extend(data)
            elif path.name == "projects.json" or "projects" in path.parts[:-1]:
                data = _load(z, name)
                projects.extend(data if isinstance(data, list) else [data])
            elif path.name == "memories.json" or "memories" in path.parts[:-1]:
                data = _load(z, name)
                memories.extend(data if isinstance(data, list) else [data])
    return conversations, projects, memories, names, found_conversations


def detect_source(items: list[Any]) -> str:
    for item in items[:20]:
        if isinstance(item, dict):
            if "chat_messages" in item:
                return "claude"
            if "mapping" in item:
                return "chatgpt"
    raise ImportFormatError(
        "Could not tell whether this is a Claude or ChatGPT export: "
        "no chat_messages or mapping fields found."
    )


def _unused_reason(names: list[str]) -> str | None:
    labels = []
    for n in names:
        path = PurePosixPath(n)
        key = path.parts[0] if len(path.parts) > 1 else path.name
        label = UNUSED_PARTS.get(key)
        if label is None:
            return None
        if label not in labels:
            labels.append(label)
    if not labels:
        return None
    return f"This part of the Claude export ({', '.join(labels)}) is not used by Wrapped."


def parse_export(fp: IO[bytes] | str) -> ParsedExport:
    """Parse any supported export zip. Raises SkippedExport for known parts we do not use."""
    from app.importers import chatgpt, claude

    items, projects, memories, names, found = _read_zip(fp)
    if not names:
        raise ImportFormatError(f"This zip is empty. {ACCEPTED}")
    if not found and not projects and not memories:
        reason = _unused_reason(names)
        if reason:
            raise SkippedExport(reason)
        shown = ", ".join(names[:3]) + (", ..." if len(names) > 3 else "")
        raise ImportFormatError(
            f"Wrapped does not recognise this file (it holds {shown}). {ACCEPTED}"
        )
    out = ParsedExport(source="claude", has_conversations=found)
    if items:
        out.source = detect_source(items)
        parser = claude.parse if out.source == "claude" else chatgpt.parse
        out.conversations = parser(items)
    if projects or memories:
        if out.source != "claude":
            # ChatGPT exports have no files like these; ignore rather than guess.
            return out
        out.context = claude.parse_projects(projects) + claude.parse_memories(memories)
        names_by_id = {
            c.external_id.removeprefix("project:"): c.title
            for c in out.context
            if c.kind == "project"
        }
        for c in out.context:
            pid = c.external_id.removeprefix("memory:project:")
            if c.external_id.startswith("memory:project:") and pid in names_by_id:
                c.title = f"Project memory: {names_by_id[pid]}"
    return out
