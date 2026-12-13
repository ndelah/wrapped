"""Art parameters per card. The backend stores only parameters; the React app draws them.

Same year model in, same art out: everything is derived from the year seed and the data.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from app.models import Settings, Thread

if TYPE_CHECKING:
    from app.pipeline.story import Plan

# Curated palettes: background, ink, then five accents. Warm ones for excited years,
# cool ones for reflective years.
PALETTES = {
    "ember": {
        "tone": "warm",
        "bg": "#14100d",
        "ink": "#f6efe4",
        "accents": ["#ff5a36", "#ffb000", "#ff8fab", "#f4e04d", "#2bd9a0"],
    },
    "riso": {
        "tone": "warm",
        "bg": "#f3ede2",
        "ink": "#1b1a17",
        "accents": ["#ff48b0", "#0078bf", "#ffe800", "#ff6c2f", "#00a95c"],
    },
    "dusk": {
        "tone": "warm",
        "bg": "#1a1024",
        "ink": "#f5ecff",
        "accents": ["#ff7a59", "#ffc857", "#e84b8a", "#9b5de5", "#00bbf9"],
    },
    "tide": {
        "tone": "cool",
        "bg": "#0b1418",
        "ink": "#e7f4f2",
        "accents": ["#2bd9a0", "#3a7bff", "#9ad1d4", "#c04bff", "#f4e04d"],
    },
    "fjord": {
        "tone": "cool",
        "bg": "#eef2f3",
        "ink": "#14202b",
        "accents": ["#1f4e79", "#4ba3c3", "#7bd389", "#e07a5f", "#8e7dbe"],
    },
    "night": {
        "tone": "cool",
        "bg": "#0d0d14",
        "ink": "#ecebf5",
        "accents": ["#7f7cff", "#4cc9f0", "#b8f2e6", "#ff9f1c", "#f15bb5"],
    },
}
WARM = {"excited", "proud", "happy", "hopeful", "curious", "joyful", "grateful"}
COOL = {"tired", "frustrated", "anxious", "calm", "reflective", "sad", "stressed"}


def choose_palette(threads: list[Thread], seed: int) -> dict:
    warm = cool = 0
    for t in threads:
        for label, n in (t.data.get("emotions") or {}).items():
            if label in WARM:
                warm += n
            elif label in COOL:
                cool += n
    tone = "warm" if warm >= cool else "cool"
    names = sorted(k for k, v in PALETTES.items() if v["tone"] == tone)
    name = names[seed % len(names)]
    return {"name": name, **PALETTES[name]}


def _norm(values: list[int | float]) -> list[float]:
    top = max(values) if values else 0
    return [round(v / top, 3) if top else 0.0 for v in values]


def card_art(
    plan: Plan, threads: list[Thread], stats: dict, palette: dict, number: int, settings: Settings
) -> dict:
    from app.pipeline.story import allowed

    seed = (int(stats.get("seed", 1)) * 31 + number * 7919) % 2**31
    top = threads[:8]
    forms = [
        {
            "weight": round(t.active_days / max(1, top[0].active_days), 3),
            "accent": i % len(palette["accents"]),
            # Off-category themes still shape the art, but carry no name.
            "name": t.name if allowed(t, settings) else None,
        }
        for i, t in enumerate(top)
        if t.sensitivity != "crisis"
    ]
    bursts = [
        {"month": t.last_seen.month - 1, "accent": i % len(palette["accents"])}
        for i, t in enumerate(threads)
        if t.status_guess == "done" and t.sensitivity != "crisis" and t.last_seen
    ][:6]
    subject = plan.subject
    if subject is not None:
        rings = _norm(subject.data.get("months") or [0] * 12)
        accent = next(
            (f["accent"] for f, t in zip(forms, top, strict=False) if t.id == subject.id),
            number % len(palette["accents"]),
        )
    else:
        rings = _norm(stats.get("months") or [0] * 12)
        accent = number % len(palette["accents"])
    style = "flow" if plan.type == "cover" else ("holo" if plan.type == "archetype" else "rings")
    extra = {}
    if plan.type in ("rhythm", "clock"):
        extra["hours"] = _norm(stats.get("hours") or [0] * 24)
    return {
        "style": style,
        "seed": seed,
        "palette": palette,
        "accent": accent,
        "rings": rings,
        "months": _norm(stats.get("months") or [0] * 12),
        "forms": forms,
        "bursts": bursts,
        **extra,
    }
