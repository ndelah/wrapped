"""Import, year window and plain stats. No model calls here."""

from __future__ import annotations

import hashlib
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import IO
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlmodel import Session, delete, select

from app.importers import NormConversation, parse_export
from app.models import Conversation, ImportBatch, Message, Settings, Stat

# --- Import -----------------------------------------------------------------


def import_export(session: Session, fp: IO[bytes] | str, file_name: str) -> ImportBatch:
    source, convs = parse_export(fp)
    batch = ImportBatch(source=source, file_name=file_name, conversations=len(convs))
    session.add(batch)
    session.flush()
    new = 0
    for nc in convs:
        new += _upsert(session, nc, batch.id)
    batch.new_conversations = new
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
            select(Message)
            .where(Message.conversation_id.in_(conv_ids))
            .order_by(Message.timestamp)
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
