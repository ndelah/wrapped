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
    name = f.get("theme") or f.get("name") or ""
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


def respond(task: str, payload: dict[str, Any]) -> dict[str, Any]:
    return {
        "tag": _tag,
        "merge": _merge,
        "thread": _thread,
        "card": _card,
        "check": lambda p: {"ok": True},
        "archetype": _archetype,
    }[task](payload)
