"""Claude export: a flat list of conversations, each with a linear chat_messages list."""

from __future__ import annotations

from pathlib import PurePosixPath
from typing import Any

from app.importers import (
    ImportFormatError,
    NormContext,
    NormConversation,
    NormMessage,
    parse_iso,
)

ROLES = {"human": "user", "user": "user", "assistant": "assistant"}


def _message_text(m: dict[str, Any]) -> str:
    blocks = m.get("content")
    if isinstance(blocks, list):
        parts = [
            b.get("text", "")
            for b in blocks
            if isinstance(b, dict) and b.get("type") == "text" and b.get("text")
        ]
        if parts:
            return "\n\n".join(parts).strip()
    text = m.get("text")
    return text.strip() if isinstance(text, str) else ""


def parse(items: list[Any]) -> list[NormConversation]:
    out: list[NormConversation] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        cid = item.get("uuid")
        if not cid:
            raise ImportFormatError("A Claude conversation has no uuid.")
        messages: list[NormMessage] = []
        for m in item.get("chat_messages") or []:
            role = ROLES.get(str(m.get("sender", "")).lower())
            text = _message_text(m)
            if not role or not text:
                continue
            messages.append(NormMessage(role, text, parse_iso(m.get("created_at"))))
        stamps = [m.timestamp for m in messages if m.timestamp]
        out.append(
            NormConversation(
                source="claude",
                external_id=str(cid),
                title=item.get("name") or None,
                started=min(stamps) if stamps else parse_iso(item.get("created_at")),
                ended=max(stamps) if stamps else parse_iso(item.get("updated_at")),
                messages=messages,
            )
        )
    return out


# --- Projects and memories (background context, not conversations) ----------------

MAX_DOC_CHARS = 4000


def parse_projects(items: list[Any]) -> list[NormContext]:
    """Projects: name, description, custom instructions and the names of the knowledge files.

    Knowledge file contents can be long reference material, so only the first lines are kept.
    """
    out: list[NormContext] = []
    for p in items:
        if not isinstance(p, dict) or not p.get("uuid") or p.get("is_starter_project"):
            continue
        parts = []
        if (p.get("description") or "").strip():
            parts.append(p["description"].strip())
        if (p.get("prompt_template") or "").strip():
            parts.append("Instructions: " + p["prompt_template"].strip())
        for d in p.get("docs") or []:
            if not isinstance(d, dict):
                continue
            head = str(d.get("content") or "").strip()[:400]
            parts.append(f"File {d.get('filename') or 'untitled'}: {head}")
        out.append(
            NormContext(
                source="claude",
                kind="project",
                external_id=f"project:{p['uuid']}",
                title=str(p.get("name") or "Untitled project").strip(),
                text="\n\n".join(parts)[:MAX_DOC_CHARS],
                updated=parse_iso(p.get("updated_at")) or parse_iso(p.get("created_at")),
            )
        )
    return out


def _title_from_path(path: str) -> str:
    stem = PurePosixPath(path).stem.replace("-", " ").replace("_", " ").strip()
    return stem[:1].upper() + stem[1:] if stem else "Memory"


def parse_memories(items: list[Any]) -> list[NormContext]:
    """Memories, in either layout:
    - split export: memories/<account>.json = {"memory_files": [{"path", "content", "updated_at"}]}
    - older single zip: memories.json = [{"conversations_memory": "...",
      "project_memories": {"<project uuid>": "..."}}]
    """
    out: list[NormContext] = []
    for m in items:
        if not isinstance(m, dict):
            continue
        for f in m.get("memory_files") or []:
            if not isinstance(f, dict) or not str(f.get("content") or "").strip():
                continue
            path = str(f.get("path") or "")
            out.append(
                NormContext(
                    source="claude",
                    kind="memory",
                    external_id=f"memory:{path}",
                    title=_title_from_path(path),
                    text=str(f["content"]).strip()[:MAX_DOC_CHARS],
                    updated=parse_iso(f.get("updated_at")),
                )
            )
        general = m.get("conversations_memory")
        if isinstance(general, str) and general.strip():
            out.append(
                NormContext(
                    "claude",
                    "memory",
                    "memory:general",
                    "Memory",
                    general.strip()[:MAX_DOC_CHARS],
                    None,
                )
            )
        per_project = m.get("project_memories")
        if isinstance(per_project, dict):
            for pid, text in per_project.items():
                if isinstance(text, str) and text.strip():
                    out.append(
                        NormContext(
                            "claude",
                            "memory",
                            f"memory:project:{pid}",
                            "Project memory",
                            text.strip()[:MAX_DOC_CHARS],
                            None,
                        )
                    )
    return out
