"""Plain, model-free stats for the fun set: language quirks, typos, sessions, topic life cycles.

Every function here is pure (texts and numbers in, facts out) so it is easy to test. The fun
stage decides which conversations are safe to read before calling these.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Iterable
from datetime import datetime, timedelta

# --- Language ---------------------------------------------------------------------------


def _set(words: str) -> set[str]:
    return set(words.split())


LANG_MARKERS: dict[str, set[str]] = {
    "English": _set("the and what how with this that you is can it would should"),
    "French": _set(
        "le la les est je une des pour avec pas comment pourquoi quoi c'est ça mais aussi"
    ),
    "Dutch": _set("het een ik niet wat hoe voor van zijn ook maar welke kan wij"),
    "German": _set("der die das und ist ich nicht wie für mit auch kann"),
    "Spanish": _set("el los las por para como una pero qué está muy"),
}
_TOKEN = re.compile(r"[a-zà-ÿ']+")


def language_hits(text: str) -> dict[str, int]:
    words = _TOKEN.findall(text.lower()[:2000])
    return {lang: sum(1 for w in words if w in marks) for lang, marks in LANG_MARKERS.items()}


def language_of(text: str) -> str | None:
    hits = language_hits(text)
    lang, n = max(hits.items(), key=lambda kv: kv[1])
    return lang if n >= 2 else None


def is_mixed(text: str) -> bool:
    """Two languages in one message (Franglais and friends)."""
    if len(text) > 400:
        return False
    hits = sorted(language_hits(text).values(), reverse=True)
    return hits[0] >= 2 and hits[1] >= 2


# --- Words, phrases, typos --------------------------------------------------------------

_WORD = re.compile(r"[a-zà-ÿ]{4,}")
_PHRASE_WORD = re.compile(r"[a-zà-ÿ']+")
FILLER = _set(
    "the a an and or to of in on for is it this that i you me my we be can could would should "
    "do does please how what why which le la les de des un une et je tu il est que pour"
)


def own_words(text: str) -> bool:
    """Skip pasted code, logs and documents: they are not the person's own words."""
    if len(text) > 1500:
        return False
    letters = sum(c.isalpha() or c.isspace() for c in text)
    return letters / max(1, len(text)) > 0.85


def signature_phrase(texts: Iterable[str], n_min: int = 3, n_max: int = 4) -> dict | None:
    counts: Counter[str] = Counter()
    for t in texts:
        if not own_words(t):
            continue
        words = _PHRASE_WORD.findall(t.lower())
        seen: set[str] = set()
        for n in range(n_min, n_max + 1):
            for i in range(len(words) - n + 1):
                gram = words[i : i + n]
                if sum(w not in FILLER for w in gram) < 2 or gram[0] in FILLER - {"i", "je"}:
                    continue
                g = " ".join(gram)
                if g not in seen:
                    seen.add(g)
                    counts[g] += 1
    if not counts:
        return None
    phrase, times = counts.most_common(1)[0]
    return {"phrase": phrase, "times": times} if times >= 3 else None


def _edits1(w: str) -> set[tuple[str, str]]:
    """Internal one-letter typos of w, tagged with their kind. Ending changes are skipped,
    since those are mostly plurals and tenses, not typos."""
    letters = "abcdefghijklmnopqrstuvwxyz"
    out: set[tuple[str, str]] = set()
    for i in range(1, len(w) - 1):
        out.add((w[:i] + w[i + 1 :], "drop"))
        out.add((w[:i] + w[i + 1] + w[i] + w[i + 2 :], "swap"))
        for c in letters:
            out.add((w[:i] + c + w[i + 1 :], "swap"))
            out.add((w[:i] + c + w[i:], "extra"))
    return out


def typos(texts: list[str], min_common: int = 25) -> dict:
    """Rare words one internal keystroke away from a word you use all the time."""
    vocab: Counter[str] = Counter()
    for t in texts:
        if own_words(t):
            vocab.update(_WORD.findall(t.lower()))
    common = {w: n for w, n in vocab.items() if n >= min_common}
    found: dict[str, tuple[str, int]] = {}
    for w, n in vocab.items():
        if n > 2 or w in common:
            continue
        for cand, _ in _edits1(w):
            if cand in common and common[cand] >= 30 * n:
                found[w] = (cand, n)
                break
    total = sum(n for _, n in found.values())
    best = max(found.items(), key=lambda kv: (kv[1][1], common[kv[1][0]]), default=None)
    return {
        "typos": total,
        "per_100_messages": round(100 * total / max(1, len(texts)), 1),
        "typo_of_the_year": {"typed": best[0], "meant": best[1][0], "times": best[1][1]}
        if best
        else None,
        "examples": [{"typed": w, "meant": c} for w, (c, _) in list(found.items())[:5]],
    }


EMOJI = re.compile(
    "[\U0001f300-\U0001faff\U00002600-\U000027bf\U0001f1e6-\U0001f1ff\U00002b50\U00002764]"
)


def emoji_stats(texts: list[str]) -> dict:
    c: Counter[str] = Counter()
    for t in texts:
        c.update(EMOJI.findall(t))
    return {
        "total": sum(c.values()),
        "distinct": len(c),
        "top": [{"emoji": e, "times": n} for e, n in c.most_common(5)],
    }


def shortest_messages(texts: list[str]) -> list[dict]:
    c = Counter(t.strip().lower() for t in texts if 0 < len(t.strip()) <= 12)
    return [{"message": m, "times": n} for m, n in c.most_common(5)]


def caps_and_bangs(texts: list[str]) -> dict:
    caps = []
    bangs = 0
    most = (0, "")
    for t in texts:
        letters = [c for c in t if c.isalpha()]
        if len(letters) >= 8 and sum(c.isupper() for c in letters) / len(letters) >= 0.7:
            caps.append(t.strip())
        b = t.count("!")
        bangs += b
        run = max((len(m) for m in re.findall(r"!+", t)), default=0)
        if run > most[0]:
            most = (run, t.strip())
    return {
        "caps_lock_messages": len(caps),
        "exclamation_marks": bangs,
        "longest_bang_run": most[0],
        "caps_example": min(caps, key=len)[:80] if caps else None,
    }


SWEARS = re.compile(
    r"\b(fuck\w*|shit\w*|damn\w*|crap|wtf|bullshit|bloody|merde|putain|bordel|chiant\w*|"
    r"fait chier|godverdomme|verdomme|kut|shiet|scheisse|scheiße|mierda|joder)\b",
    re.IGNORECASE,
)


def swearing(texts: list[str]) -> dict:
    c: Counter[str] = Counter()
    for t in texts:
        c.update(m.lower() for m in SWEARS.findall(t))
    total = sum(c.values())
    return {
        "swears": total,
        "per_100_messages": round(100 * total / max(1, len(texts)), 1),
        "favourite": c.most_common(1)[0][0] if c else None,
    }


VERBS = _set(
    "fix explain write make compare create translate summarize summarise help give show check "
    "find list rewrite improve review debug convert plan suggest generate draft"
)
VERB_RX = re.compile(r"^(?:(?:can|could|would) you |please |pls |hey,? )?([a-z]+)\b", re.IGNORECASE)


def leading_verbs(texts: list[str]) -> list[dict]:
    c: Counter[str] = Counter()
    for t in texts:
        m = VERB_RX.match(t.strip().lower())
        if m and m.group(1) in VERBS:
            c[m.group(1).replace("summarise", "summarize")] += 1
    return [{"verb": v, "times": n} for v, n in c.most_common(5)]


# --- Relationship with the AI -------------------------------------------------------------

THATS_WRONG = re.compile(
    r"\b(no,? (that'?s|this is|it'?s) (wrong|not (right|it|correct|what i))|that'?s (wrong|"
    r"incorrect|not (right|correct))|you'?re wrong|c'est faux|pas (ça|du tout)|non,? c'est "
    r"pas|klopt niet)\b",
    re.IGNORECASE,
)
PERFECT = re.compile(
    r"\b(perfect|parfait|exactly|nailed it|awesome|great job|well done|that works|it works|"
    r"ça marche|super merci|top merci|perfecto|perfekt)\b",
    re.IGNORECASE,
)
RETRY = re.compile(
    r"\b(try again|again|retry|still|same (error|issue|problem)|réessaie|encore|nog steeds)\b",
    re.IGNORECASE,
)
TEACH = re.compile(
    r"^(how|why|what|explain|teach|help me understand|can you explain|comment|pourquoi)\b",
    re.IGNORECASE,
)
DO_IT = re.compile(
    r"^(?:(?:can|could|would) you |please )?(write|make|create|generate|fix|do|build|draft|"
    r"rewrite|translate|give me|convert|[ée]cris|fais|cr[ée]e)\b",
    re.IGNORECASE,
)


def delegation(texts: list[str]) -> dict:
    do = sum(1 for t in texts if DO_IT.match(t.strip()))
    teach = sum(1 for t in texts if TEACH.match(t.strip()))
    total = max(1, do + teach)
    return {
        "do_it_for_me": do,
        "teach_me": teach,
        "do_it_percent": round(100 * do / total),
        "teach_me_percent": round(100 * teach / total),
    }


# --- Time ---------------------------------------------------------------------------------


def sessions(
    stamps: list[tuple[datetime, int]], gap_minutes: int = 45
) -> list[list[tuple[datetime, int]]]:
    """Group (local time, conversation id) pairs into sittings split by gaps."""
    out: list[list[tuple[datetime, int]]] = []
    for ts, cid in sorted(stamps):
        if out and ts - out[-1][-1][0] <= timedelta(minutes=gap_minutes):
            out[-1].append((ts, cid))
        else:
            out.append([(ts, cid)])
    return out


SEASONS = {
    "Winter": (11, 0, 1),
    "Spring": (2, 3, 4),
    "Summer": (5, 6, 7),
    "Autumn": (8, 9, 10),
}


def month_trend(months: list[int]) -> float:
    """Least-squares slope over the months a topic was active, scaled by its size."""
    pts = [(i, v) for i, v in enumerate(months)]
    n = len(pts)
    mx = sum(i for i, _ in pts) / n
    my = sum(v for _, v in pts) / n
    var = sum((i - mx) ** 2 for i, _ in pts)
    return sum((i - mx) * (v - my) for i, v in pts) / var if var else 0.0
