"""The rest of the fun set: topic life cycles, curiosities, deep dives, language quirks, your
relationship with the AI, life through your questions, time, silly stats and the finale.

`plan_more` picks every fact that code can find. `model_more` asks the model for the ones it
cannot (strange questions, places and things you mentioned, the year as a book), always from
conversations that are safe to quote.
"""

from __future__ import annotations

import calendar
import re
from collections import Counter, defaultdict
from datetime import date, datetime

from app import llm
from app.models import Settings, Thread
from app.pipeline import fun_stats as fs
from app.pipeline import prompts
from app.pipeline.story import Plan

# Viewing order of the whole fun set; types not listed go just before the finale.
ORDER = [
    # Opening
    "big_numbers",
    "top_day",
    "longest_chat",
    # Topics and their life cycles
    "top_topics",
    "number_one",
    "topic_river",
    "seasonal_you",
    "new_obsession",
    "slow_burn",
    "flash_in_pan",
    "one_that_got_away",
    "comeback",
    "ride_or_die",
    "topic_handoffs",
    "rabbit_hole",
    # Curiosity
    "out_of_left_field",
    "tiny_curiosities",
    "shower_thoughts",
    "three_am",
    "most_niche",
    "encyclopedia",
    # Deep dives
    "phd_in",
    "learning_curve",
    "projects_shipped",
    "unfinished_business",
    # Style
    "question_style",
    "your_verbs",
    "signature_phrase",
    "languages",
    "franglais",
    "typo_of_the_year",
    "emoji",
    "shortest_messages",
    "longest_prompt",
    "caps_lock",
    "swearing",
    "politeness",
    "tone_shift",
    # You and the AI
    "still_broken",
    "thats_wrong",
    "perfect",
    "patience",
    "asked_twice",
    "delegation",
    "model_split",
    # Life through your questions
    "places",
    "food",
    "nearly_bought",
    "media",
    "health",
    "people",
    # Time and rhythm
    "clock",
    "binge_weekend",
    "busiest_quietest",
    "longest_streak",
    "weekend_self",
    # Silly
    "hours_saved",
    "year_as_book",
    "horoscope",
    "playlist",
    "movie_poster",
    # Finale
    "superlatives",
    "micro_genres",
    "archetype",
    "question_for_next_year",
    "cover",
    "prediction",
]
ROWS = {
    "tiny_curiosities",
    "shower_thoughts",
    "projects_shipped",
    "unfinished_business",
    "your_verbs",
    "languages",
    "shortest_messages",
    "places",
    "nearly_bought",
    "media",
    "people",
    "playlist",
    "seasonal_you",
    "topic_handoffs",
    "year_as_book",
    "busiest_quietest",
    "weekend_self",
    "superlatives",
    "encyclopedia",
    "asked_twice",
    "learning_curve",
    "emoji",
}

ENCYCLOPEDIA = [
    "software",
    "web development",
    "data and AI",
    "hardware and electronics",
    "networking",
    "maths",
    "physics",
    "chemistry",
    "biology",
    "medicine",
    "psychology",
    "philosophy",
    "history",
    "geography and travel",
    "languages",
    "literature",
    "writing",
    "music",
    "film and TV",
    "visual arts and design",
    "photography",
    "games",
    "sports and fitness",
    "cooking and food",
    "home and DIY",
    "gardening",
    "cars and transport",
    "money and finance",
    "law",
    "business",
    "marketing",
    "careers",
    "education",
    "parenting and family",
    "fashion",
    "pets and animals",
    "nature and environment",
    "space",
    "politics and society",
    "religion and spirituality",
]


def _month(i: int) -> str:
    return calendar.month_name[i + 1]


def _months(t: Thread) -> list[int]:
    return list(t.data.get("months") or [0] * 12)


def plan_more(y, settings: Settings, taken: set[int] | None = None) -> list[Plan]:
    plans: list[Plan] = []
    s = y.stats
    safe_user = [(m, local) for m, local in y.user if m.conversation_id in y.safe]
    safe_texts = [m.text for m, _ in safe_user]
    texts = [m.text for m, _ in y.user]
    ranked = sorted(y.ok, key=lambda t: len(y.thread_convs.get(t.id, ())), reverse=True)
    ranked = [t for t in ranked if y.thread_convs.get(t.id)]
    used: set[int] = ({ranked[0].id} if ranked else set()) | (taken or set())

    def add(type_: str, facts: dict, t: Thread | list[Thread] | None = None, items=None) -> None:
        ts = t if isinstance(t, list) else ([t] if t else [])
        plans.append(Plan(type_, facts, [x.id for x in ts], ts[0] if ts else None, items or []))

    # --- Topic life cycles -------------------------------------------------------------
    top8 = ranked[:8]
    if len(top8) >= 3:
        add(
            "topic_river",
            {
                "topics": [
                    {"name": t.name, "peak_month": _month(_months(t).index(max(_months(t))))}
                    for t in top8
                ]
            },
            top8,
            [{"name": t.name, "months": _months(t), "thread": t.id} for t in top8],
        )

    seasons = []
    for season, idx in fs.SEASONS.items():
        best = None
        for t in ranked:
            m = _months(t)
            total = sum(m) or 1
            here = sum(m[i] for i in idx)
            score = here * here / total
            if here >= 2 and (best is None or score > best[0]):
                best = (score, t, here)
        if best:
            seasons.append(
                {
                    "label": season,
                    "value": best[1].name,
                    "note": f"{best[2]} days",
                    "thread": best[1].id,
                }
            )
    if len(seasons) >= 2:
        add(
            "seasonal_you",
            {"seasons": [{r["label"]: r["value"]} for r in seasons]},
            [t for t in ranked if any(r["thread"] == t.id for r in seasons)],
            seasons,
        )

    burners = []
    for t in ranked:
        m = _months(t)
        if sum(1 for v in m if v) >= 4 and t.id not in used:
            slope = fs.month_trend(m)
            if slope > 0:
                burners.append((slope * sum(m), t))
    if burners:
        _, t = max(burners, key=lambda b: b[0])
        used.add(t.id)
        m = _months(t)
        first = next(i for i, v in enumerate(m) if v)
        add(
            "slow_burn",
            {
                "topic": t.name,
                "first_month": _month(first),
                "days_in_first_month": m[first],
                "peak_month": _month(m.index(max(m))),
                "days_in_peak_month": max(m),
            },
            t,
        )

    flashes = [
        t
        for t in ranked
        if t.first_seen
        and t.last_seen
        and (t.last_seen - t.first_seen).days <= 10
        and len(y.thread_convs.get(t.id, ())) >= 3
        and t.id not in used
    ]
    if flashes:
        t = max(flashes, key=lambda t: len(y.thread_convs[t.id]))
        used.add(t.id)
        add(
            "flash_in_pan",
            {
                "topic": t.name,
                "from": t.first_seen.date().isoformat(),
                "to": t.last_seen.date().isoformat(),
                "conversations": len(y.thread_convs[t.id]),
                "days_span": (t.last_seen - t.first_seen).days + 1,
            },
            t,
        )

    end = s.get("window", {}).get("end")
    if end:
        tz_end = min(datetime.fromisoformat(end).date(), date.today())
        gone = [
            t
            for t in ranked[:12]
            if t.last_seen
            and t.id not in used
            and (tz_end - t.last_seen.date()).days >= 90
            and t.active_days >= 4
        ]
        if gone:
            t = max(gone, key=lambda t: t.active_days)
            used.add(t.id)
            add(
                "one_that_got_away",
                {
                    "topic": t.name,
                    "active_days": t.active_days,
                    "last_seen": t.last_seen.date().isoformat(),
                    "days_since": (tz_end - t.last_seen.date()).days,
                    "status": "still on the table",
                },
                t,
            )

    # Rabbit hole: the sitting that wandered across the most topics
    stamps = [(local, m.conversation_id) for m, local in y.user]
    best_s = None
    for sess in fs.sessions(stamps):
        chain: list[str] = []
        for _, cid in sess:
            t = y.conv_thread.get(cid)
            if t and (not chain or chain[-1] != t.name) and t.name not in chain:
                chain.append(t.name)
        convs = list(dict.fromkeys(cid for _, cid in sess))
        key = (len(chain), len(convs), len(sess))
        if len(chain) >= 2 and (best_s is None or key > best_s[0]):
            best_s = (key, sess, chain, convs)
    if best_s:
        _, sess, chain, convs = best_s
        spark = y.convs[convs[0]].title if convs[0] in y.safe else None
        add(
            "rabbit_hole",
            {
                "date": sess[0][0].date().isoformat(),
                "started_at": sess[0][0].strftime("%H:%M"),
                "minutes": int((sess[-1][0] - sess[0][0]).total_seconds() // 60),
                "conversations": len(convs),
                "messages": len(sess),
                "topic_chain": chain[:6],
                "spark": spark,
            },
            [t for t in y.ok if t.name in chain[:6]],
        )

    # --- Deep dives ----------------------------------------------------------------------
    skilled = sorted(
        [t for t in y.ok if (t.data.get("kinds") or {}).get("skill") and t.first_seen],
        key=lambda t: ((t.data.get("kinds") or {}).get("skill", 0), t.active_days),
        reverse=True,
    )
    phd = next((t for t in skilled if t.id not in used), skilled[0] if skilled else None)
    if phd:
        used.add(phd.id)
        add(
            "phd_in",
            {
                "topic": phd.name,
                "before": phd.before,
                "after": phd.after,
                "active_days": phd.active_days,
                "from": phd.first_seen.date().isoformat(),
                "to": phd.last_seen.date().isoformat() if phd.last_seen else None,
            },
            phd,
        )

    questions_by_thread: dict[int, list[tuple]] = defaultdict(list)
    for m, local in safe_user:
        t = y.conv_thread.get(m.conversation_id)
        if t and "?" in m.text and 12 <= len(m.text) <= 220:
            questions_by_thread[t.id].append((local, m.text.strip()))
    lc = next(
        (
            t
            for t in skilled + ranked
            if t.id != getattr(phd, "id", None) and len(questions_by_thread.get(t.id, ())) >= 4
        ),
        None,
    )
    if lc:
        qs = sorted(questions_by_thread[lc.id])
        add(
            "learning_curve",
            {
                "topic": lc.name,
                "first_question": qs[0][1],
                "first_date": qs[0][0].date().isoformat(),
                "last_question": qs[-1][1],
                "last_date": qs[-1][0].date().isoformat(),
            },
            lc,
            [
                {"label": f"First · {qs[0][0]:%b %d}", "value": qs[0][1]},
                {"label": f"Last · {qs[-1][0]:%b %d}", "value": qs[-1][1]},
            ],
        )

    shipped = [t for t in y.ok if t.status_guess == "done"][:6]
    if shipped:
        add(
            "projects_shipped",
            {"shipped": [t.name for t in shipped]},
            shipped,
            [
                {
                    "label": "Shipped",
                    "value": t.name,
                    "note": t.last_seen.strftime("%b") if t.last_seen else "",
                }
                for t in shipped
            ],
        )
    table = [t for t in y.ok if t.status_guess == "on_the_table"][:6]
    if table:
        add(
            "unfinished_business",
            {"still_on_the_table": [t.name for t in table]},
            table,
            [
                {
                    "label": "On the table",
                    "value": t.name,
                    "note": f"last {t.last_seen:%b}" if t.last_seen else "",
                }
                for t in table
            ],
        )

    # --- Style -----------------------------------------------------------------------------
    verbs = fs.leading_verbs(texts)
    if verbs:
        add(
            "your_verbs",
            {"verbs": verbs},
            items=[{"label": f"{v['times']}×", "value": v["verb"].capitalize()} for v in verbs],
        )
    sig = fs.signature_phrase(safe_texts)
    if sig:
        add("signature_phrase", sig)
    langs = Counter(fs.language_of(t) for t in texts)
    langs.pop(None, None)
    if langs:
        total = sum(langs.values())
        rows = [
            {"label": lang, "value": f"{round(100 * n / total)}%", "note": f"{n} messages"}
            for lang, n in langs.most_common(4)
        ]
        add(
            "languages",
            {"languages": [{r["label"]: r["value"]} for r in rows], "count": len(langs)},
            items=rows,
        )
    mixed = [t for t in safe_texts if fs.is_mixed(t)]
    if mixed:
        add("franglais", {"mixed_messages": len(mixed), "example": min(mixed, key=len)[:140]})
    ty = fs.typos(safe_texts)
    if ty["typo_of_the_year"]:
        add("typo_of_the_year", ty)
    em = fs.emoji_stats(texts)
    add(
        "emoji",
        em,
        items=[{"label": e["emoji"], "value": f"{e['times']}×"} for e in em["top"]]
        or [{"label": "Emoji used", "value": "zero. Not one."}],
    )
    short = fs.shortest_messages(safe_texts)
    if short:
        add(
            "shortest_messages",
            {"shortest": short},
            items=[{"label": f"{r['times']}×", "value": f"“{r['message']}”"} for r in short],
        )
    own = [(m, local) for m, local in safe_user if fs.own_words(m.text) or len(m.text) > 1500]
    if own:
        lm, ll = max(own, key=lambda x: len(x[0].text.split()))
        t = y.conv_thread.get(lm.conversation_id)
        add(
            "longest_prompt",
            {
                "words": len(lm.text.split()),
                "date": ll.date().isoformat(),
                "topic": t.name if t else None,
                "conversation_title": y.convs[lm.conversation_id].title,
            },
            t,
        )
    caps = fs.caps_and_bangs(safe_texts)
    if caps["caps_lock_messages"] or caps["exclamation_marks"]:
        add("caps_lock", caps)
    tone = settings.fun_tone or {}
    if tone.get("swearing"):
        sw = fs.swearing(safe_texts)
        add("swearing", sw)

    # Tone shift: first vs last month with enough messages
    by_month: dict[int, list[str]] = defaultdict(list)
    for m, local in y.user:
        by_month[local.month].append(m.text)
    busy = [mo for mo in sorted(by_month) if len(by_month[mo]) >= 15]
    if len(busy) >= 2:

        def profile(ts: list[str]) -> dict:
            n = len(ts)
            return {
                "avg_words": round(sum(len(t.split()) for t in ts) / n, 1),
                "questions_percent": round(100 * sum("?" in t for t in ts) / n),
                "polite_percent": round(
                    100
                    * sum(
                        bool(
                            re.search(
                                r"\b(please|thanks|thank you|merci|stp|svp)\b", t, re.IGNORECASE
                            )
                        )
                        for t in ts
                    )
                    / n
                ),
                "exclamations_per_100": round(100 * sum(t.count("!") for t in ts) / n),
            }

        a, b = busy[0], busy[-1]
        add(
            "tone_shift",
            {
                "from_month": calendar.month_name[a],
                "to_month": calendar.month_name[b],
                "then": profile(by_month[a]),
                "now": profile(by_month[b]),
            },
        )

    # --- You and the AI -----------------------------------------------------------------------
    wrong = sum(1 for t in texts if fs.THATS_WRONG.search(t[:600]))
    if wrong:
        add("thats_wrong", {"times": wrong})
    perfect = sum(1 for t in texts if fs.PERFECT.search(t[:600]))
    if perfect:
        add("perfect", {"times": perfect})
    retries: Counter[int] = Counter(
        m.conversation_id for m, _ in y.user if fs.RETRY.search(m.text[:600])
    )
    if retries:
        cid, most = retries.most_common(1)[0]
        t = y.conv_thread.get(cid)
        add(
            "patience",
            {
                "most_retries_in_one_chat": most,
                "average_retries": round(sum(retries.values()) / len(retries), 1),
                "chats_with_retries": len(retries),
                "topic": t.name if t else None,
            },
            t,
        )
    twice = asked_twice(y, safe_user)
    if twice:
        add(
            "asked_twice",
            twice,
            items=[
                {"label": twice["first_date"], "value": twice["first"]},
                {"label": twice["second_date"], "value": twice["second"]},
            ],
        )
    add("delegation", fs.delegation(texts))

    # --- Time and rhythm ------------------------------------------------------------------
    msgs_month = Counter(local.month - 1 for _, local in y.user)
    if msgs_month:
        hi = max(range(12), key=lambda i: msgs_month.get(i, 0))
        active = [i for i in range(12) if msgs_month.get(i)]
        lo = min(active, key=lambda i: msgs_month[i])

        def lead(i: int) -> Thread | None:
            return max(y.ok, key=lambda t: _months(t)[i], default=None)

        rows = []
        for label, i in (("Busiest", hi), ("Quietest", lo)):
            t = lead(i)
            rows.append(
                {
                    "label": f"{label} · {_month(i)}",
                    "value": f"{msgs_month[i]} messages",
                    "note": t.name if t and _months(t)[i] else "",
                }
            )
        add(
            "busiest_quietest",
            {
                "busiest": {"month": _month(hi), "messages": msgs_month[hi]},
                "quietest": {"month": _month(lo), "messages": msgs_month[lo]},
                "busiest_topic": rows[0]["note"],
                "quietest_topic": rows[1]["note"],
            },
            items=rows,
        )
    streak = s.get("longest_streak")
    if streak and streak.get("days", 0) >= 2:
        lo, hi = date.fromisoformat(streak["start"]), date.fromisoformat(streak["end"])
        during = Counter(
            y.conv_thread[m.conversation_id].name
            for m, local in y.user
            if lo <= local.date() <= hi and m.conversation_id in y.conv_thread
        )
        add(
            "longest_streak",
            streak | {"mostly_about": during.most_common(1)[0][0] if during else None},
        )
    wk: dict[int, Counter[str]] = {0: Counter(), 1: Counter()}
    for cid, c in y.convs.items():
        t = y.conv_thread.get(cid)
        if t and c.started:
            wk[int(c.started.weekday() >= 5)][t.name] += 1
    if sum(wk[0].values()) >= 10 and sum(wk[1].values()) >= 5:

        def lean(side: int) -> str | None:
            other = 1 - side
            cands = [
                (n / (n + wk[other][name] + 1), name) for name, n in wk[side].items() if n >= 3
            ]
            return max(cands)[1] if cands else None

        wd, we = lean(0), lean(1)
        if wd and we and wd != we:
            add(
                "weekend_self",
                {"weekday_you": wd, "weekend_you": we},
                [t for t in y.ok if t.name in (wd, we)],
                [{"label": "Mon to Fri", "value": wd}, {"label": "Sat and Sun", "value": we}],
            )

    # --- Silly -----------------------------------------------------------------------------
    write_h = y.assistant_words / 40 / 60  # typing and thinking it yourself, ~40 words a minute
    read_h = y.assistant_words / 250 / 60
    add(
        "hours_saved",
        {
            "assistant_words": y.assistant_words,
            "napkin_hours_saved": round(max(0.0, write_h - read_h)),
            "method": "their words at 40 wpm to write, minus 250 wpm to read",
        },
    )
    return plans


def asked_twice(y, safe_user) -> dict | None:
    """The same question asked again at least two months later, as if for the first time."""
    from app.pipeline.fun import _sig

    by_topic: dict[str, list] = defaultdict(list)
    for m, local in safe_user:
        if "?" in m.text and 15 <= len(m.text) <= 220:
            t = y.conv_thread.get(m.conversation_id)
            by_topic[t.name if t else ""].append((local, m.conversation_id, m.text.strip()))
    best = None
    for topic, qs in by_topic.items():
        qs = qs[:: max(1, len(qs) // 200)]
        sigs = [(a, cid, q, _sig(q)) for a, cid, q in qs]
        sigs = [x for x in sigs if len(x[3]) >= 3]
        for i, (a, c1, q1, s1) in enumerate(sigs):
            for b, c2, q2, s2 in sigs[i + 1 :]:
                gap = abs((b - a).days)
                if (
                    c1 != c2
                    and gap >= 60
                    and len(s1 & s2) / len(s1 | s2) >= 0.6
                    and (best is None or gap > best["days_apart"])
                ):
                    first, second = ((a, q1), (b, q2)) if a <= b else ((b, q2), (a, q1))
                    best = {
                        "first": first[1],
                        "first_date": first[0].date().isoformat(),
                        "second": second[1],
                        "second_date": second[0].date().isoformat(),
                        "days_apart": gap,
                        "topic": topic or None,
                    }
    return best


def late_candidates(y, n: int = 40) -> list[dict]:
    rows = [
        (local, m.text.strip())
        for m, local in y.user
        if m.conversation_id in y.safe
        and (local.hour >= 23 or local.hour < 5)
        and 10 <= len(m.text.strip()) <= 200
        and "?" in m.text
    ]
    rows.sort()
    if len(rows) > n:
        step = len(rows) / n
        rows = [rows[int(i * step)] for i in range(n)]
    return [{"time": f"{local:%b %d %H:%M}", "question": q} for local, q in rows]


def life_snippets(y, n: int = 350) -> list[str]:
    """Titles and opening lines of safe conversations, spread over the year."""
    first: dict[int, str] = {}
    for m, _ in y.user:
        if m.conversation_id in y.safe and m.conversation_id not in first:
            first[m.conversation_id] = m.text.strip().replace("\n", " ")[:120]
    cids = sorted(first, key=lambda c: y.convs[c].started or date.min)
    if len(cids) > n:
        step = len(cids) / n
        cids = [cids[int(i * step)] for i in range(n)]
    return [f"{(y.convs[c].title or '').strip()[:60]} | {first[c]}" for c in cids]


def tone_rules(settings: Settings) -> str:
    """Extra tone lines from the person's fun toggles."""
    t = settings.fun_tone or {}
    lines = []
    if t.get("spicy"):
        lines.append(
            "SPICY: roast them properly. Sharp, cheeky, a little savage about their habits, "
            "like a best friend with a microphone. Still never about worth, body, identity, "
            "health, relationships, money or anything private."
        )
    if t.get("absurd"):
        lines.append(
            "UNHINGED: go absurd. Surreal comparisons, chaotic energy, wild metaphors, fake "
            "scientific units, deadpan nonsense. Keep the facts exact even when the framing is "
            "ridiculous."
        )
    if t.get("swearing"):
        lines.append("Swearing is allowed when it lands. Never at the person, only with them.")
    return "\n".join(f"- {line}" for line in lines)


async def model_more(y, settings: Settings, usage: llm.Usage, summary: dict) -> dict[str, Plan]:
    """The cards only a model can fill. Returns plans by type."""
    out: dict[str, Plan] = {}
    extra_tone = tone_rules(settings)
    health_ok = bool((settings.sensitivity or {}).get("physical_health"))

    life = await llm.complete_json(
        settings.model_story,
        "fun_life",
        prompts.FUN_LIFE,
        {
            "snippets": life_snippets(y),
            "health_allowed": health_ok,
            "private_categories": [
                c.replace("_", " ") for c, on in (settings.sensitivity or {}).items() if not on
            ],
        },
        usage,
        max_tokens=1500,
    )

    def strs(v, n: int, k: int = 80) -> list[str]:
        return [str(x)[:k] for x in (v or []) if x][:n] if isinstance(v, list) else []

    places = strs(life.get("places"), 8, 50)
    if places:
        out["places"] = Plan(
            "places", {"places": places}, items=[{"label": "Planned", "value": p} for p in places]
        )
    food = life.get("food") if isinstance(life.get("food"), dict) else None
    if food and food.get("dish"):
        out["food"] = Plan(
            "food", {"dish": str(food["dish"])[:60], "why": str(food.get("why", ""))[:200]}
        )
    bought = strs(life.get("nearly_bought"), 6, 60)
    if bought:
        out["nearly_bought"] = Plan(
            "nearly_bought",
            {"compared": bought},
            items=[{"label": "Compared", "value": b} for b in bought],
        )
    media = life.get("media") if isinstance(life.get("media"), dict) else {}
    media_rows = [
        {"label": kind.capitalize(), "value": item}
        for kind in ("books", "films", "shows", "music", "games")
        for item in strs(media.get(kind), 2, 50)
    ][:6]
    if media_rows:
        out["media"] = Plan("media", {"mentioned": media_rows}, items=media_rows)
    if health_ok and life.get("health"):
        out["health"] = Plan("health", {"line": str(life["health"])[:200]})
    people = [
        {"label": str(p.get("role", ""))[:30], "value": str(p.get("context", ""))[:70]}
        for p in (life.get("people") or [])
        if isinstance(p, dict) and p.get("role")
    ][:6]
    if people:
        out["people"] = Plan("people", {"roles": people}, items=people)

    timelines = [
        {"topic": t.name, "months": _months(t), "status": t.status_guess, "kind": t.kind}
        for t in y.ok[:15]
    ]
    story = await llm.complete_json(
        settings.model_story,
        "fun_story",
        prompts.FUN_STORY + (f"\n\nExtra tone:\n{extra_tone}" if extra_tone else ""),
        {"timelines": timelines, "summary": summary, "encyclopedia_fields": ENCYCLOPEDIA},
        usage,
        max_tokens=1800,
    )
    names = {t.name: t for t in y.ok}
    chain = [c for c in (story.get("handoffs") or []) if isinstance(c, dict) and c.get("topic")]
    chain = [c for c in chain if str(c["topic"]) in names][:5]
    if len(chain) >= 3:
        out["topic_handoffs"] = Plan(
            "topic_handoffs",
            {
                "chain": [
                    {"topic": c["topic"], "led_to_next_because": c.get("link", "")} for c in chain
                ]
            },
            [names[c["topic"]].id for c in chain],
            items=[
                {"label": f"{i + 1:02d}", "value": c["topic"], "note": str(c.get("link", ""))[:60]}
                for i, c in enumerate(chain)
            ],
        )
    fields = {}
    for row in story.get("fields") or []:
        if isinstance(row, dict) and row.get("field") in ENCYCLOPEDIA:
            fields[row["field"]] = str(row.get("topic", ""))[:40]
    if fields:
        out["encyclopedia"] = Plan(
            "encyclopedia",
            {"fields_touched": len(fields), "out_of": len(ENCYCLOPEDIA), "fields": sorted(fields)},
            items=[{"label": f.upper(), "value": t} for f, t in list(fields.items())[:6]],
        )
    book = story.get("book") if isinstance(story.get("book"), dict) else None
    if book and book.get("title"):
        chapters = strs(book.get("chapters"), 5, 60)
        out["year_as_book"] = Plan(
            "year_as_book",
            {
                "title": str(book["title"])[:60],
                "genre": str(book.get("genre", ""))[:40],
                "chapters": chapters,
            },
            items=[{"label": f"Chapter {i + 1}", "value": c} for i, c in enumerate(chapters)],
        )
    horo = story.get("horoscope") if isinstance(story.get("horoscope"), dict) else None
    if horo and horo.get("sign"):
        out["horoscope"] = Plan(
            "horoscope",
            {"sign": str(horo["sign"])[:40], "reading": str(horo.get("reading", ""))[:300]},
        )
    songs = [x for x in (story.get("playlist") or []) if isinstance(x, dict) and x.get("song")][:6]
    if songs:
        out["playlist"] = Plan(
            "playlist",
            {"songs": songs},
            items=[
                {"label": str(x.get("topic", ""))[:30], "value": str(x["song"])[:50]} for x in songs
            ],
        )
    movie = story.get("movie") if isinstance(story.get("movie"), dict) else None
    if movie and movie.get("title"):
        out["movie_poster"] = Plan(
            "movie_poster", {k: str(movie.get(k, ""))[:120] for k in ("title", "tagline", "genre")}
        )
    q = story.get("question_for_next_year")
    if isinstance(q, dict) and q.get("question"):
        out["question_for_next_year"] = Plan(
            "question_for_next_year",
            {"question": str(q["question"])[:160], "why": str(q.get("why", ""))[:200]},
        )
    left = story.get("out_of_left_field")
    if isinstance(left, dict) and str(left.get("topic", "")) in names:
        t = names[str(left["topic"])]
        out["out_of_left_field"] = Plan(
            "out_of_left_field",
            {"topic": t.name, "why": str(left.get("why", ""))[:200]},
            [t.id],
            t,
        )
    return out


def pick_rows(picks: dict, key: str, cands: list[dict], n: int, text_key: str) -> list[dict]:
    rows = []
    for i in picks.get(key) or []:
        try:
            i = int(i)
        except (TypeError, ValueError):
            continue
        if 0 <= i < len(cands) and cands[i] not in rows:
            rows.append(cands[i])
    return rows[:n]
