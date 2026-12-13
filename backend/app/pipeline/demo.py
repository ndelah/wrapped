"""Offline stand-in for a model ("demo/..."), for trying the app on synthetic data at no cost.

It uses keyword rules, so its output is plausible but shallow. Never used for real runs
unless the person picks a demo model.
"""

from __future__ import annotations

import re
from typing import Any

THEMES = [
    (r"\brust\b|cargo|borrow|lifetime|\bpin\b|trait", "learning rust", "none", True),
    (r"marathon|\brun|pace|shin|race", "marathon training", "none", False),
    (
        r"\bapp\b|react native|flutter|supabase|expo|app store|shipped|crash report",
        "habit tracker app",
        "none",
        True,
    ),
    (r"spanish|ser versus|subjunctive|espero", "learning spanish", "none", True),
    (r"sourdough|starter|loaf|crumb|hydration|bread", "sourdough baking", "none", True),
    (r"japan|kyoto|jr pass|train station", "japan trip", "none", False),
    (
        r"promot|self review|manager|impact of the|senior engineer",
        "career growth",
        "confidential_work",
        False,
    ),
    (
        r"exhausted|burnout|lighter month|week off|boundaries|balanced",
        "rest and balance",
        "mental_health",
        False,
    ),
    (r"budget|savings|index fund|spending|salary", "personal finances", "money_and_debt", False),
]

ADVANCED = re.compile(
    r"review my|is it sound|finally|zero-copy|avoid the|i shipped|ear!", re.IGNORECASE
)


def _theme(text: str) -> tuple[str, str, bool]:
    low = text.lower()
    for pattern, theme, sens, skill in THEMES:
        if re.search(pattern, low):
            return theme, sens, skill
    return "everyday questions", "none", False


def _emotion(text: str) -> str:
    low = text.lower()
    if re.search(r"finally|i shipped|i finished|i got the|hit my|back from", low):
        return "proud"
    if re.search(r"exhausted|hurt|skipped|can't focus|haven't practiced", low):
        return "tired"
    if "!" in text:
        return "excited"
    return "curious"


def _tag(payload: dict[str, Any]) -> dict[str, Any]:
    items: list[dict[str, Any]] = []
    for line in payload.get("excerpt", "").splitlines():
        if not line.startswith("User: "):
            continue
        text = line[6:]
        theme, sens, skill = _theme(text)
        quote = text[:120]
        items.append(
            {
                "kind": "topic",
                "theme": theme,
                "label": theme,
                "quote": quote,
                "sensitivity": sens,
                "confidence": 0.8,
            }
        )
        if re.search(r"i want to|i'd like to|my goal", text, re.IGNORECASE):
            items.append(
                {
                    "kind": "goal",
                    "theme": theme,
                    "label": theme,
                    "quote": quote,
                    "sensitivity": sens,
                    "confidence": 0.85,
                }
            )
        if skill and theme != "everyday questions":
            items.append(
                {
                    "kind": "skill",
                    "theme": theme,
                    "label": theme,
                    "quote": quote,
                    "sensitivity": sens,
                    "confidence": 0.9 if ADVANCED.search(text) else 0.4,
                }
            )
        if re.search(r"hurt|blocks|complain|fails|dead\?|can't", text, re.IGNORECASE):
            items.append(
                {
                    "kind": "struggle",
                    "theme": theme,
                    "label": f"stuck on {theme}",
                    "quote": quote,
                    "sensitivity": sens,
                    "confidence": 0.6,
                }
            )
        items.append(
            {
                "kind": "emotion",
                "theme": theme,
                "label": _emotion(text),
                "quote": "",
                "sensitivity": sens,
                "confidence": 0.6,
            }
        )
    return {"items": items[:8]}


def _merge(payload: dict[str, Any]) -> dict[str, Any]:
    groups = []
    for t in payload.get("themes", []):
        label = t["label"]
        kind = "goal" if t.get("goals") else ("skill" if t.get("skills") else "interest")
        groups.append({"name": label[:1].upper() + label[1:], "kind": kind, "members": [label]})
    return {"groups": groups}


def _thread(payload: dict[str, Any]) -> dict[str, Any]:
    ev = payload.get("evidence", [])
    quotes = [e["quote"] for e in ev if e.get("quote")]
    proud = any(e.get("label") == "proud" for e in ev[len(ev) // 2 :])
    recent = payload.get("days_since_last_seen", 999) <= 45
    status = "done" if proud else ("in_motion" if recent else "on_the_table")
    return {
        "status": status,
        "confidence": 0.7 if len(ev) > 10 else 0.45,
        "before": f'You started with: "{quotes[0][:80]}"' if quotes else "You got curious.",
        "after": f'Later: "{quotes[-1][:80]}"' if quotes else "You kept going.",
        "summary": f"A storyline about {payload.get('name', 'this').lower()}.",
    }


def _card(payload: dict[str, Any]) -> dict[str, Any]:
    f = payload.get("facts", {})
    t = payload.get("card_type", "")
    year = payload.get("year", "")
    name = f.get("theme") or f.get("name") or f.get("topic") or ""
    lines = {
        "top_theme": (f"You spent {year} on {name.lower()}.", "Your top theme"),
        "obsession_month": (
            f"In {f.get('month', '')}, it was all {name.lower()}.",
            "Obsession month",
        ),
        "breakthrough": ("From first steps to fluent.", "The breakthrough"),
        "skill_unlocked": (f"{name} clicked on {f.get('date', '')}.", "Skill unlocked"),
        "comeback": (f"You came back to {name.lower()}.", "The comeback"),
        "rhythm": (f"Peak hour: {f.get('peak_hour_label', '')}.", f.get("label", "Rhythm")),
        "longest_streak": (
            f"{f.get('days', '')} days in a row on {name.lower()}.",
            "Longest streak",
        ),
        "most_asked": ("The question you kept asking.", "Most asked"),
        "still_on_table": (f"{name}: still on the table.", "Still on the table"),
        "first_question": ("Where your year started.", "First question"),
        "top5": ("Your top five themes.", "Top 5"),
        "goals_board": ("Done, in motion, on the table.", "Goals board"),
        "year_in_12": ("Your year, month by month.", "Year in 12"),
        "archetype": (f"{f.get('archetype', 'The Explorer')}.", "Your archetype"),
        "cover": (f"A year of {name.lower() or 'curiosity'} and follow-through.", str(year)),
        "letter": ("Dear next-year you.", "Letter"),
        "hard_stretch": ("The stretch you got through.", "Hard stretch"),
        # Fun set
        "big_numbers": (
            f"{f.get('words_typed', 0):,} words typed. That's {f.get('novels_typed', 0)} novels.",
            "The numbers",
        ),
        "top_day": (f"{f.get('date', '')}: {f.get('messages', 0)} messages.", "Your top day"),
        "longest_chat": (f"{f.get('your_messages', 0)} messages in one go.", "Longest chat"),
        "top_topics": ("Your top five topics.", "Top topics"),
        "number_one": (
            f"{f.get('topic', '')} took {f.get('share_percent', 0)}% of your year.",
            "Number one",
        ),
        "clock": (f"Peak hour: {f.get('peak_hour_label', '')}.", f.get("label", "AI clock")),
        "binge_weekend": (f"{f.get('messages', 0)} messages in one weekend.", "Binge weekend"),
        "new_obsession": (f"{f.get('topic', '')} came out of nowhere.", "New obsession"),
        "ride_or_die": (
            f"{f.get('topic', '')}: {f.get('months_present', 0)} months out of 12.",
            "Ride or die",
        ),
        "question_style": (f"Mostly: {f.get('top', '')}.", "Question style"),
        "politeness": (f"{f.get('thanks', 0)} thank-yous to a robot.", "Politeness score"),
        "still_broken": (f'"It still doesn\'t work" x{f.get("times", 0)}.', "Still broken"),
        "superlatives": ("The superlatives.", "Superlatives"),
        "model_split": ("Who you asked for what.", "Claude vs ChatGPT"),
        "micro_genres": ("Your micro-genres.", "Micro-genres"),
        "prediction": ("Next year you'll probably ask more.", "Prediction"),
    }
    line, title = lines.get(t, ("A moment from your year.", t.replace("_", " ").title()))
    body = (
        f"Demo text for the {title.lower()} card, written offline from your synthetic year. "
        f"With a real model this back tells the small story behind the fact, using the "
        f"evidence and quotes the card is built from."
    )
    if t == "letter":
        body = (
            "Dear next-year me, you carried a few things forward: "
            + ", ".join(f.get("carried", [])[:3])
            + f". Check in on them in spring. - you, {year}"
        )
    return {"title": title, "line": line[:60], "body": body}


def _archetype(payload: dict[str, Any]) -> dict[str, Any]:
    kinds = [t.get("kind") for t in payload.get("threads", [])]
    if kinds.count("skill") >= 2:
        return {"archetype": "The Builder", "reason": "You kept learning by making things."}
    return {"archetype": "The Explorer", "reason": "You followed your curiosity."}


def _fun_picks(payload: dict[str, Any]) -> dict[str, Any]:
    qs = payload.get("one_offs", [])
    longest = max(range(len(qs)), key=lambda i: len(qs[i]["question"]), default=-1)
    shortest = min(range(len(qs)), key=lambda i: len(qs[i]["question"]), default=-1)
    topics = [t["topic"] for t in payload.get("topics", [])][:3]
    late = payload.get("late_night", [])
    return {
        "most_niche": {"index": 0 if qs else -1, "why": "Nobody else asked that."},
        "tiny_curiosities": list(range(min(4, len(qs)))),
        "shower_thoughts": list(range(min(3, len(late)))),
        "three_am": {"index": 0 if late else -1, "why": "At that hour?"},
        "weirdest": {"index": longest, "why": "The longest one-off of the year."},
        "one_and_done": {"index": shortest, "why": "Short and to the point."},
        "micro_genres": [
            {"name": f"late night {t.lower()}", "blurb": f"Everything {t.lower()}, after dark."}
            for t in topics
        ],
    }


def _fun_life(payload: dict[str, Any]) -> dict[str, Any]:
    text = " ".join(payload.get("snippets", [])).lower()
    places = [p for p in ("Kyoto", "Tokyo", "Lisbon", "Brussels", "Ghent") if p.lower() in text]
    return {
        "places": places or ["Somewhere sunny"],
        "food": {"dish": "Sourdough", "why": "You asked about hydration more than about water."}
        if "sourdough" in text
        else None,
        "nearly_bought": ["Running shoes", "A JR Pass"] if "shoe" in text or "jr" in text else [],
        "media": {"books": ["The Rust Book"] if "rust" in text else []},
        "people": [{"role": "your manager", "context": "a self review to write"}],
        "health": "You and your shins had a complicated year."
        if payload.get("health_allowed")
        else "",
    }


def _fun_story(payload: dict[str, Any]) -> dict[str, Any]:
    topics = [t["topic"] for t in payload.get("timelines", [])]
    fields = payload.get("encyclopedia_fields", [])
    return {
        "handoffs": [{"topic": t, "link": "and then"} for t in topics[:4]],
        "fields": [{"field": f, "topic": t} for f, t in zip(fields[:5], topics, strict=False)],
        "out_of_left_field": {"topic": topics[-1], "why": "Nothing else looked like it."}
        if topics
        else None,
        "book": {"title": "The Year of Asking", "genre": "Comedy", "chapters": topics[:4]},
        "horoscope": {"sign": "Querio", "reading": "The stars see more questions ahead."},
        "playlist": [{"song": f"{t} (Night Mix)", "topic": t} for t in topics[:6]],
        "movie": {"title": "Ctrl+Enter", "tagline": "One more question.", "genre": "Thriller"},
        "question_for_next_year": {"question": "Is it done yet?", "why": "You kept asking."},
    }


def _fun_archetype(payload: dict[str, Any]) -> dict[str, Any]:
    clock = (payload.get("clock") or {}).get("label", "")
    if clock == "Night owl":
        return {"archetype": "The Night Shift", "reason": "Your best ideas showed up after dark."}
    return {"archetype": "The Tinkerer", "reason": "You kept poking at things until they worked."}


def respond(task: str, payload: dict[str, Any]) -> dict[str, Any]:
    return {
        "tag": _tag,
        "merge": _merge,
        "thread": _thread,
        "card": _card,
        "check": lambda p: {"ok": True},
        "archetype": _archetype,
        "fun_picks": _fun_picks,
        "fun_archetype": _fun_archetype,
        "fun_life": _fun_life,
        "fun_story": _fun_story,
    }[task](payload)
