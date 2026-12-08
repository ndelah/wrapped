"""Claude export: a flat list of conversations, each with a linear chat_messages list."""

from __future__ import annotations

from typing import Any

from app.importers import ImportFormatError, NormConversation, NormMessage, parse_iso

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
