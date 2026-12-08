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
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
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


def read_conversation_files(fp: IO[bytes] | str) -> tuple[list[Any], set[str]]:
    """Read every conversations*.json in a zip (at any depth). Returns items and all file names."""
    try:
        z = zipfile.ZipFile(fp)
    except zipfile.BadZipFile as exc:
        raise ImportFormatError("This file is not a zip archive.") from exc
    with z:
        names = {PurePosixPath(n).name for n in z.namelist()}
        targets = sorted(
            n
            for n in z.namelist()
            if PurePosixPath(n).name.startswith("conversations")
            and n.endswith(".json")
            and not PurePosixPath(n).name.startswith("._")
        )
        if not targets:
            raise ImportFormatError("No conversations.json found in this zip.")
        items: list[Any] = []
        for name in targets:
            try:
                data = json.loads(z.read(name))
            except json.JSONDecodeError as exc:
                raise ImportFormatError(f"{name} is not valid JSON: {exc}") from exc
            if isinstance(data, dict) and "conversations" in data:
                data = data["conversations"]
            if not isinstance(data, list):
                raise ImportFormatError(f"{name} should hold a list of conversations.")
            items.extend(data)
    return items, names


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


def parse_export(fp: IO[bytes] | str) -> tuple[str, list[NormConversation]]:
    from app.importers import chatgpt, claude

    items, _names = read_conversation_files(fp)
    source = detect_source(items)
    parser = claude.parse if source == "claude" else chatgpt.parse
    return source, parser(items)
