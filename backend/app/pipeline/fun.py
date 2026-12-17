"""Fun mode: "Your year in conversations", a topic-first set in the spirit of Spotify Wrapped.

Runs instead of the story stage when the person picks the fun set. It reuses the tags and
storylines (here: topics) from the first two stages, adds plain stats computed in code
(volume, clock, politeness, rephrasing, "it still doesn't work"), asks the model to pick a
few things code cannot (the weirdest question, micro-genres, an archetype), then words each
card with a playful tone and the same privacy check as the goals set.

Privacy: anything quoted or named from raw messages (titles, questions, words) only comes
from conversations whose tags carry no switched-off or crisis category, and topic names
follow the same `allowed` rule as the goals set.
"""

from __future__ import annotations

import asyncio
import calendar
import re
from collections import Counter, defaultdict
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta

from sqlmodel import Session, select

from app import llm
from app.models import Card, Chunk, Conversation, Message, Settings, Tag, Thread, ThreadEvidence
from app.pipeline import art, fun_more, prompts
from app.pipeline.story import (
    Plan,
    _fmt_hour,
    allowed,
    card_label,
    next_version,
    private_topics,
    set_info,
)
from app.services import (
    chronotype,
    conversations_in_window,
    get_settings,
    read_stats,
    tz_of,
    window_for,
)

MODE = "fun"
NOVEL_WORDS = 90_000  # a typical novel
MAX_QUESTIONS_PER_TOPIC = 250
ONE_OFF_CANDIDATES = 60

_STOP = """
    about above after again against also always another anything around because been before
    being below between both cannot could didn does doing done down during each else even
    every from further give going gonna have having here hers herself himself into itself
    just know like make many maybe more most much must myself need never only other ought
    over own please really same should since some something still such than thank thanks
    that their theirs them themselves then there these they thing things think this those
    though through together under until upon very want were what whatever when where which
    while who whom whose why will with within without would your yours yourself yourselves
    able actually already anyway back best better came come could doesn dont every first
    good great help here hello hey inside instead keep kind last lets little look looking
    made mean might mine okay once ones right said says seem seems show sure tell thats
    theres trying used using well work works yeah yes you the and for are but not all any can
    her was one our out get has him his how its may new now old see two way use she too did
    let put say set try why got had per via also into onto over then than them they this
    avec dans pour plus mais tout tous toute toutes elle elles nous vous leur leurs sont
    etre être fait faire comme cette ces quoi quand comment pourquoi alors aussi bien encore
    merci peux peut veux voudrais est une des les que qui pas sur par son ses mes tes
    write explain create generate rewrite translate answer question example following
    version provide below above given based different simple quick short
"""
STOPWORDS = frozenset(_STOP.split())
WORD = re.compile(r"[a-zà-ÿ][a-zà-ÿ'-]{4,}")
CONTENT = re.compile(r"[a-zà-ÿ0-9]{3,}")

PLEASE = re.compile(
    r"\b(please|pls|plz|s'il te pla[iî]t|s'il vous pla[iî]t|stp|svp)\b", re.IGNORECASE
)
THANKS = re.compile(r"\b(thanks|thank you|thx|ty|merci|cheers|much appreciated)\b", re.IGNORECASE)
STILL_BROKEN = re.compile(
    r"\b(still|again|toujours)\b.{0,40}\b(not work\w*|broken|fail\w*|error|same issue|"
    r"marche pas|fonctionne pas)\b"
    r"|\b(doesn'?t|does not|didn'?t|did not|isn'?t|is not|not) work(ing|s)?\b"
    r"|\bsame (error|problem|issue)\b|\b(ne )?(marche|fonctionne) (toujours )?pas\b",
    re.IGNORECASE,
)
STYLES: list[tuple[str, str, re.Pattern]] = [
    (
        "fix",
        "Fix this",
        re.compile(
            r"^(fix|debug|why (doesn'?t|isn'?t|won'?t|am i getting)|error|traceback|"
            r"corrige)|doesn'?t work|not working|\berror\b",
            re.IGNORECASE,
        ),
    ),
    (
        "make",
        "Write me",
        re.compile(
            r"^(can you |could you |please )?(write|create|make|generate|draft|build|design|"
            r"give me|rewrite|translate|summari[sz]e|[ée]cris|fais|cr[ée]e|g[ée]n[èe]re|r[ée]dige)",
            re.IGNORECASE,
        ),
    ),
    (
        "how",
        "How do I",
        re.compile(r"^(how|comment)\b|\bhow (do|can|should|would) i\b", re.IGNORECASE),
    ),
    ("why", "Why does", re.compile(r"^(why|pourquoi)\b", re.IGNORECASE)),
    (
        "what",
        "What is",
        re.compile(
            r"^(what|which|who|when|where|is there|quel|quelle|qu'est|c'est quoi)\b", re.IGNORECASE
        ),
    ),
]
CHRONO_LABEL = {
    "night_owl": "Night owl",
    "early_bird": "Early bird",
    "daytime": "Daytime thinker",
    "evening": "Evening thinker",
}
SOURCE_NAMES = {"claude": "Claude", "chatgpt": "ChatGPT"}


# --- Plain stats ---------------------------------------------------------------------


def _local(ts: datetime, tz) -> datetime:
    return (ts if ts.tzinfo else ts.replace(tzinfo=UTC)).astimezone(tz)


def words(text: str) -> int:
    return len(text.split())


def question_style(texts: list[str]) -> dict[str, int]:
    counts: Counter[str] = Counter()
    for t in texts:
        head = t.strip()[:160]
        for key, _, rx in STYLES:
            if rx.search(head):
                counts[key] += 1
                break
    return dict(counts)


def top_words(
    texts: list[str], n: int = 5, banned: set[str] | None = None
) -> list[tuple[str, int]]:
    counts: Counter[str] = Counter()
    banned = banned or set()
    for t in texts:
        if len(t) > 1500:  # pasted code, logs and documents are not your words
            continue
        for w in WORD.findall(t.lower()):
            w = w.strip("'-")
            if len(w) >= 5 and w not in STOPWORDS and w not in banned:
                counts[w] += 1
    return counts.most_common(n)


def _sig(text: str) -> frozenset[str]:
    return frozenset(w for w in CONTENT.findall(text.lower()) if w not in STOPWORDS)


def most_rephrased(groups: dict[str, list[tuple[int, str]]]) -> dict | None:
    """The question asked the most ways: near-duplicate questions in different conversations.

    groups maps a topic to (conversation id, question) pairs; only questions in the same
    topic are compared, which keeps this fast on a big year.
    """
    best: tuple[int, str, str, list[str]] | None = None
    for topic, qs in groups.items():
        if len(qs) > MAX_QUESTIONS_PER_TOPIC:
            step = len(qs) / MAX_QUESTIONS_PER_TOPIC
            qs = [qs[int(i * step)] for i in range(MAX_QUESTIONS_PER_TOPIC)]
        sigs = [(cid, q, _sig(q)) for cid, q in qs]
        sigs = [s for s in sigs if len(s[2]) >= 3]
        for i, (cid, q, s) in enumerate(sigs):
            convs = {cid}
            variants = [q]
            for j, (cid2, q2, s2) in enumerate(sigs):
                if j == i or cid2 in convs:
                    continue
                if len(s & s2) / len(s | s2) >= 0.5:
                    convs.add(cid2)
                    variants.append(q2)
            if len(convs) >= 3 and (best is None or len(convs) > best[0]):
                best = (len(convs), topic, q, variants)
    if best is None:
        return None
    n, topic, q, variants = best
    distinct = list(dict.fromkeys(v.strip() for v in variants))
    return {"question": q, "times": n, "theme": topic, "variants": distinct[:4]}


@dataclass
class Year:
    """Everything the fun cards are built from."""

    stats: dict
    threads: list[Thread]
    ok: list[Thread]
    safe: set[int]  # conversation ids that are fine to quote or name
    conv_thread: dict[int, Thread]  # a conversation's main (allowed) topic
    thread_convs: dict[int, set[int]]
    convs: dict[int, Conversation]
    user: list[tuple[Message, datetime]]  # user messages in the window, with local time
    assistant_words: int


def load_year(session: Session, settings: Settings) -> Year:
    tz = tz_of(settings)
    w = window_for(settings)
    stats = read_stats(session)
    convs = {c.id: c for c in conversations_in_window(session, w)}
    ids = list(convs)
    msgs = (
        session.exec(
            select(Message)
            .where(Message.conversation_id.in_(ids))
            .where(Message.timestamp >= w.start, Message.timestamp < w.end)
            .order_by(Message.timestamp)
        ).all()
        if ids
        else []
    )
    user = [(m, _local(m.timestamp, tz)) for m in msgs if m.role == "user"]
    assistant_words = sum(words(m.text) for m in msgs if m.role == "assistant")

    threads = list(session.exec(select(Thread).order_by(Thread.active_days.desc())).all())
    ok = [t for t in threads if allowed(t, settings)]
    ok_ids = {t.id: t for t in ok}

    unsafe: set[int] = set()
    read: set[int] = set()
    for cid, sens in session.exec(
        select(Chunk.conversation_id, Tag.sensitivity).join(Tag, Tag.chunk_id == Chunk.id)
    ).all():
        read.add(cid)
        if sens and sens != "none" and (sens == "crisis" or not settings.sensitivity.get(sens)):
            unsafe.add(cid)
    tagged = set(session.exec(select(Chunk.conversation_id)).all()) | read
    safe = {cid for cid in convs if cid in tagged and cid not in unsafe}

    per_conv: dict[int, Counter[int]] = defaultdict(Counter)
    thread_convs: dict[int, set[int]] = defaultdict(set)
    for tid, cid in session.exec(
        select(ThreadEvidence.thread_id, ThreadEvidence.conversation_id)
    ).all():
        if tid in ok_ids and cid in convs:
            per_conv[cid][tid] += 1
            thread_convs[tid].add(cid)
    conv_thread = {cid: ok_ids[c.most_common(1)[0][0]] for cid, c in per_conv.items()}
    return Year(stats, threads, ok, safe, conv_thread, thread_convs, convs, user, assistant_words)


def _topic_of(y: Year, conv_ids: list[int]) -> Thread | None:
    c = Counter(y.conv_thread[cid].id for cid in conv_ids if cid in y.conv_thread)
    if not c:
        return None
    tid = c.most_common(1)[0][0]
    return next(t for t in y.ok if t.id == tid)


def _safe_title(y: Year, cid: int) -> str | None:
    if cid not in y.safe:
        return None
    t = (y.convs[cid].title or "").strip()
    return t[:80] or None


# --- Card plans ------------------------------------------------------------------------


def plan_fun(y: Year) -> tuple[list[Plan], dict]:
    """Pick the facts for each fun card in code. Model-picked cards are filled in later."""
    plans: list[Plan] = []
    s = y.stats
    texts = [m.text for m, _ in y.user]
    n_convs = len(y.convs) or 1
    typed = sum(words(t) for t in texts)

    # 1. The headline numbers
    plans.append(
        Plan(
            "big_numbers",
            {
                "conversations": len(y.convs),
                "messages_sent": len(texts),
                "words_typed": typed,
                "words_read": y.assistant_words,
                "novels_typed": round(typed / NOVEL_WORDS, 1),
                "novels_read": round(y.assistant_words / NOVEL_WORDS, 1),
                "active_days": s.get("active_days"),
            },
            items=[
                {"label": "conversations", "value": len(y.convs)},
                {"label": "messages", "value": len(texts)},
                {"label": "words typed", "value": typed},
                {"label": "novels' worth", "value": round(typed / NOVEL_WORDS, 1)},
            ],
        )
    )

    # 2. Top day
    by_day: dict[date, list[int]] = defaultdict(list)
    for m, local in y.user:
        by_day[local.date()].append(m.conversation_id)
    if by_day:
        day, cids = max(by_day.items(), key=lambda kv: len(kv[1]))
        topic = _topic_of(y, cids)
        plans.append(
            Plan(
                "top_day",
                {
                    "date": day.isoformat(),
                    "weekday": calendar.day_name[day.weekday()],
                    "messages": len(cids),
                    "conversations": len(set(cids)),
                    "topic": topic.name if topic else None,
                },
                [topic.id] if topic else [],
                topic,
            )
        )

    # 3. Longest conversation (by your messages)
    per_conv = Counter(m.conversation_id for m, _ in y.user)
    longest = next(
        ((cid, n) for cid, n in per_conv.most_common() if cid in y.safe),
        None,
    )
    if longest:
        cid, n = longest
        topic = y.conv_thread.get(cid)
        c = y.convs[cid]
        plans.append(
            Plan(
                "longest_chat",
                {
                    "title": _safe_title(y, cid),
                    "your_messages": n,
                    "date": _local(c.started, y_tz(y)).date().isoformat() if c.started else None,
                    "topic": topic.name if topic else None,
                    "assistant": SOURCE_NAMES.get(c.source, c.source),
                },
                [topic.id] if topic else [],
                topic,
            )
        )

    # 4-5. Top topics by share of conversations, and the number one
    ranked = sorted(y.ok, key=lambda t: (len(y.thread_convs.get(t.id, ())), t.active_days))
    ranked.reverse()
    ranked = [t for t in ranked if y.thread_convs.get(t.id)]
    top5 = ranked[:5]
    if top5:
        rows = [
            {
                "name": t.name,
                "conversations": len(y.thread_convs[t.id]),
                "share": round(100 * len(y.thread_convs[t.id]) / n_convs),
                "days": t.active_days,
                "thread": t.id,
                "months": t.data.get("months"),
            }
            for t in top5
        ]
        plans.append(
            Plan(
                "top_topics",
                {"topics": [{"name": r["name"], "share_percent": r["share"]} for r in rows]},
                [t.id for t in top5],
                items=rows,
            )
        )
        one = top5[0]
        months = one.data.get("months") or [0] * 12
        plans.append(
            Plan(
                "number_one",
                {
                    "topic": one.name,
                    "share_percent": rows[0]["share"],
                    "conversations": rows[0]["conversations"],
                    "active_days": one.active_days,
                    "months_present": sum(1 for v in months if v),
                    "peak_month": calendar.month_name[max(range(12), key=lambda i: months[i]) + 1],
                },
                [one.id],
                one,
            )
        )

    # 6. AI clock
    hours = s.get("hours") or [0] * 24
    total_h = sum(hours) or 1
    late = [(local, m) for m, local in y.user if local.hour < 5]
    latest = max(late, key=lambda x: (x[0].hour, x[0].minute), default=None)
    peak = s.get("peak_hour")
    plans.append(
        Plan(
            "clock",
            {
                "label": CHRONO_LABEL.get(
                    chronotype(peak) if peak is not None else "", "Your clock"
                ),
                "peak_hour_label": _fmt_hour(peak),
                "after_midnight_percent": round(100 * sum(hours[0:5]) / total_h),
                "before_9am_percent": round(100 * sum(hours[5:9]) / total_h),
                "latest_night_message": latest[0].strftime("%H:%M") if latest else None,
                "busiest_weekday": calendar.day_name[
                    max(range(7), key=lambda i: (s.get("weekdays") or [0] * 7)[i])
                ],
            },
        )
    )

    # 7. Binge weekend
    weekends: dict[date, list[int]] = defaultdict(list)
    for m, local in y.user:
        d = local.date()
        if d.weekday() >= 5:
            weekends[d - timedelta(days=d.weekday() - 5)].append(m.conversation_id)
    if weekends:
        sat, cids = max(weekends.items(), key=lambda kv: len(kv[1]))
        topic = _topic_of(y, cids)
        if len(cids) >= 10:
            plans.append(
                Plan(
                    "binge_weekend",
                    {
                        "saturday": sat.isoformat(),
                        "messages": len(cids),
                        "conversations": len(set(cids)),
                        "topic": topic.name if topic else None,
                    },
                    [topic.id] if topic else [],
                    topic,
                )
            )

    used = {t.id for t in top5[:1]}
    start = datetime.fromisoformat(s["window"]["start"]).date() if s.get("window") else None

    # 8. New obsession: arrived after the first two months and took over
    if start:
        fresh = [
            t
            for t in ranked
            if t.first_seen
            and t.first_seen.date() >= start + timedelta(days=60)
            and t.active_days >= 3
        ]
        fresh.sort(key=lambda t: t.active_days, reverse=True)
        if fresh:
            t = fresh[0]
            used.add(t.id)
            months = t.data.get("months") or [0] * 12
            plans.append(
                Plan(
                    "new_obsession",
                    {
                        "topic": t.name,
                        "first_seen": t.first_seen.date().isoformat(),
                        "active_days": t.active_days,
                        "conversations": len(y.thread_convs.get(t.id, ())),
                        "peak_month": calendar.month_name[
                            max(range(12), key=lambda i: months[i]) + 1
                        ],
                    },
                    [t.id],
                    t,
                )
            )

    # 9. Comeback: dropped for a month or more, then back
    backs = sorted(
        [t for t in ranked if t.id not in used and (t.data.get("gap") or {}).get("days", 0) >= 30],
        key=lambda t: t.data["gap"]["days"],
        reverse=True,
    )
    if backs:
        t = backs[0]
        used.add(t.id)
        plans.append(
            Plan(
                "comeback",
                {"topic": t.name, "pause_days": t.data["gap"]["days"], **t.data["gap"]},
                [t.id],
                t,
            )
        )

    # 10. Ride or die: present in the most months
    active_months = sum(1 for v in (s.get("months") or []) if v)
    loyal = sorted(
        ranked,
        key=lambda t: (sum(1 for v in (t.data.get("months") or []) if v), t.active_days),
        reverse=True,
    )
    if loyal and active_months:
        t = loyal[0]
        present = sum(1 for v in (t.data.get("months") or []) if v)
        if present >= max(3, active_months // 2):
            plans.append(
                Plan(
                    "ride_or_die",
                    {
                        "topic": t.name,
                        "months_present": present,
                        "months_with_any_conversation": active_months,
                        "every_month": present >= active_months,
                    },
                    [t.id],
                    t,
                )
            )

    # 11. Question style
    styles = question_style(texts)
    total_styled = sum(styles.values())
    if total_styled >= 10:
        rows = [
            {"style": key, "label": label, "share": round(100 * styles.get(key, 0) / total_styled)}
            for key, label, _ in STYLES
        ]
        rows.sort(key=lambda r: r["share"], reverse=True)
        plans.append(
            Plan(
                "question_style",
                {"styles": [{r["label"]: f"{r['share']}%"} for r in rows], "top": rows[0]["label"]},
                items=rows,
            )
        )

    # 12. Politeness
    please = sum(1 for t in texts if PLEASE.search(t))
    thanks = sum(1 for t in texts if THANKS.search(t))
    per100 = round(100 * (please + thanks) / max(1, len(texts)), 1)
    plans.append(
        Plan(
            "politeness",
            {
                "please": please,
                "thanks": thanks,
                "per_100_messages": per100,
                "verdict": "very polite"
                if per100 >= 15
                else ("polite" if per100 >= 5 else "efficient"),
            },
            items=[{"label": "please", "value": please}, {"label": "thanks", "value": thanks}],
        )
    )

    # 13. "It still doesn't work"
    broken = [(m, local) for m, local in y.user if STILL_BROKEN.search(m.text[:2000])]
    if len(broken) >= 3:
        days = Counter(local.date() for _, local in broken)
        worst, worst_n = days.most_common(1)[0]
        topic = _topic_of(y, [m.conversation_id for m, _ in broken])
        plans.append(
            Plan(
                "still_broken",
                {
                    "times": len(broken),
                    "worst_day": worst.isoformat(),
                    "worst_day_times": worst_n,
                    "usual_suspect": topic.name if topic else None,
                },
                [topic.id] if topic else [],
                topic,
            )
        )

    # 14. Superlatives (the model adds the weirdest and one-and-done picks)
    banned = {w.lower() for t in y.threads if not allowed_name(t, y) for w in t.name.split()}
    safe_texts = [m.text for m, _ in y.user if m.conversation_id in y.safe]
    word = top_words(safe_texts, 1, banned)
    groups: dict[str, list[tuple[int, str]]] = defaultdict(list)
    for m, _ in y.user:
        if m.conversation_id in y.safe and "?" in m.text and len(m.text) <= 220:
            t = y.conv_thread.get(m.conversation_id)
            groups[t.name if t else ""].append((m.conversation_id, m.text.strip()))
    rephrased = most_rephrased(groups)
    sup = {
        "most_used_word": {"word": word[0][0], "times": word[0][1]} if word else None,
        "most_rephrased": rephrased,
    }
    plans.append(
        Plan(
            "superlatives",
            sup,
            [t.id for t in y.ok if rephrased and t.name == rephrased["theme"]],
        )
    )

    # 15. Claude vs ChatGPT
    by_source: dict[str, list[int]] = defaultdict(list)
    for cid, c in y.convs.items():
        by_source[c.source].append(cid)
    if len(by_source) >= 2 and min(len(v) for v in by_source.values()) >= 3:
        rows = []
        for src, cids in sorted(by_source.items(), key=lambda kv: -len(kv[1])):
            topic = _topic_of(y, cids)
            rows.append(
                {
                    "source": SOURCE_NAMES.get(src, src),
                    "conversations": len(cids),
                    "share": round(100 * len(cids) / n_convs),
                    "top_topic": topic.name if topic else None,
                    "thread": topic.id if topic else None,
                }
            )
        plans.append(
            Plan(
                "model_split",
                {"assistants": [{k: r[k] for k in ("source", "share", "top_topic")} for r in rows]},
                sorted({r["thread"] for r in rows if r["thread"]}),
                items=rows,
            )
        )

    # 16-19. Micro-genres, archetype, cover, prediction (filled after the model picks)
    plans.append(Plan("micro_genres", {}, [t.id for t in ranked[:8]]))
    plans.append(Plan("archetype", {}, [t.id for t in ranked[:6]]))
    plans.append(
        Plan(
            "cover",
            {"top_topics": [t.name for t in top5], "based_on": "your AI conversations only"},
            [t.id for t in top5],
        )
    )
    plans.append(Plan("prediction", {}, [t.id for t in ranked[:4]]))
    return plans, sup


def allowed_name(t: Thread, y: Year) -> bool:
    return any(o.id == t.id for o in y.ok)


def y_tz(y: Year):
    from zoneinfo import ZoneInfo

    return ZoneInfo(y.stats.get("window", {}).get("timezone") or "UTC")


def one_off_candidates(y: Year) -> list[dict]:
    """First questions of short conversations, spread over the year."""
    first: dict[int, tuple[Message, datetime]] = {}
    count = Counter(m.conversation_id for m, _ in y.user)
    for m, local in y.user:
        if m.conversation_id not in first:
            first[m.conversation_id] = (m, local)
    rows = [
        (local, m.text.strip())
        for cid, (m, local) in first.items()
        if cid in y.safe and count[cid] <= 3 and 8 <= len(m.text.strip()) <= 200
    ]
    rows.sort()
    if len(rows) > ONE_OFF_CANDIDATES:
        step = len(rows) / ONE_OFF_CANDIDATES
        rows = [rows[int(i * step)] for i in range(ONE_OFF_CANDIDATES)]
    return [{"date": local.date().isoformat(), "question": q} for local, q in rows]


def topic_titles(y: Year, n_topics: int = 10, n_titles: int = 6) -> list[dict]:
    out = []
    for t in y.ok[:n_topics]:
        titles = [_safe_title(y, cid) for cid in sorted(y.thread_convs.get(t.id, ()))]
        titles = [x for x in titles if x]
        if len(titles) > n_titles:
            step = len(titles) / n_titles
            titles = [titles[int(i * step)] for i in range(n_titles)]
        out.append({"topic": t.name, "titles": titles})
    return out


# --- Run ---------------------------------------------------------------------------------


async def run(
    session: Session,
    usage: llm.Usage,
    progress: Callable[[int, int], Awaitable[None]],
) -> dict:
    settings = get_settings(session)
    y = load_year(session, settings)
    plans, sup = plan_fun(y)
    plans += fun_more.plan_more(y, settings, {p.subject.id for p in plans if p.subject})
    year = y.stats.get("window", {}).get("label")
    private = private_topics(session, settings)

    total = len(plans) + 4
    done = 0
    await progress(done, total)

    candidates = one_off_candidates(y)
    late = fun_more.late_candidates(y)
    picks = await llm.complete_json(
        settings.model_story,
        "fun_picks",
        prompts.FUN_PICKS,
        {
            "one_offs": [{"index": i, **c} for i, c in enumerate(candidates)],
            "late_night": [{"index": i, **c} for i, c in enumerate(late)],
            "topics": topic_titles(y),
        },
        usage,
        max_tokens=1200,
    )
    done += 1
    await progress(done, total)

    def pick(key: str) -> dict | None:
        p = picks.get(key) if isinstance(picks.get(key), dict) else None
        try:
            i = int(p.get("index", -1)) if p else -1
        except (TypeError, ValueError):
            i = -1
        if 0 <= i < len(candidates):
            return {**candidates[i], "why": str(p.get("why", ""))[:200]}
        return None

    weird, one_and_done = pick("weirdest"), pick("one_and_done")
    if one_and_done and weird and one_and_done["question"] == weird["question"]:
        one_and_done = None
    genres = [
        {"name": str(g.get("name", ""))[:40], "blurb": str(g.get("blurb", ""))[:140]}
        for g in (picks.get("micro_genres") or [])
        if isinstance(g, dict) and g.get("name")
    ][:3]

    by_type = {p.type: p for p in plans}
    clock = by_type["clock"].facts
    styles = by_type.get("question_style")
    arch = await llm.complete_json(
        settings.model_story,
        "fun_archetype",
        prompts.FUN_ARCHETYPE,
        {
            "top_topics": [t.name for t in y.ok[:8]],
            "clock": clock,
            "question_style": styles.facts if styles else None,
            "politeness": by_type["politeness"].facts,
            "still_doesnt_work": (by_type.get("still_broken") or Plan("", {})).facts.get("times"),
        },
        usage,
        max_tokens=200,
    )
    archetype = {
        "archetype": str(arch.get("archetype", "The Curious Generalist"))[:40],
        "reason": str(arch.get("reason", ""))[:200],
    }
    done += 1
    await progress(done, total)

    sup_plan = by_type["superlatives"]
    sup_plan.facts = {**sup, "weirdest_question": weird, "one_and_done": one_and_done}
    sup_plan.items = [
        row
        for row in (
            {
                "label": "Most used word",
                "value": sup["most_used_word"]["word"],
                "note": f"{sup['most_used_word']['times']}×",
            }
            if sup["most_used_word"]
            else None,
            {
                "label": "Asked the most ways",
                "value": sup["most_rephrased"]["question"],
                "note": f"{sup['most_rephrased']['times']} ways",
            }
            if sup["most_rephrased"]
            else None,
            {"label": "Weirdest question", "value": weird["question"], "note": weird["date"]}
            if weird
            else None,
            {
                "label": "One and done",
                "value": one_and_done["question"],
                "note": one_and_done["date"],
            }
            if one_and_done
            else None,
        )
        if row
    ]
    if not sup_plan.items:
        plans.remove(sup_plan)
    if genres:
        by_type["micro_genres"].facts = {"genres": genres}
        by_type["micro_genres"].items = genres
    else:
        plans.remove(by_type["micro_genres"])
    by_type["archetype"].facts = archetype

    def pick_in(key: str, pool: list[dict]) -> dict | None:
        p = picks.get(key) if isinstance(picks.get(key), dict) else None
        try:
            i = int(p.get("index", -1)) if p else -1
        except (TypeError, ValueError):
            i = -1
        return {**pool[i], "why": str(p.get("why", ""))[:200]} if 0 <= i < len(pool) else None

    niche = pick_in("most_niche", candidates)
    if niche:
        plans.append(Plan("most_niche", niche))
    three = pick_in("three_am", late)
    if three:
        plans.append(Plan("three_am", three))
    tiny = fun_more.pick_rows(picks, "tiny_curiosities", candidates, 4, "question")
    if tiny:
        plans.append(
            Plan(
                "tiny_curiosities",
                {"questions": [r["question"] for r in tiny]},
                items=[{"label": r["date"], "value": r["question"]} for r in tiny],
            )
        )
    shower = fun_more.pick_rows(picks, "shower_thoughts", late, 3, "question")
    if shower:
        plans.append(
            Plan(
                "shower_thoughts",
                {"questions": [r["question"] for r in shower]},
                items=[{"label": r["time"], "value": r["question"]} for r in shower],
            )
        )
    summary = {
        "top_topics": [t.name for t in y.ok[:5]],
        "archetype": archetype["archetype"],
        "clock": clock["label"],
        "conversations": len(y.convs),
        "new_obsession": (by_type.get("new_obsession") or Plan("", {})).facts.get("topic"),
    }
    extra = await fun_more.model_more(y, settings, usage, summary)
    done += 2
    await progress(done, total)
    plans += list(extra.values())
    by_type = {p.type: p for p in plans}
    by_type["cover"].facts |= summary
    by_type["prediction"].facts = summary | {
        "still_doesnt_work": (by_type.get("still_broken") or Plan("", {})).facts.get("times"),
        "comeback": (by_type.get("comeback") or Plan("", {})).facts.get("topic"),
    }

    rank = {t: i for i, t in enumerate(fun_more.ORDER)}
    plans.sort(key=lambda p: rank.get(p.type, rank["superlatives"] - 0.5))
    total = done + len(plans)
    sem = asyncio.Semaphore(2 if settings.model_story.startswith("ollama") else 5)
    extra_tone = fun_more.tone_rules(settings)
    tone_block = f"Extra tone toggles chosen by the person:\n{extra_tone}" if extra_tone else ""
    card_prompt = prompts.FUN_CARD.replace("{extra_tone}", tone_block)
    check_prompt = prompts.FUN_CHECK.replace("{private}", ", ".join(private) or "(none)").replace(
        "{extra_tone}", tone_block
    )

    async def write(p: Plan) -> dict:
        nonlocal done
        payload = {"card_type": p.type, "year": year, "facts": p.facts}
        async with sem:
            text = await llm.complete_json(
                settings.model_story, "card", card_prompt, payload, usage, max_tokens=600
            )
            text = {k: str(text.get(k, ""))[:900] for k in ("title", "line", "body")}
            check = await llm.complete_json(
                settings.model_tag,
                "check",
                check_prompt,
                {"card": text, "card_type": p.type},
                usage,
                max_tokens=600,
            )
        if check.get("ok") is False and check.get("body"):
            text = {k: str(check.get(k) or text[k])[:900] for k in ("title", "line", "body")}
            text["checked"] = check.get("problems", [])
        done += 1
        await progress(done, total)
        return text

    texts = await asyncio.gather(*(write(p) for p in plans))

    numbered = [p for p in plans if p.type != "cover"]
    count = len(numbered)
    version = next_version(session, year, MODE)
    info = set_info(MODE, version, settings.model_story)
    palette = art.choose_palette(
        y.threads, y.stats.get("seed", 0) + version
    )  # each version recolours
    n = 0
    for position, (p, text) in enumerate(zip(plans, texts, strict=True)):
        number = 0 if p.type == "cover" else (n := n + 1)
        back = {
            **text,
            "facts": p.facts,
            "items": p.items,
            "label": card_label(number, count, year, MODE, version),
            "set": info,
        }
        session.add(
            Card(
                year=year,
                mode=MODE,
                version=version,
                number=number,
                position=position,
                type=p.type,
                art=card_art(p, y, palette, number, settings),
                back=back,
                original=back,
                sources=p.sources,
            )
        )
    session.commit()
    return {"cards": len(plans), "year": year, "mode": MODE, "version": version}


def card_art(p: Plan, y: Year, palette: dict, number: int, settings: Settings) -> dict:
    a = art.card_art(p, y.threads, y.stats, palette, number, settings)
    if p.type in fun_more.ROWS:
        a["layout"] = "rows"
    if p.type == "topic_river":
        a["layout"] = "river"
        a["streams"] = [
            {"name": it["name"], "months": it["months"]} for it in p.items if it.get("months")
        ]
    return a
