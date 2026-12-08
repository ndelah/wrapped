"""ChatGPT export: each conversation is a tree (`mapping`); the kept branch ends at current_node."""

from __future__ import annotations

from typing import Any

from app.importers import ImportFormatError, NormConversation, NormMessage, parse_unix

TEXT_TYPES = {"text", "multimodal_text"}


def _parts_text(content: dict[str, Any]) -> str:
    if content.get("content_type") not in TEXT_TYPES:
        return ""
    parts = content.get("parts") or []
    texts = [p for p in parts if isinstance(p, str) and p.strip()]
    return "\n\n".join(texts).strip()


def _kept_branch(mapping: dict[str, Any], current: str | None) -> list[dict[str, Any]]:
    if not current or current not in mapping:
        # Fall back to the newest leaf.
        leaves = [n for n in mapping.values() if not n.get("children")]
        if not leaves:
            return []
        current = max(
            leaves, key=lambda n: ((n.get("message") or {}).get("create_time") or 0)
        )["id"]
    chain: list[dict[str, Any]] = []
    seen: set[str] = set()
    node_id: str | None = current
    while node_id and node_id in mapping and node_id not in seen:
        seen.add(node_id)
        node = mapping[node_id]
        chain.append(node)
        node_id = node.get("parent")
    chain.reverse()
    return chain


def parse(items: list[Any]) -> list[NormConversation]:
    out: list[NormConversation] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        cid = item.get("conversation_id") or item.get("id")
        if not cid:
            raise ImportFormatError("A ChatGPT conversation has no id.")
        mapping = item.get("mapping") or {}
        messages: list[NormMessage] = []
        for node in _kept_branch(mapping, item.get("current_node")):
            msg = node.get("message")
            if not msg:
                continue
            role = (msg.get("author") or {}).get("role")
            if role not in ("user", "assistant"):
                continue
            if (msg.get("metadata") or {}).get("is_visually_hidden_from_conversation"):
                continue
            if msg.get("recipient", "all") != "all":
                continue  # assistant messages addressed to tools
            text = _parts_text(msg.get("content") or {})
            if not text:
                continue
            messages.append(NormMessage(role, text, parse_unix(msg.get("create_time"))))
        stamps = [m.timestamp for m in messages if m.timestamp]
        out.append(
            NormConversation(
                source="chatgpt",
                external_id=str(cid),
                title=item.get("title") or None,
                started=min(stamps) if stamps else parse_unix(item.get("create_time")),
                ended=max(stamps) if stamps else parse_unix(item.get("update_time")),
                messages=messages,
            )
        )
    return out
