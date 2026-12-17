"""Stage 3: group tags into storylines (threads) and judge where each one ended up."""

from __future__ import annotations

import asyncio
import itertools
import re
from collections import Counter, defaultdict
from collections.abc import Awaitable, Callable
from datetime import UTC, date, datetime

from sqlmodel import Session, delete, select

from app import llm
from app.models import (
    SENSITIVE_CATEGORIES,
    Chunk,
    ContextDoc,
    Conversation,
    Tag,
    Thread,
    ThreadEvidence,
)
from app.pipeline import prompts
from app.services import get_settings, longest_streak, tz_of, window_for

MAX_THREADS = 30
MAX_EVIDENCE = 60
IGNORED_THEMES = {"everyday questions"}
BACKGROUND_CHARS = 12000  # total budget for memory and project notes in the merge call
NOTE_CHARS = 500
RELATED_NOTES = 2
_WORD = re.compile(r"[a-z0-9]{4,}")


def background(session: Session, private: set[str]) -> list[dict]:
    """Memory files and projects the person keeps, minus notes in private categories.

    Projects first (they name pursuits), then memories, newest first, within a budget.
    """
    docs = session.exec(select(ContextDoc)).all()
    docs = [d for d in docs if d.sensitivity == "none" or d.sensitivity not in private]
    docs.sort(key=lambda d: (d.kind != "project", -(d.updated.timestamp() if d.updated else 0)))
    out, used = [], 0
    for d in docs:
        note = " ".join(d.text.split())[:NOTE_CHARS]
        if used + len(note) > BACKGROUND_CHARS:
            break
        used += len(note)
        out.append({"kind": d.kind, "title": d.title, "note": note})
    return out


def _words(text: str) -> set[str]:
    return set(_WORD.findall(text.lower()))


def related_notes(
    notes: list[dict], name: str, members: list[str], labels: list[str]
) -> list[dict]:
    """The few background notes that share the most words with one storyline."""
    want = _words(" ".join([name, *members, *labels]))
    if not want:
        return []
    scored = []
    for n in notes:
        title_hits = len(want & _words(n["title"]))
        body_hits = len(want & _words(n["note"]))
        score = 3 * title_hits + body_hits
        if title_hits or body_hits >= 3:
            scored.append((score, n))
    scored.sort(key=lambda x: x[0], reverse=True)
    return [n for _, n in scored[:RELATED_NOTES]]


def _tag_rows(session: Session) -> list[tuple[Tag, Conversation]]:
    rows = session.exec(
        select(Tag, Conversation)
        .join(Chunk, Chunk.id == Tag.chunk_id)
        .join(Conversation, Conversation.id == Chunk.conversation_id)
    ).all()
    return [(t, c) for t, c in rows if c.started is not None]


def _sample(items: list, n: int) -> list:
    if len(items) <= n:
        return items
    step = len(items) / n
    return [items[int(i * step)] for i in range(n)]


def _gaps(days: list[date]) -> dict | None:
    """Longest pause between active days, and whether activity resumed after it."""
    if len(days) < 2:
        return None
    best = max(itertools.pairwise(days), key=lambda p: (p[1] - p[0]).days)
    return {
        "days": (best[1] - best[0]).days,
        "from": best[0].isoformat(),
        "to": best[1].isoformat(),
    }


def thread_sensitivity(tags: list[Tag]) -> str:
    if any(t.sensitivity == "crisis" for t in tags):
        return "crisis"
    counts = Counter(t.sensitivity for t in tags if t.sensitivity and t.sensitivity != "none")
    if counts:
        label, n = counts.most_common(1)[0]
        if n / len(tags) >= 0.3:
            return label
    return "none"


async def run(
    session: Session,
    usage: llm.Usage,
    progress: Callable[[int, int], Awaitable[None]],
) -> dict:
    settings = get_settings(session)
    tz = tz_of(settings)
    w = window_for(settings)
    rows = _tag_rows(session)

    session.exec(delete(ThreadEvidence))
    session.exec(delete(Thread))
    session.commit()

    by_theme: dict[str, list[tuple[Tag, Conversation]]] = defaultdict(list)
    for t, c in rows:
        if t.theme and t.theme not in IGNORED_THEMES:
            by_theme[t.theme].append((t, c))

    # Rank raw themes by active days, then ask the model to merge near-duplicates.
    def days_of(items: list[tuple[Tag, Conversation]]) -> set[date]:
        return {c.started.replace(tzinfo=UTC).astimezone(tz).date() for _, c in items}

    ranked = sorted(by_theme, key=lambda k: len(days_of(by_theme[k])), reverse=True)[:150]
    private = {c for c in SENSITIVE_CATEGORIES if not (settings.sensitivity or {}).get(c)}
    notes = background(session, private)
    await progress(0, 1)
    groups: list[dict] = []
    if ranked:
        merge = await llm.complete_json(
            settings.model_year,
            "merge",
            prompts.MERGE,
            {
                "themes": [
                    {
                        "label": k,
                        "count": len(by_theme[k]),
                        "goals": sum(1 for t, _ in by_theme[k] if t.kind == "goal"),
                        "skills": sum(1 for t, _ in by_theme[k] if t.kind == "skill"),
                        "examples": sorted({t.label for t, _ in by_theme[k]})[:5],
                    }
                    for k in ranked
                ],
                "background": notes,
            },
            usage,
            max_tokens=4000,
        )
        groups = [g for g in merge.get("groups", []) if isinstance(g, dict) and g.get("members")]
    # Any theme the model left out becomes its own group.
    assigned = {m for g in groups for m in g["members"]}
    for k in ranked:
        if k not in assigned:
            groups.append({"name": k[:1].upper() + k[1:], "kind": "interest", "members": [k]})

    candidates = []
    for g in groups:
        items = [it for m in g["members"] if m in by_theme for it in by_theme[m]]
        if not items:
            continue
        items.sort(key=lambda it: it[1].started)
        days = sorted(days_of(items))
        candidates.append((g, items, days))
    candidates.sort(key=lambda x: len(x[2]), reverse=True)
    candidates = candidates[:MAX_THREADS]

    total = len(candidates)
    done = 0
    await progress(done, total)
    sem = asyncio.Semaphore(2 if settings.model_year.startswith("ollama") else 6)
    end_local = min(w.end, datetime.now(UTC)).astimezone(tz).date()

    async def judge(g: dict, items: list, days: list[date]) -> dict:
        nonlocal done
        evidence = [
            {
                "date": c.started.replace(tzinfo=UTC).astimezone(tz).date().isoformat(),
                "kind": t.kind,
                "label": t.label,
                "quote": t.quote or "",
            }
            for t, c in _sample(items, MAX_EVIDENCE)
        ]
        async with sem:
            result = await llm.complete_json(
                settings.model_year,
                "thread",
                prompts.THREAD,
                {
                    "name": g["name"],
                    "kind": g.get("kind"),
                    "first_seen": days[0].isoformat(),
                    "last_seen": days[-1].isoformat(),
                    "active_days": len(days),
                    "days_since_last_seen": (end_local - days[-1]).days,
                    "evidence": evidence,
                    "related_notes": related_notes(
                        notes, g["name"], g["members"], [t.label for t, _ in items[:40]]
                    ),
                },
                usage,
                max_tokens=600,
            )
        done += 1
        await progress(done, total)
        return result

    judged = await asyncio.gather(*(judge(*c) for c in candidates))

    for (g, items, days), j in zip(candidates, judged, strict=True):
        tags = [t for t, _ in items]
        months = [0] * 12
        for d in days:
            months[d.month - 1] += 1
        status = (
            j.get("status")
            if j.get("status") in {"done", "in_motion", "on_the_table", "evolved"}
            else "in_motion"
        )
        try:
            conf = max(0.0, min(1.0, float(j.get("confidence", 0.5))))
        except (TypeError, ValueError):
            conf = 0.5
        kind_counts = Counter(t.kind for t in tags)
        thread = Thread(
            name=str(g["name"])[:60],
            theme=g["members"][0],
            first_seen=datetime.combine(days[0], datetime.min.time(), tzinfo=UTC),
            last_seen=datetime.combine(days[-1], datetime.min.time(), tzinfo=UTC),
            status_guess=status,
            confidence=conf,
            sensitivity=thread_sensitivity(tags),
            kind=g.get("kind") if g.get("kind") in {"goal", "skill", "interest"} else "interest",
            summary=str(j.get("summary", ""))[:300],
            before=str(j.get("before", ""))[:300],
            after=str(j.get("after", ""))[:300],
            active_days=len(days),
            data={
                "months": months,
                "streak": longest_streak(set(days)),
                "gap": _gaps(days),
                "kinds": dict(kind_counts),
                "emotions": dict(Counter(t.label for t in tags if t.kind == "emotion")),
                "members": g["members"],
            },
        )
        session.add(thread)
        session.flush()
        seen: set[tuple[int, int]] = set()
        for t, c in items:
            if (t.id, c.id) in seen:
                continue
            seen.add((t.id, c.id))
            session.add(ThreadEvidence(thread_id=thread.id, tag_id=t.id, conversation_id=c.id))
    session.commit()
    return {"threads": len(candidates), "themes": len(ranked)}
