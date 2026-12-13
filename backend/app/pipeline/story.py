"""Stage 4: pick the facts for each card in code, then have a strong model write the text.

Card facts are selected deterministically from the year model, so every claim is traceable
to threads (and through them to conversations). The model only words them. A cheap check
pass re-reads each card against the tone rules and the sensitivity toggles.
"""

from __future__ import annotations

import asyncio
import calendar
from collections import Counter
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime

from sqlmodel import Session, func, select

from app import llm
from app.models import Card, Chunk, Message, Settings, Tag, Thread, ThreadEvidence
from app.pipeline import art, prompts
from app.services import get_settings, read_stats, tz_of

STATUS_WORDS = {
    "done": "done",
    "in_motion": "in motion",
    "on_the_table": "still on the table",
    "evolved": "evolved",
}
HARD_CATEGORIES = {"mental_health", "physical_health", "grief_and_loss", "family_conflict"}


@dataclass
class Plan:
    type: str
    facts: dict
    sources: list[int] = field(default_factory=list)
    subject: Thread | None = None
    items: list[dict] = field(default_factory=list)  # list rows for collection cards


def allowed(thread: Thread, settings: Settings) -> bool:
    s = thread.sensitivity or "none"
    if s == "crisis":
        return False
    return s == "none" or bool(settings.sensitivity.get(s))


def hedge(confidence: float | None) -> str:
    c = confidence or 0
    return "very likely" if c >= 0.8 else ("looks like" if c >= 0.55 else "maybe")


def _quotes(session: Session, thread: Thread, n: int = 3) -> list[str]:
    rows = session.exec(
        select(Tag.quote)
        .join(ThreadEvidence, ThreadEvidence.tag_id == Tag.id)
        .where(ThreadEvidence.thread_id == thread.id, Tag.quote.is_not(None))
    ).all()
    uniq = list(dict.fromkeys(q for q in rows if q))
    if len(uniq) <= n:
        return uniq
    return [uniq[0], uniq[len(uniq) // 2], uniq[-1]][:n]


def _skill_dates(session: Session, thread: Thread, tz) -> tuple[str | None, str | None]:
    rows = session.exec(
        select(Tag.confidence, Chunk.conversation_id)
        .join(ThreadEvidence, ThreadEvidence.tag_id == Tag.id)
        .join(Chunk, Chunk.id == Tag.chunk_id)
        .where(ThreadEvidence.thread_id == thread.id, Tag.kind == "skill")
    ).all()
    if not rows:
        return None, None
    from app.models import Conversation

    dated = []
    for conf, cid in rows:
        c = session.get(Conversation, cid)
        if c and c.started:
            dated.append((c.started.replace(tzinfo=UTC).astimezone(tz).date(), conf or 0))
    dated.sort()
    first = dated[0][0].isoformat() if dated else None
    confident = next((d for d, conf in dated if conf >= 0.75), None)
    return first, confident.isoformat() if confident else None


def _questions(session: Session, thread: Thread) -> list[str]:
    conv_ids = set(
        session.exec(
            select(ThreadEvidence.conversation_id).where(ThreadEvidence.thread_id == thread.id)
        ).all()
    )
    if not conv_ids:
        return []
    msgs = session.exec(
        select(Message.text).where(Message.conversation_id.in_(conv_ids), Message.role == "user")
    ).all()
    return [m.strip()[:200] for m in msgs if "?" in m]


def _fmt_hour(h: int | None) -> str:
    if h is None:
        return ""
    return f"{(h % 12) or 12} {'am' if h < 12 else 'pm'}"


def plan_cards(session: Session, settings: Settings) -> tuple[list[Plan], dict]:
    stats = read_stats(session)
    tz = tz_of(settings)
    threads = list(session.exec(select(Thread).order_by(Thread.active_days.desc())).all())
    ok = [t for t in threads if allowed(t, settings)]
    used: set[int] = set()

    def pick(cands: list[Thread]) -> Thread | None:
        for t in cands:
            if t.id not in used:
                used.add(t.id)
                return t
        return cands[0] if cands else None

    def thread_facts(t: Thread) -> dict:
        return {
            "theme": t.name,
            "status": STATUS_WORDS.get(t.status_guess or "", t.status_guess),
            "confidence_word": hedge(t.confidence),
            "active_days": t.active_days,
            "before": t.before,
            "after": t.after,
            "quotes": _quotes(session, t),
        }

    plans: list[Plan] = []

    # 1. Top theme
    top = pick(ok)
    if top:
        plans.append(Plan("top_theme", thread_facts(top), [top.id], top))

    # 2. Obsession month: theme share in a month vs. its yearly average
    best = None
    for t in ok:
        months = t.data.get("months") or [0] * 12
        total = sum(months)
        if total < 4:
            continue
        m = max(range(12), key=lambda i: months[i])
        score = months[m] / (total / 12) * min(months[m], 10)
        if best is None or score > best[0]:
            best = (score, t, m)
    if best:
        _, t, m = best
        f = thread_facts(t) | {
            "month": calendar.month_name[m + 1],
            "days_that_month": t.data["months"][m],
        }
        plans.append(Plan("obsession_month", f, [t.id], t))

    # 3. Breakthrough: a skill thread with the widest span from first to last seen
    skills = sorted(
        [t for t in ok if (t.data.get("kinds") or {}).get("skill")],
        key=lambda t: ((t.last_seen - t.first_seen).days, t.active_days),
        reverse=True,
    )
    bt = pick(skills)
    if bt:
        qs = _questions(session, bt)
        f = thread_facts(bt) | {
            "early_question": qs[0] if qs else None,
            "late_question": qs[-1] if qs else None,
        }
        plans.append(Plan("breakthrough", f, [bt.id], bt))

    # 4. Skill unlocked: first confident use of a skill
    su = None
    for t in [s for s in skills if s.id not in used] + skills:
        first, confident = _skill_dates(session, t, tz)
        if confident:
            su = (t, first, confident)
            break
    if su:
        t, first, confident = su
        used.add(t.id)
        plans.append(
            Plan(
                "skill_unlocked",
                thread_facts(t) | {"first_seen": first, "date": confident},
                [t.id],
                t,
            )
        )

    # 5. Comeback: a goal paused for 30+ days, then picked back up
    comebacks = sorted(
        [t for t in ok if (t.data.get("gap") or {}).get("days", 0) >= 30],
        key=lambda t: (t.kind == "goal", t.data["gap"]["days"]),
        reverse=True,
    )
    cb = pick(comebacks)
    if cb:
        plans.append(Plan("comeback", thread_facts(cb) | {"pause": cb.data["gap"]}, [cb.id], cb))
    else:
        fq = stats.get("first_question")
        if fq:
            plans.append(Plan("first_question", {"question": fq["text"], "date": fq["date"]}))

    # 6. Rhythm (no model needed for the facts)
    chrono = stats.get("chronotype")
    label = {
        "night_owl": "Night owl",
        "early_bird": "Early bird",
        "daytime": "Daytime thinker",
        "evening": "Evening thinker",
    }.get(chrono, "Rhythm")
    plans.append(
        Plan(
            "rhythm",
            {
                "label": label,
                "peak_hour": stats.get("peak_hour"),
                "peak_hour_label": _fmt_hour(stats.get("peak_hour")),
                "busiest_weekday": calendar.day_name[
                    max(range(7), key=lambda i: (stats.get("weekdays") or [0] * 7)[i])
                ],
            },
        )
    )

    # 7. Longest streak on one thing
    streaky = sorted(ok, key=lambda t: (t.data.get("streak") or {}).get("days", 0), reverse=True)
    ls = pick(streaky)
    if ls and (ls.data.get("streak") or {}).get("days", 0) >= 2:
        plans.append(Plan("longest_streak", thread_facts(ls) | ls.data["streak"], [ls.id], ls))

    # 8. Most-asked question
    asked = sorted(ok, key=lambda t: len(_questions(session, t)), reverse=True)
    ma = pick(asked)
    if ma:
        qs = _questions(session, ma)
        common = Counter(qs).most_common(1)
        f = thread_facts(ma) | {
            "question": common[0][0] if common else None,
            "times_asked_about_it": len(qs),
        }
        plans.append(Plan("most_asked", f, [ma.id], ma))

    # 9. Still on the table
    table = sorted(
        [t for t in ok if t.status_guess == "on_the_table"],
        key=lambda t: (t.kind == "goal", t.active_days),
        reverse=True,
    )
    st = pick(table) or pick([t for t in ok if t.status_guess == "in_motion"])
    if st:
        plans.append(Plan("still_on_table", thread_facts(st), [st.id], st))

    # Optional: the hard stretch, only when a matching category is switched on
    hard = [t for t in threads if (t.sensitivity in HARD_CATEGORIES) and allowed(t, settings)]
    if hard:
        h = hard[0]
        plans.append(Plan("hard_stretch", thread_facts(h), [h.id], h))

    # 10-12. Collections
    top5 = ok[:5]
    plans.append(
        Plan(
            "top5",
            {"themes": [t.name for t in top5]},
            [t.id for t in top5],
            items=[
                {
                    "name": t.name,
                    "days": t.active_days,
                    "thread": t.id,
                    "months": t.data.get("months"),
                }
                for t in top5
            ],
        )
    )
    goals = [t for t in ok if t.kind == "goal"] or ok[:8]
    goals = goals[:9]
    plans.append(
        Plan(
            "goals_board",
            {
                "goals": [
                    {
                        "name": t.name,
                        "status": STATUS_WORDS.get(t.status_guess or ""),
                        "confidence_word": hedge(t.confidence),
                    }
                    for t in goals
                ]
            },
            [t.id for t in goals],
            items=[
                {
                    "name": t.name,
                    "status": t.status_guess,
                    "confidence": t.confidence,
                    "thread": t.id,
                }
                for t in goals
            ],
        )
    )
    month_rows = []
    for m in range(12):
        lead = max(ok, key=lambda t: (t.data.get("months") or [0] * 12)[m], default=None)
        if lead and (lead.data.get("months") or [0] * 12)[m] > 0:
            month_rows.append(
                {"month": calendar.month_abbr[m + 1], "name": lead.name, "thread": lead.id}
            )
        else:
            month_rows.append({"month": calendar.month_abbr[m + 1], "name": None, "thread": None})
    plans.append(
        Plan(
            "year_in_12",
            {"months": [r["name"] for r in month_rows]},
            sorted({r["thread"] for r in month_rows if r["thread"]}),
            items=month_rows,
        )
    )

    # 13. Archetype (facts filled after a model call)
    plans.append(Plan("archetype", {}, [t.id for t in ok[:6]]))
    # Cover and letter
    plans.append(
        Plan(
            "cover",
            {
                "theme": top.name if top else None,
                "themes": [t.name for t in ok[:5]],
                "based_on": "your AI conversations only",
            },
            [t.id for t in ok[:5]],
        )
    )
    carried = [t for t in ok if t.status_guess in ("on_the_table", "in_motion")][:4]
    plans.append(
        Plan(
            "letter",
            {
                "carried": [t.name for t in carried],
                "done": [t.name for t in ok if t.status_guess == "done"][:4],
            },
            [t.id for t in carried],
            items=[{"name": t.name, "status": t.status_guess, "thread": t.id} for t in carried],
        )
    )
    return plans, stats


def next_version(session: Session, year: int, mode: str) -> int:
    """Every run keeps the earlier sets: the new one gets the next version number."""
    top = session.exec(
        select(func.max(Card.version)).where(Card.year == year, Card.mode == mode)
    ).one()
    return (top or 0) + 1


def set_info(mode: str, version: int, model: str) -> dict:
    return {"mode": mode, "version": version, "model": model, "made": datetime.now(UTC).isoformat()}


def card_label(number: int, count: int, year: int, mode: str, version: int) -> str:
    parts = [f"{number:02d}/{count:02d}"] if number else []
    parts.append(str(year))
    if mode != "goals":
        parts.append(mode.upper())
    parts.append(f"V{version}")
    return " · ".join(parts)


def private_topics(session: Session, settings: Settings) -> list[str]:
    off = [k for k, v in settings.sensitivity.items() if not v]
    names = [t.name for t in session.exec(select(Thread)).all() if not allowed(t, settings)]
    return [c.replace("_", " ") for c in off] + names


async def run(
    session: Session,
    usage: llm.Usage,
    progress: Callable[[int, int], Awaitable[None]],
) -> dict:
    settings = get_settings(session)
    plans, stats = plan_cards(session, settings)
    year = stats.get("window", {}).get("label")
    threads = list(session.exec(select(Thread).order_by(Thread.active_days.desc())).all())
    ok = [t for t in threads if allowed(t, settings)]
    private = private_topics(session, settings)

    total = len(plans) + 1
    done = 0
    await progress(done, total)

    arch = await llm.complete_json(
        settings.model_story,
        "archetype",
        prompts.ARCHETYPE,
        {
            "threads": [
                {
                    "name": t.name,
                    "kind": t.kind,
                    "status": t.status_guess,
                    "active_days": t.active_days,
                }
                for t in ok[:12]
            ]
        },
        usage,
        max_tokens=200,
    )
    for p in plans:
        if p.type == "archetype":
            p.facts = {
                "archetype": str(arch.get("archetype", "The Explorer"))[:40],
                "reason": str(arch.get("reason", ""))[:200],
            }
    done += 1
    await progress(done, total)

    sem = asyncio.Semaphore(2 if settings.model_story.startswith("ollama") else 5)

    async def write(p: Plan) -> dict:
        nonlocal done
        payload = {"card_type": p.type, "year": year, "facts": p.facts}
        async with sem:
            text = await llm.complete_json(
                settings.model_story, "card", prompts.CARD, payload, usage, max_tokens=700
            )
            text = {k: str(text.get(k, ""))[:900] for k in ("title", "line", "body")}
            check = await llm.complete_json(
                settings.model_tag,
                "check",
                prompts.CHECK.replace("{private}", ", ".join(private) or "(none)"),
                {"card": text, "card_type": p.type},
                usage,
                max_tokens=700,
            )
        if check.get("ok") is False and check.get("body"):
            text = {k: str(check.get(k) or text[k])[:900] for k in ("title", "line", "body")}
            text["checked"] = check.get("problems", [])
        done += 1
        await progress(done, total)
        return text

    texts = await asyncio.gather(*(write(p) for p in plans))

    # Number the set in viewing order; the cover is unnumbered.
    numbered = [p for p in plans if p.type != "cover"]
    count = len(numbered)
    version = next_version(session, year, "goals")
    info = set_info("goals", version, settings.model_story)
    palette = art.choose_palette(
        threads, stats.get("seed", 0) + version - 1
    )  # each version recolours
    n = 0
    for position, (p, text) in enumerate(zip(plans, texts, strict=True)):
        number = 0 if p.type == "cover" else (n := n + 1)
        back = {
            **text,
            "facts": p.facts,
            "items": p.items,
            "label": card_label(number, count, year, "goals", version),
            "set": info,
        }
        card = Card(
            year=year,
            mode="goals",
            version=version,
            number=number,
            position=position,
            type=p.type,
            art=art.card_art(p, threads, stats, palette, number, settings),
            back=back,
            original=back,
            sources=p.sources,
        )
        session.add(card)
    session.commit()
    return {"cards": len(plans), "year": year, "version": version}
