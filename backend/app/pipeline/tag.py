"""Stage 2: split window conversations into chunks and tag each with a small model."""

from __future__ import annotations

import asyncio
import hashlib
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC

from sqlmodel import Session, delete, select

from app import llm
from app.models import (
    SENSITIVE_CATEGORIES,
    Chunk,
    Conversation,
    Message,
    Tag,
    TagCache,
    Thread,
    ThreadEvidence,
)
from app.pipeline import prompts
from app.services import conversations_in_window, get_settings, window_for

CHUNK_CHARS = 12_000  # about 3,000 tokens
ASSISTANT_CHARS = 600  # assistant replies are context only; keep them short
KINDS = {"topic", "goal", "struggle", "skill", "value", "emotion"}
# A few unusable replies are skipped; more than this fails the stage.
MAX_SKIPPED = 3
MAX_SKIPPED_SHARE = 0.1
SENSITIVITIES = set(SENSITIVE_CATEGORIES) | {"none", "crisis"}


@dataclass
class PlannedChunk:
    conversation_id: int
    first_position: int
    last_position: int
    text: str

    @property
    def tokens(self) -> int:
        return len(self.text) // 4

    @property
    def content_hash(self) -> str:
        return hashlib.sha256(self.text.encode()).hexdigest()


def plan_chunks(session: Session) -> list[PlannedChunk]:
    settings = get_settings(session)
    w = window_for(settings)
    out: list[PlannedChunk] = []
    for conv in conversations_in_window(session, w):
        msgs = session.exec(
            select(Message).where(Message.conversation_id == conv.id).order_by(Message.position)
        ).all()
        msgs = [
            m for m in msgs if m.timestamp is None or w.contains(m.timestamp.replace(tzinfo=UTC))
        ]
        if not any(m.role == "user" for m in msgs):
            continue
        day = conv.started.date().isoformat() if conv.started else "unknown date"
        header = f"[{day}] {conv.title or 'Untitled'}\n"
        buf: list[str] = []
        size = 0
        first = prev = msgs[0].position
        for m in msgs:
            text = " ".join(m.text.split())
            if m.role == "assistant":
                text = text[:ASSISTANT_CHARS] + ("..." if len(text) > ASSISTANT_CHARS else "")
                line = f"Assistant: {text}"
            else:
                line = f"User: {text[:CHUNK_CHARS]}"
            if buf and size + len(line) > CHUNK_CHARS:
                out.append(PlannedChunk(conv.id, first, prev, header + "\n".join(buf)))
                buf, size, first = [], 0, m.position
            buf.append(line)
            size += len(line)
            prev = m.position
        if buf:
            out.append(PlannedChunk(conv.id, first, prev, header + "\n".join(buf)))
    return out


def _clean(item: dict) -> dict | None:
    kind = str(item.get("kind", "")).lower()
    if kind not in KINDS:
        return None
    label = str(item.get("label", "")).strip().lower()[:80]
    theme = str(item.get("theme", "")).strip().lower()[:60] or label
    if not label:
        return None
    sens = str(item.get("sensitivity", "none")).lower()
    try:
        conf = max(0.0, min(1.0, float(item.get("confidence", 0.5))))
    except (TypeError, ValueError):
        conf = 0.5
    return {
        "kind": kind,
        "label": label,
        "theme": theme,
        "quote": str(item.get("quote") or "")[:160] or None,
        "sensitivity": sens if sens in SENSITIVITIES else "none",
        "confidence": conf,
    }


async def run(
    session: Session,
    usage: llm.Usage,
    progress: Callable[[int, int], Awaitable[None]],
) -> dict:
    settings = get_settings(session)
    model = settings.model_tag
    planned = plan_chunks(session)

    # Derived tables downstream of tags are rebuilt by the year stage.
    session.exec(delete(ThreadEvidence))
    session.exec(delete(Thread))
    session.exec(delete(Tag))
    session.exec(delete(Chunk))
    session.commit()

    cached = {
        c.content_hash: c.items
        for c in session.exec(select(TagCache).where(TagCache.model == model)).all()
    }
    todo = [p for p in planned if p.content_hash not in cached]
    sem = asyncio.Semaphore(2 if model.startswith("ollama") else 8)
    done = len(planned) - len(todo)
    await progress(done, len(planned))
    results: dict[str, list] = {}
    lock = asyncio.Lock()

    failures: list[dict] = []
    titles = (
        {
            c.id: (c.title or "Untitled", c.started.date().isoformat() if c.started else None)
            for c in session.exec(
                select(Conversation).where(Conversation.id.in_({p.conversation_id for p in todo}))
            ).all()
        }
        if todo
        else {}
    )

    async def one(p: PlannedChunk) -> None:
        nonlocal done
        try:
            async with sem:
                data = await llm.complete_json(
                    model,
                    "tag",
                    prompts.TAG,
                    {"excerpt": p.text},
                    usage,
                    max_tokens=2000,
                    allow_partial=True,
                )
        except llm.ModelOutputError as exc:
            # One bad reply should not throw away the whole stage. Record it and go on;
            # it is not cached, so the next run retries just this chunk.
            title, day = titles.get(p.conversation_id, ("Untitled", None))
            async with lock:
                failures.append(
                    {
                        "conversation": title,
                        "date": day,
                        "messages": f"{p.first_position}-{p.last_position}",
                        **exc.details,
                    }
                )
                done += 1
            await progress(done, len(planned))
            return
        raw = data.get("items", [])
        items = (
            [c for c in (_clean(i) for i in raw if isinstance(i, dict)) if c]
            if isinstance(raw, list)
            else []
        )
        async with lock:
            results[p.content_hash] = items
            session.merge(TagCache(content_hash=p.content_hash, model=model, items=items))
            session.commit()
            done += 1
        await progress(done, len(planned))

    await asyncio.gather(*(one(p) for p in todo))
    cached.update(results)

    if failures and len(failures) > max(MAX_SKIPPED, len(todo) * MAX_SKIPPED_SHARE):
        raise llm.ModelOutputError(
            f"tag: {len(failures)} of {len(todo)} excerpts got an unusable reply from {model}. "
            f"First error: {failures[0].get('error')}",
            {
                "task": "tag",
                "model": model,
                "failed_chunks": len(failures),
                "total_chunks": len(todo),
                "failures": failures[:20],
            },
        )

    n_tags = 0
    for p in planned:
        chunk = Chunk(
            conversation_id=p.conversation_id,
            first_position=p.first_position,
            last_position=p.last_position,
            token_count=p.tokens,
            content_hash=p.content_hash,
        )
        session.add(chunk)
        session.flush()
        for item in cached.get(p.content_hash, []):
            session.add(Tag(chunk_id=chunk.id, **item))
            n_tags += 1
    session.commit()
    out = {"chunks": len(planned), "cached": len(planned) - len(todo), "tags": n_tags}
    if failures:
        out["skipped"] = len(failures)
        out["_details"] = {
            "warning": f"{len(failures)} of {len(todo)} excerpts were skipped because the model "
            "reply could not be used. They will be retried on the next run.",
            "failures": failures[:20],
        }
    return out
