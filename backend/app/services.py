"""Import, year window and plain stats. No model calls here."""

from __future__ import annotations

import hashlib
import re
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import IO
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlmodel import Session, delete, select

from app.importers import NormContext, NormConversation, parse_export
from app.models import ContextDoc, Conversation, ImportBatch, Message, Settings, Stat

# --- Import -----------------------------------------------------------------


def import_export(session: Session, fp: IO[bytes] | str, file_name: str) -> ImportBatch:
    """Import one zip. Raises ImportFormatError (unknown file) or SkippedExport (unused part)."""
    parsed = parse_export(fp)
    batch = ImportBatch(
        source=parsed.source,
        file_name=file_name,
        conversations=len(parsed.conversations),
        projects=sum(1 for c in parsed.context if c.kind == "project"),
        memories=sum(1 for c in parsed.context if c.kind == "memory"),
    )
    session.add(batch)
    session.flush()
    new = 0
    for nc in parsed.conversations:
        new += _upsert(session, nc, batch.id)
    batch.new_conversations = new
    for ctx in parsed.context:
        _upsert_context(session, ctx, batch.id)
    session.commit()
    session.refresh(batch)
    return batch


def _upsert(session: Session, nc: NormConversation, batch_id: int | None) -> int:
    conv = session.exec(
        select(Conversation).where(
            Conversation.source == nc.source, Conversation.external_id == nc.external_id
        )
    ).first()
    is_new = conv is None
    if conv is None:
        conv = Conversation(source=nc.source, external_id=nc.external_id)
    else:
        session.exec(delete(Message).where(Message.conversation_id == conv.id))
    conv.title = nc.title
    conv.started = nc.started
    conv.ended = nc.ended
    conv.message_count = len(nc.messages)
    conv.batch_id = batch_id
    session.add(conv)
    session.flush()
    for i, m in enumerate(nc.messages):
        session.add(
            Message(
                conversation_id=conv.id,
                role=m.role,
                text=m.text,
                timestamp=m.timestamp,
                position=i,
            )
        )
    return int(is_new)


def batch_holdings(session: Session) -> dict[int, dict[str, int]]:
    """How many conversations and notes each import currently holds.

    Importing the same export again moves its conversations to the newer import, so an
    older copy can end up holding nothing.
    """
    held: dict[int, dict[str, int]] = defaultdict(lambda: {"conversations": 0, "notes": 0})
    for bid in session.exec(select(Conversation.batch_id)).all():
        if bid is not None:
            held[bid]["conversations"] += 1
    for bid in session.exec(select(ContextDoc.batch_id)).all():
        if bid is not None:
            held[bid]["notes"] += 1
    return held


def remove_import(session: Session, batch_id: int) -> dict:
    """Remove one import.

    If another import of the same file and source exists (a duplicate), its conversations and
    notes are handed to that one and kept. Otherwise they are deleted, with everything derived
    from them (messages, chunks, tags, evidence). Card sets already made are kept.
    """
    from app.models import Chunk, Tag, ThreadEvidence

    batch = session.get(ImportBatch, batch_id)
    if batch is None:
        raise KeyError(batch_id)
    twin = session.exec(
        select(ImportBatch)
        .where(
            ImportBatch.id != batch_id,
            ImportBatch.source == batch.source,
            ImportBatch.file_name == batch.file_name,
        )
        .order_by(ImportBatch.id.desc())
    ).first()
    convs = session.exec(select(Conversation).where(Conversation.batch_id == batch_id)).all()
    docs = session.exec(select(ContextDoc).where(ContextDoc.batch_id == batch_id)).all()
    if twin is not None:
        for row in (*convs, *docs):
            row.batch_id = twin.id
            session.add(row)
        session.delete(batch)
        session.commit()
        return {"kept": len(convs) + len(docs), "deleted_conversations": 0, "deleted_notes": 0}
    conv_ids = [c.id for c in convs]
    for i in range(0, len(conv_ids), 500):
        part = conv_ids[i : i + 500]
        chunk_ids = session.exec(select(Chunk.id).where(Chunk.conversation_id.in_(part))).all()
        for j in range(0, len(chunk_ids), 500):
            cpart = chunk_ids[j : j + 500]
            tag_ids = session.exec(select(Tag.id).where(Tag.chunk_id.in_(cpart))).all()
            for k in range(0, len(tag_ids), 500):
                session.exec(
                    delete(ThreadEvidence).where(ThreadEvidence.tag_id.in_(tag_ids[k : k + 500]))
                )
            session.exec(delete(Tag).where(Tag.chunk_id.in_(cpart)))
        session.exec(delete(ThreadEvidence).where(ThreadEvidence.conversation_id.in_(part)))
        session.exec(delete(Chunk).where(Chunk.conversation_id.in_(part)))
        session.exec(delete(Message).where(Message.conversation_id.in_(part)))
        session.exec(delete(Conversation).where(Conversation.id.in_(part)))
    session.exec(delete(ContextDoc).where(ContextDoc.batch_id == batch_id))
    session.delete(batch)
    session.commit()
    return {"kept": 0, "deleted_conversations": len(convs), "deleted_notes": len(docs)}


# Words in a memory or project title that hint at a sensitive category. Titles only: the
# notes themselves are never shown, and a sensitive note is left out of the year model
# unless that category is switched on.
SENSITIVE_HINTS: dict[str, tuple[str, ...]] = {
    "physical_health": ("health", "medical", "doctor", "illness", "injury", "diet"),
    "mental_health": ("mental", "therapy", "therapist", "anxiety", "depression", "burnout"),
    "relationships_and_sex": (
        "partner",
        "dating",
        "wife",
        "husband",
        "girlfriend",
        "boyfriend",
        "relationship",
        "wedding",
    ),
    "family_conflict": (
        "mother",
        "father",
        "mom",
        "dad",
        "sister",
        "brother",
        "family",
        "parents",
        "divorce",
    ),
    "grief_and_loss": ("grief", "funeral", "loss"),
    "money_and_debt": ("salary", "debt", "money", "finance", "budget", "tax", "loan"),
    "legal_issues": ("legal", "lawyer", "court", "lawsuit"),
    "religion_and_politics": ("religion", "church", "faith", "politic"),
    "identity": ("identity", "gender"),
    "substance_use": ("alcohol", "drinking", "drug", "smoking"),
}


def guess_sensitivity(external_id: str, title: str) -> str:
    hay = f"{external_id} {title}".lower()
    if "/people/" in hay:
        return "relationships_and_sex"
    words = re.findall(r"[a-z]+", hay)
    for category, hints in SENSITIVE_HINTS.items():
        if any(w.startswith(h) for w in words for h in hints):
            return category
    return "none"


def _upsert_context(session: Session, ctx: NormContext, batch_id: int | None) -> None:
    doc = session.exec(
        select(ContextDoc).where(
            ContextDoc.source == ctx.source, ContextDoc.external_id == ctx.external_id
        )
    ).first() or ContextDoc(
        source=ctx.source,
        kind=ctx.kind,
        external_id=ctx.external_id,
        title=ctx.title,
        text=ctx.text,
    )
    doc.kind = ctx.kind
    doc.title = ctx.title
    doc.text = ctx.text
    doc.updated = ctx.updated
    doc.sensitivity = guess_sensitivity(ctx.external_id, ctx.title)
    doc.batch_id = batch_id
    session.add(doc)


# --- Year window ---------------------------------------------------------------


@dataclass
class Window:
    start: datetime
    end: datetime
    label: int  # the year the set is named after
    kind: str

    def contains(self, ts: datetime | None) -> bool:
        if ts is None:
            return False
        ts = ts if ts.tzinfo else ts.replace(tzinfo=UTC)
        return self.start <= ts < self.end


def get_settings(session: Session) -> Settings:
    return session.get(Settings, 1)


def tz_of(settings: Settings) -> ZoneInfo:
    try:
        return ZoneInfo(settings.timezone or "UTC")
    except ZoneInfoNotFoundError:
        return ZoneInfo("UTC")


def window_for(settings: Settings, now: datetime | None = None) -> Window:
    now = now or datetime.now(UTC)
    tz = tz_of(settings)
    if settings.year_window == "last_12_months":
        end = now
        return Window(end - timedelta(days=365), end, end.astimezone(tz).year, "last_12_months")
    year = settings.year or now.astimezone(tz).year
    start = datetime(year, 1, 1, tzinfo=tz).astimezone(UTC)
    end = datetime(year + 1, 1, 1, tzinfo=tz).astimezone(UTC)
    return Window(start, end, year, "calendar")


def conversations_in_window(session: Session, w: Window) -> list[Conversation]:
    """Conversations with at least one message inside the window."""
    ids = session.exec(
        select(Message.conversation_id)
        .where(Message.timestamp >= w.start)
        .where(Message.timestamp < w.end)
        .distinct()
    ).all()
    if not ids:
        return []
    return list(
        session.exec(
            select(Conversation).where(Conversation.id.in_(ids)).order_by(Conversation.started)
        ).all()
    )


def years_available(session: Session, settings: Settings) -> list[int]:
    tz = tz_of(settings)
    rows = session.exec(select(Conversation.started).where(Conversation.started.is_not(None)))
    years = Counter(_aware(ts).astimezone(tz).year for ts in rows)
    return sorted(years)


def _aware(ts: datetime) -> datetime:
    return ts if ts.tzinfo else ts.replace(tzinfo=UTC)


# --- Stats -----------------------------------------------------------------------


def longest_streak(days: set[date]) -> dict | None:
    if not days:
        return None
    ordered = sorted(days)
    best = (1, ordered[0], ordered[0])
    run_start, prev, length = ordered[0], ordered[0], 1
    for d in ordered[1:]:
        if d - prev == timedelta(days=1):
            length += 1
        else:
            run_start, length = d, 1
        if length > best[0]:
            best = (length, run_start, d)
        prev = d
    return {"days": best[0], "start": best[1].isoformat(), "end": best[2].isoformat()}


def chronotype(peak_hour: int) -> str:
    if peak_hour >= 21 or peak_hour <= 3:
        return "night_owl"
    if 4 <= peak_hour <= 9:
        return "early_bird"
    if 10 <= peak_hour <= 16:
        return "daytime"
    return "evening"


def compute_stats(session: Session) -> dict:
    """Plain stats over user messages in the window. Written to the stat table."""
    settings = get_settings(session)
    w = window_for(settings)
    tz = tz_of(settings)
    convs = conversations_in_window(session, w)
    conv_ids = [c.id for c in convs]
    msgs = (
        session.exec(
            select(Message).where(Message.conversation_id.in_(conv_ids)).order_by(Message.timestamp)
        ).all()
        if conv_ids
        else []
    )
    user = [m for m in msgs if m.role == "user" and w.contains(_aware_or_none(m.timestamp))]
    hours = [0] * 24
    weekdays = [0] * 7
    month_days: dict[int, set[date]] = defaultdict(set)
    days: set[date] = set()
    for m in user:
        local = _aware(m.timestamp).astimezone(tz)
        hours[local.hour] += 1
        weekdays[local.weekday()] += 1
        days.add(local.date())
        month_days[local.month].add(local.date())
    peak_hour = max(range(24), key=lambda h: hours[h]) if user else None
    questions = [m for m in user if "?" in m.text]
    first_q = questions[0] if questions else (user[0] if user else None)
    last_q = questions[-1] if questions else (user[-1] if user else None)
    total_chars = sum(len(m.text) for m in msgs if w.contains(_aware_or_none(m.timestamp)))
    seed_src = f"{w.label}|{len(convs)}|{len(user)}|{sorted(days)[:1]}|{sorted(days)[-1:]}"
    stats = {
        "window": {
            "start": w.start.isoformat(),
            "end": w.end.isoformat(),
            "label": w.label,
            "kind": w.kind,
            "timezone": str(tz),
        },
        "conversations": len(convs),
        "user_messages": len(user),
        "active_days": len(days),
        "hours": hours,
        "weekdays": weekdays,
        "peak_hour": peak_hour,
        "chronotype": chronotype(peak_hour) if peak_hour is not None else None,
        "months": [len(month_days.get(i, ())) for i in range(1, 13)],
        "longest_streak": longest_streak(days),
        "first_question": _q(first_q, tz),
        "last_question": _q(last_q, tz),
        "chars": total_chars,
        "sources": dict(Counter(c.source for c in convs)),
        "context": dict(Counter(d.kind for d in session.exec(select(ContextDoc)).all())),
        "seed": int(hashlib.sha256(seed_src.encode()).hexdigest()[:8], 16),
    }
    session.exec(delete(Stat))
    for k, v in stats.items():
        session.add(Stat(key=k, value=v))
    session.commit()
    return stats


def read_stats(session: Session) -> dict:
    return {s.key: s.value for s in session.exec(select(Stat)).all()}


def _aware_or_none(ts: datetime | None) -> datetime | None:
    return _aware(ts) if ts else None


def _q(m: Message | None, tz: ZoneInfo) -> dict | None:
    if m is None:
        return None
    return {"text": m.text[:280], "date": _aware(m.timestamp).astimezone(tz).date().isoformat()}
