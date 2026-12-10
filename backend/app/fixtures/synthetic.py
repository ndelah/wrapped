"""Synthetic Claude and ChatGPT exports for development and tests.

Builds a believable year for a made-up person, written in the documented export formats,
so the whole pipeline can run before real exports arrive. Deterministic for a given seed.

    python -m app.fixtures.synthetic --out ./exports --year 2026
"""

from __future__ import annotations

import argparse
import io
import json
import random
import uuid
import zipfile
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

# Each theme: months it is active (weight per month 1-12), and user lines by stage.
# Stage 0 = early/beginner, 1 = middle, 2 = late/advanced.


@dataclass
class Theme:
    key: str
    title_words: list[str]
    months: dict[int, int]
    lines: list[list[str]]


THEMES: list[Theme] = [
    Theme(
        "rust",
        ["Rust", "Borrow checker", "Cargo", "Rust async", "Lifetimes"],
        {2: 3, 3: 9, 4: 6, 5: 4, 6: 1, 9: 1, 10: 1},
        [
            [
                "I want to learn Rust this year. What is ownership, in simple words?",
                "Why does the borrow checker complain when I use a variable after passing it?",
                "What is the difference between String and &str?",
                "How do I install Rust and make my first cargo project?",
            ],
            [
                "How do I share state between threads with Arc and Mutex?",
                "My lifetimes annotation fails on a struct holding a reference. How do I fix it?",
                "When should I use Box<dyn Trait> versus generics?",
                "How do I write an iterator adapter for my own type?",
            ],
            [
                "Can you review my zero-copy parser? I use lifetimes tied to the input buffer.",
                "Is it sound to implement Send for this wrapper around a raw pointer?",
                "How do I avoid the async-trait allocation with return position impl Trait?",
                "I finally get Pin. Can you check my self-referential future explanation?",
            ],
        ],
    ),
    Theme(
        "marathon",
        ["Marathon plan", "Long run", "Running pace", "Shin splints", "Race week"],
        {1: 4, 2: 4, 3: 3, 4: 4, 5: 4, 6: 1, 8: 3, 9: 5},
        [
            [
                "My goal is to run the Brussels marathon in September. Can you make a plan?",
                "I can run 5 km. How do I build up to a half marathon?",
                "What pace should my easy runs be?",
            ],
            [
                "I skipped two weeks of training. How do I get back into it?",
                "My shins hurt after the long run. Should I rest?",
                "Okay, I'm back to running after the summer break. Can we rebuild the plan?",
            ],
            [
                "Race week! What should I eat the day before the marathon?",
                "I finished the marathon in 4:12! How should I recover?",
                "What negative split strategy would work for my next race?",
            ],
        ],
    ),
    Theme(
        "habit_app",
        ["Habit tracker app", "React Native", "App launch", "Supabase", "App Store review"],
        {1: 1, 5: 2, 6: 4, 7: 3, 8: 4, 9: 4, 10: 6, 11: 5},
        [
            [
                "I'd like to build a habit tracker app as a side project. Where do I start?",
                "React Native or Flutter for a small solo app?",
                "How should I model habits and streaks in Postgres?",
            ],
            [
                "How do I add push reminders with Expo notifications?",
                "My Supabase row level security policy blocks inserts. Why?",
                "Can you help me write the App Store description?",
            ],
            [
                "I shipped the app! 120 people signed up in the first week. What next?",
                "How do I set up crash reporting now that real users have the app?",
                "Plan the v1.1 release with the top three feature requests.",
            ],
        ],
    ),
    Theme(
        "spanish",
        ["Spanish practice", "Spanish verbs", "Subjunctive", "Duolingo streak"],
        {1: 5, 2: 3, 3: 2, 4: 1, 11: 1},
        [
            [
                "I want to be conversational in Spanish by the summer. Can we practice?",
                "Explain ser versus estar with examples.",
                "Correct my Spanish: Ayer yo fui al mercado y compré manzanas.",
            ],
            [
                "When do I use the subjunctive after 'espero que'?",
                "Let's do a short conversation about travel in Spanish.",
            ],
            [
                "I haven't practiced Spanish in months. Is it worth picking it up again?",
            ],
        ],
    ),
    Theme(
        "sourdough",
        ["Sourdough starter", "Bread hydration", "Bread scoring"],
        {1: 2, 2: 2, 3: 1, 10: 2, 11: 3, 12: 2},
        [
            [
                "How do I make a sourdough starter from scratch?",
                "My starter smells like nail polish. Is it dead?",
            ],
            [
                "What hydration should I use for an open crumb?",
                "How do I score a loaf so it opens nicely?",
            ],
            [
                "My loaf finally had an ear! How do I make a rye version?",
            ],
        ],
    ),
    Theme(
        "japan",
        ["Japan trip", "Kyoto itinerary", "JR pass"],
        {6: 1, 7: 2, 8: 3, 9: 3, 10: 4},
        [
            [
                "I'm planning a two week trip to Japan in October. Help me with an itinerary.",
                "Is the JR pass still worth it?",
            ],
            [
                "What are quiet temples in Kyoto away from the crowds?",
                "Translate: where is the nearest train station?",
            ],
            [
                "Back from Japan. Help me write a short travel journal from my notes.",
            ],
        ],
    ),
    Theme(
        "promotion",
        ["Promotion case", "Performance review", "Staff engineer"],
        {2: 1, 3: 2, 4: 2, 9: 1, 11: 3, 12: 3},
        [
            [
                "I want to get promoted to senior engineer at Acme this year. What should I do?",
                "How do I write a strong self review for my manager Sarah?",
            ],
            [
                "Help me document the impact of the payments migration project.",
            ],
            [
                "I got the promotion! How do I set goals for the first six months?",
            ],
        ],
    ),
    Theme(
        "burnout",
        ["Feeling tired", "Work life balance", "Rest"],
        {6: 2, 7: 4, 8: 1},
        [
            [
                "I feel exhausted all the time and I can't focus at work. Is this burnout?",
                "How do I tell my manager I need a lighter month?",
            ],
            [
                "I took a week off and I feel a bit better. How do I keep boundaries?",
            ],
            [
                "Things feel much more balanced now. What habits help me not slide back?",
            ],
        ],
    ),
    Theme(
        "budget",
        ["Monthly budget", "Savings plan", "Index funds"],
        {1: 3, 4: 1, 9: 1, 12: 1},
        [
            [
                "Help me set up a monthly budget. I want to save 20% of my salary.",
                "What is an index fund and how do I start?",
            ],
            ["Review my spending categories for this month."],
            ["I hit my savings target for the year. How should I adjust the plan?"],
        ],
    ),
    Theme(
        "misc",
        ["Quick question", "Recipe idea", "Email draft", "Gift ideas", "Movie recommendation"],
        {m: 2 for m in range(1, 13)},
        [
            [
                "Give me a quick dinner idea with chickpeas and spinach.",
                "Rewrite this email to sound more friendly.",
                "What is a good birthday gift for my sister who likes climbing?",
                "Recommend a slow, beautiful movie for a rainy Sunday.",
            ]
        ]
        * 3,
    ),
]

REPLIES = [
    "Good question. Here is a clear way to think about it, step by step.",
    "Here's a short answer, then the details and an example.",
    "Let's break it down. First, the core idea, then a small plan you can follow.",
    "Nice progress! Here are a few suggestions and one thing to watch out for.",
]

# Hours skew late: a night owl with a lunch bump.
HOUR_WEIGHTS = [3, 2, 1, 0, 0, 0, 0, 1, 2, 3, 3, 3, 5, 4, 3, 3, 3, 3, 4, 6, 7, 8, 9, 7]


def _stage(month: int, months: list[int]) -> int:
    first, last = min(months), max(months)
    if last == first:
        return 0
    pos = (month - first) / (last - first)
    return 0 if pos < 0.34 else (1 if pos < 0.75 else 2)


def generate_year(year: int, seed: int = 7, scale: float = 1.0) -> list[dict]:
    """Return a neutral list of conversations: title, source, messages [(role, text, ts)]."""
    rnd = random.Random(seed)
    convs: list[dict] = []
    for theme in THEMES:
        months = sorted(theme.months)
        for month, weight in theme.months.items():
            for _ in range(int(weight * 2 * scale + rnd.random())):
                day = rnd.randint(1, 28)
                hour = rnd.choices(range(24), HOUR_WEIGHTS)[0]
                start = datetime(year, month, day, hour, rnd.randint(0, 59), tzinfo=UTC)
                stage = _stage(month, months)
                pool = theme.lines[min(stage, len(theme.lines) - 1)]
                turns = rnd.randint(1, 4)
                msgs = []
                t = start
                for i in range(turns):
                    q = pool[(i + rnd.randint(0, 9)) % len(pool)]
                    msgs.append(("user", q, t))
                    t += timedelta(seconds=rnd.randint(5, 40))
                    reply = rnd.choice(REPLIES) + " " + q.split("?")[0][:80] + "..."
                    msgs.append(("assistant", reply, t))
                    t += timedelta(minutes=rnd.randint(1, 15))
                convs.append(
                    {
                        "title": rnd.choice(theme.title_words),
                        "theme": theme.key,
                        "source": "claude" if rnd.random() < 0.55 else "chatgpt",
                        "messages": msgs,
                    }
                )
    # A few from the previous year, outside the default window.
    for i in range(6 if scale >= 1 else 2):
        start = datetime(year - 1, 11 + i % 2, 3 + i, 21, 0, tzinfo=UTC)
        convs.append(
            {
                "title": "Old question",
                "theme": "misc",
                "source": "claude" if i % 2 else "chatgpt",
                "messages": [
                    ("user", "What should my goals for next year be?", start),
                    ("assistant", "Let's think about what matters most to you.", start),
                ],
            }
        )
    convs.sort(key=lambda c: c["messages"][0][2])
    return convs


def _iso(ts: datetime) -> str:
    return ts.strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


def to_claude(convs: list[dict], seed: int = 7) -> list[dict]:
    rnd = random.Random(seed)
    out = []
    for i, c in enumerate(convs):
        msgs = []
        for j, (role, text, ts) in enumerate(c["messages"]):
            m = {
                "uuid": str(uuid.UUID(int=rnd.getrandbits(128))),
                "sender": "human" if role == "user" else "assistant",
                "created_at": _iso(ts),
                "updated_at": _iso(ts),
                "attachments": [],
                "files": [],
            }
            # Newer exports put text in content blocks and may leave `text` empty.
            if (i + j) % 3 == 0:
                m["text"] = ""
                m["content"] = [
                    {
                        "type": "text",
                        "text": text,
                        "start_timestamp": _iso(ts),
                        "stop_timestamp": _iso(ts),
                        "citations": [],
                    }
                ]
            else:
                m["text"] = text
                m["content"] = [{"type": "text", "text": text}]
            msgs.append(m)
        out.append(
            {
                "uuid": str(uuid.UUID(int=rnd.getrandbits(128))),
                "name": c["title"],
                "created_at": _iso(c["messages"][0][2]),
                "updated_at": _iso(c["messages"][-1][2]),
                "account": {"uuid": "00000000-0000-0000-0000-000000000001"},
                "chat_messages": msgs,
            }
        )
    return out


def to_chatgpt(convs: list[dict], seed: int = 7) -> list[dict]:
    rnd = random.Random(seed + 1)

    def nid() -> str:
        return str(uuid.UUID(int=rnd.getrandbits(128)))

    out = []
    for i, c in enumerate(convs):
        mapping: dict[str, dict] = {}
        root = nid()
        mapping[root] = {"id": root, "message": None, "parent": None, "children": []}
        sys_id = nid()
        t0 = c["messages"][0][2].timestamp()
        mapping[sys_id] = {
            "id": sys_id,
            "message": {
                "id": sys_id,
                "author": {"role": "system", "name": None, "metadata": {}},
                "create_time": None,
                "content": {"content_type": "text", "parts": [""]},
                "metadata": {"is_visually_hidden_from_conversation": True},
            },
            "parent": root,
            "children": [],
        }
        mapping[root]["children"].append(sys_id)
        parent = sys_id
        for j, (role, text, ts) in enumerate(c["messages"]):
            mid = nid()
            content: dict = {"content_type": "text", "parts": [text]}
            if role == "user" and j == 0 and i % 11 == 0:
                content = {
                    "content_type": "multimodal_text",
                    "parts": [
                        {
                            "content_type": "image_asset_pointer",
                            "asset_pointer": "file-service://x",
                        },
                        text,
                    ],
                }
            mapping[mid] = {
                "id": mid,
                "message": {
                    "id": mid,
                    "author": {"role": role, "name": None, "metadata": {}},
                    "create_time": ts.timestamp(),
                    "update_time": None,
                    "content": content,
                    "status": "finished_successfully",
                    "metadata": {"model_slug": "gpt-5" if role == "assistant" else None},
                    "recipient": "all",
                },
                "parent": parent,
                "children": [],
            }
            mapping[parent]["children"].append(mid)
            # An abandoned branch: an earlier edit of the first question.
            if role == "user" and j == 0 and i % 7 == 0:
                alt = nid()
                mapping[alt] = {
                    "id": alt,
                    "message": {
                        "id": alt,
                        "author": {"role": "user", "name": None, "metadata": {}},
                        "create_time": ts.timestamp() - 30,
                        "content": {
                            "content_type": "text",
                            "parts": ["(draft, discarded) " + text],
                        },
                        "metadata": {},
                    },
                    "parent": parent,
                    "children": [],
                }
                mapping[parent]["children"].insert(0, alt)
            # A tool call node in some assistant turns.
            if role == "assistant" and i % 9 == 0 and j == 1:
                tool = nid()
                mapping[tool] = {
                    "id": tool,
                    "message": {
                        "id": tool,
                        "author": {"role": "tool", "name": "web.run", "metadata": {}},
                        "create_time": ts.timestamp(),
                        "content": {"content_type": "text", "parts": ["search results..."]},
                        "metadata": {},
                    },
                    "parent": mid,
                    "children": [],
                }
                mapping[mid]["children"].append(tool)
                mid = tool
            parent = mid
        cid = nid()
        out.append(
            {
                "title": c["title"],
                "create_time": t0,
                "update_time": c["messages"][-1][2].timestamp(),
                "mapping": mapping,
                "moderation_results": [],
                "current_node": parent,
                "conversation_id": cid,
                "id": cid,
                "default_model_slug": "gpt-5",
            }
        )
    return out


def write_zip(path: Path, files: dict[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in files.items():
            z.writestr(name, json.dumps(data, ensure_ascii=False))
    path.write_bytes(buf.getvalue())


def build_exports(
    out_dir: Path, year: int, seed: int = 7, scale: float = 1.0, suffix: str = ""
) -> tuple[Path, Path]:
    convs = generate_year(year, seed, scale)
    claude = [c for c in convs if c["source"] == "claude"]
    chatgpt = [c for c in convs if c["source"] == "chatgpt"]
    claude_zip = out_dir / f"claude-export{suffix}.zip"
    chatgpt_zip = out_dir / f"chatgpt-export{suffix}.zip"
    write_zip(
        claude_zip,
        {
            "conversations.json": to_claude(claude, seed),
            "users.json": [{"uuid": "00000000-0000-0000-0000-000000000001", "full_name": "Sam"}],
            "projects.json": [],
        },
    )
    write_zip(
        chatgpt_zip,
        {"conversations.json": to_chatgpt(chatgpt, seed), "user.json": {"id": "user-x"}},
    )
    return claude_zip, chatgpt_zip


def build_claude_context(out_dir: Path, suffix: str = "") -> tuple[Path, Path]:
    """Projects and memories as the split Claude export ships them (one zip each)."""
    acct = "00000000-0000-0000-0000-000000000001"
    projects = out_dir / f"projects-000{suffix}.zip"
    memories = out_dir / f"memories-000{suffix}.zip"
    write_zip(
        projects,
        {
            "projects/11111111-0000-0000-0000-000000000001.json": {
                "uuid": "11111111-0000-0000-0000-000000000001",
                "name": "Learning Rust",
                "description": "Get good enough at Rust to ship a real parser this year.",
                "is_private": True,
                "is_starter_project": False,
                "prompt_template": "Explain like a patient mentor. Push me to write tests.",
                "created_at": "2026-02-03T09:00:00.000000+00:00",
                "updated_at": "2026-10-01T09:00:00.000000+00:00",
                "creator": {"uuid": acct, "full_name": "Sam"},
                "docs": [
                    {
                        "uuid": "22222222-0000-0000-0000-000000000001",
                        "filename": "parser-notes.md",
                        "content": "Zero-copy parser plan: tokens borrow from the input.",
                        "created_at": "2026-03-01T09:00:00.000000+00:00",
                    }
                ],
            },
            "projects/11111111-0000-0000-0000-000000000002.json": {
                "uuid": "11111111-0000-0000-0000-000000000002",
                "name": "How to use Claude",
                "description": "An example project.",
                "is_private": True,
                "is_starter_project": True,
                "prompt_template": "",
                "created_at": "2026-01-01T09:00:00.000000+00:00",
                "updated_at": "2026-01-01T09:00:00.000000+00:00",
                "creator": {"uuid": acct, "full_name": "Sam"},
                "docs": [],
            },
        },
    )
    write_zip(
        memories,
        {
            f"memories/{acct}.json": {
                "account_uuid": acct,
                "memory_files": [
                    {
                        "path": "/areas/marathon-training.md",
                        "content": "Training for a first marathon in autumn. Long runs on Sundays.",
                        "updated_at": "2026-09-20T08:00:00.000000+00:00",
                    },
                    {
                        "path": "/people/partner.md",
                        "content": "Private note about someone close.",
                        "updated_at": "2026-09-20T08:00:00.000000+00:00",
                    },
                    {
                        "path": "/topics/health-notes.md",
                        "content": "Private health note.",
                        "updated_at": "2026-09-20T08:00:00.000000+00:00",
                    },
                ],
            }
        },
    )
    return projects, memories


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", type=Path, default=Path("exports"))
    ap.add_argument("--year", type=int, default=datetime.now(UTC).year)
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--minimal", action="store_true", help="a few dozen conversations")
    a = ap.parse_args()
    scale, suffix = (0.12, "-minimal") if a.minimal else (1.0, "")
    for p in build_exports(a.out, a.year, a.seed, scale, suffix):
        print(p)


if __name__ == "__main__":
    main()
