import time


def _upload(client, exports):
    files = [("files", (p.name, p.read_bytes(), "application/zip")) for p in exports]
    r = client.post("/api/imports", files=files)
    assert r.status_code == 200, r.text
    return r.json()


def _wait(client, timeout=60):
    end = time.time() + timeout
    while time.time() < end:
        s = client.get("/api/pipeline/status").json()
        if not s["running"]:
            return s
        time.sleep(0.2)
    raise AssertionError("pipeline did not finish")


def test_import_is_idempotent_and_stats(client, exports):
    client.patch("/api/settings", json={"year": 2026, "timezone": "Europe/Brussels"})
    first = _upload(client, exports)
    stats = first["stats"]
    assert stats["window"]["label"] == 2026
    assert stats["conversations"] > 100
    assert stats["chronotype"] == "night_owl"
    assert stats["longest_streak"]["days"] >= 1
    assert sum(stats["months"]) == stats["active_days"]
    again = _upload(client, exports)
    assert all(b["new_conversations"] == 0 for b in again["imports"])
    assert again["stats"]["conversations"] == stats["conversations"]


def test_full_pipeline_with_demo_model(client, exports):
    client.patch(
        "/api/settings",
        json={
            "year": 2026,
            "timezone": "Europe/Brussels",
            "model_tag": "demo/x",
            "model_year": "demo/x",
            "model_story": "demo/x",
        },
    )
    _upload(client, exports)
    est = client.post("/api/pipeline/estimate").json()
    assert est["chunks"] > 0 and est["total_cost"] == 0

    assert client.post("/api/pipeline/run", json={}).status_code == 200
    s = _wait(client)
    stages = {r["stage"]: r for r in s["runs"]}
    assert all(stages[k]["status"] == "done" for k in ("tag", "year", "story")), s

    threads = client.get("/api/threads").json()
    names = {t["name"].lower() for t in threads}
    assert "learning rust" in names
    burnout = next(t for t in threads if t["name"].lower() == "rest and balance")
    assert burnout["sensitivity"] == "mental_health" and burnout["named"] is False

    cards = client.get("/api/sets/2026").json()
    types = [c["type"] for c in cards]
    assert types[-2:] == ["cover", "letter"]
    assert "rhythm" in types and "top5" in types and "goals_board" in types
    assert "hard_stretch" not in types  # mental health is off by default
    numbered = [c for c in cards if c["number"]]
    assert numbered[0]["back"]["label"].startswith(f"01/{len(numbered):02d}")
    # Off-category themes never appear by name on any card.
    blob = str([c["back"] for c in cards]).lower()
    assert "rest and balance" not in blob and "career growth" not in blob
    # ...but they still shape the cover art, unnamed.
    cover = next(c for c in cards if c["type"] == "cover")
    assert any(f["name"] is None for f in cover["art"]["forms"])

    # Re-running the tag stage hits the cache.
    client.post("/api/pipeline/run", json={})
    s = _wait(client)
    tag_run = next(r for r in s["runs"] if r["stage"] == "tag")
    assert "cached" in tag_run["message"]

    # Edit, hide, sources, reset.
    card = cards[0]
    r = client.patch(f"/api/cards/{card['id']}", json={"line": "Edited", "hidden": True}).json()
    assert r["back"]["line"] == "Edited" and r["hidden"] and r["edited"]
    src = client.get(f"/api/cards/{card['id']}/sources").json()
    assert src["threads"] and src["threads"][0]["conversations"]
    r = client.post(f"/api/cards/{card['id']}/reset").json()
    assert not r["hidden"] and r["back"]["line"] != "Edited"

    shelf = client.get("/api/sets").json()
    assert shelf[0]["year"] == 2026 and shelf[0]["cover"]


def test_sensitive_toggle_adds_hard_stretch(client, exports):
    client.patch(
        "/api/settings",
        json={
            "year": 2026,
            "model_tag": "demo/x",
            "model_year": "demo/x",
            "model_story": "demo/x",
            "sensitivity": {"mental_health": True},
        },
    )
    _upload(client, exports)
    client.post("/api/pipeline/run", json={})
    _wait(client)
    types = [c["type"] for c in client.get("/api/sets/2026").json()]
    assert "hard_stretch" in types


def test_demo_endpoint_and_wipe(client):
    r = client.post("/api/demo").json()
    assert r["stats"]["conversations"] > 0
    assert client.get("/api/settings").json()["model_story"].startswith("demo/")
    client.delete("/api/data")
    assert client.get("/api/health").json()["conversations"] == 0


def test_pdf_export(client):
    face = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="-30 -30 690 940">'
        '<rect x="-30" y="-30" width="690" height="940" fill="#123"/>'
        '<text x="40" y="100" font-size="60" fill="#fff">Hi</text></svg>'
    )
    r = client.post(
        "/api/export/pdf",
        json={
            "year": 2026,
            "cards": [
                {"number": 1, "front": face, "back": face},
                {"number": 0, "front": face, "back": face, "large": True},
            ],
        },
    )
    assert r.status_code == 200
    assert r.content[:4] == b"%PDF"
    import io

    from pypdf import PdfReader

    pages = PdfReader(io.BytesIO(r.content)).pages
    assert len(pages) == 4
    w_mm = float(pages[0].mediabox.width) / 72 * 25.4
    assert abs(w_mm - (63 + 2 * 3 + 2 * 9)) < 0.5


def test_split_claude_parts_and_unrecognised_files(client, exports, tmp_path):
    from app.fixtures.synthetic import build_claude_context, write_zip

    projects, memories = build_claude_context(tmp_path)
    design = tmp_path / "design_chats-000.zip"
    write_zip(design, {"design_chats/x.json": {}})
    junk = tmp_path / "holiday.zip"
    write_zip(junk, {"photo.json": {}})
    r = client.post(
        "/api/imports",
        files=[
            ("files", (p.name, p.read_bytes(), "application/zip"))
            for p in (*exports, projects, memories, design, junk)
        ],
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert [b["file_name"] for b in body["imports"]] == [
        exports[0].name,
        exports[1].name,
        "projects-000.zip",
        "memories-000.zip",
    ]
    assert body["imports"][2]["projects"] == 1 and body["imports"][3]["memories"] == 3
    assert body["skipped"][0]["file"] == "design_chats-000.zip"
    assert body["errors"][0]["file"] == "holiday.zip"
    assert "does not recognise" in body["errors"][0]["error"]
    assert body["stats"]["context"] == {"project": 1, "memory": 3}

    # Only unrecognised files: a clear 422.
    r = client.post("/api/imports", files=[("files", ("holiday.zip", junk.read_bytes()))])
    assert r.status_code == 422 and "holiday.zip" in r.json()["detail"]

    # Private memories stay out of the year model while their category is off.
    from sqlmodel import Session

    from app.db import get_engine
    from app.pipeline.yearmodel import background, related_notes

    with Session(get_engine()) as s:
        notes = background(s, private={"relationships_and_sex", "physical_health"})
        assert [n["title"] for n in notes] == ["Learning Rust", "Marathon training"]
        assert len(background(s, private=set())) == 4
    hits = related_notes(notes, "Marathon", ["marathon"], ["training plan"])
    assert [n["title"] for n in hits] == ["Marathon training"]


def test_fun_mode_alongside_goals(client, exports):
    client.patch(
        "/api/settings",
        json={
            "year": 2026,
            "timezone": "Europe/Brussels",
            "model_tag": "demo/x",
            "model_year": "demo/x",
            "model_story": "demo/x",
        },
    )
    _upload(client, exports)
    assert client.patch("/api/settings", json={"mode": "nope"}).status_code == 422

    # Goals set first, then the fun set from the same analysis (story stage only).
    client.post("/api/pipeline/run", json={})
    _wait(client)
    goals = client.get("/api/sets/2026").json()
    client.patch("/api/settings", json={"mode": "fun"})
    assert client.post("/api/pipeline/run", json={"from_stage": "story"}).status_code == 200
    s = _wait(client)
    story = next(r for r in s["runs"] if r["stage"] == "story")
    assert story["status"] == "done" and story["mode"] == "fun", story

    fun = client.get("/api/sets/2026", params={"mode": "fun"}).json()
    types = [c["type"] for c in fun]
    for t in (
        "big_numbers",
        "top_topics",
        "clock",
        "superlatives",
        "archetype",
        "prediction",
        "topic_river",
        "rabbit_hole",
        "learning_curve",
        "your_verbs",
        "tone_shift",
        "asked_twice",
        "places",
        "year_as_book",
        "playlist",
        "question_for_next_year",
    ):
        assert t in types, types
    assert "swearing" not in types and "health" not in types  # both off by default
    river = next(c for c in fun if c["type"] == "topic_river")
    assert river["art"]["layout"] == "river" and len(river["art"]["streams"]) >= 3
    assert types[-2:] == ["cover", "prediction"]
    assert all(c["mode"] == "fun" for c in fun)
    # The goals set is untouched.
    assert [c["id"] for c in client.get("/api/sets/2026").json()] == [c["id"] for c in goals]

    big = next(c for c in fun if c["type"] == "big_numbers")
    assert big["back"]["facts"]["words_typed"] > 0
    top = next(c for c in fun if c["type"] == "top_topics")
    assert 1 <= len(top["back"]["items"]) <= 5

    # Off-category topics are never named, and their conversations are never quoted.
    blob = str([c["back"] for c in fun]).lower()
    assert "rest and balance" not in blob and "career growth" not in blob
    assert "exhausted" not in blob and "salary" not in blob

    shelf = client.get("/api/sets").json()
    assert {(e["year"], e["mode"], e["version"]) for e in shelf} == {
        (2026, "goals", 1),
        (2026, "fun", 1),
    }

    # Running again keeps the first fun set and adds version 2.
    client.post("/api/pipeline/run", json={"from_stage": "story"})
    _wait(client)
    shelf = client.get("/api/sets").json()
    funs = [e for e in shelf if e["mode"] == "fun"]
    assert [(e["version"], e["latest"]) for e in funs] == [(2, True), (1, False)]
    assert funs[0]["model"] == "demo/x"
    latest = client.get("/api/sets/2026", params={"mode": "fun"}).json()
    assert latest[0]["version"] == 2 and "V2" in latest[0]["back"]["label"]
    assert latest[-2]["back"]["set"]["version"] == 2
    v1 = client.get("/api/sets/2026", params={"mode": "fun", "version": 1}).json()
    assert [c["id"] for c in v1] == [c["id"] for c in fun]
    r = client.delete("/api/sets/2026", params={"mode": "fun", "version": 1})
    assert r.status_code == 200
    assert {e["version"] for e in client.get("/api/sets").json() if e["mode"] == "fun"} == {2}


def test_fun_helpers():
    from app.pipeline import fun

    assert fun.question_style(["How do I sort a list?", "Write me a haiku", "why is it red"]) == {
        "how": 1,
        "make": 1,
        "why": 1,
    }
    groups = {
        "rust": [
            (1, "How do I fix the borrow checker error in my loop?"),
            (2, "how to fix borrow checker error inside a loop?"),
            (3, "Fix borrow checker error in loop please?"),
            (4, "What is a lifetime?"),
        ]
    }
    r = fun.most_rephrased(groups)
    assert r and r["times"] == 3
    assert fun.STILL_BROKEN.search("it still doesn't work")
    assert fun.STILL_BROKEN.search("ça marche toujours pas")
    assert not fun.STILL_BROKEN.search("this works great")
    assert fun.top_words(["sourdough sourdough starter", "sourdough"], 1) == [("sourdough", 3)]


def test_fun_tone_toggles(client, exports):
    client.patch(
        "/api/settings",
        json={"year": 2026, "model_tag": "demo/x", "model_year": "demo/x", "model_story": "demo/x"},
    )
    assert client.patch("/api/settings", json={"fun_tone": {"nope": True}}).status_code == 422
    s = client.patch(
        "/api/settings", json={"mode": "fun", "fun_tone": {"spicy": True, "swearing": True}}
    ).json()
    assert s["fun_tone"] == {"spicy": True, "swearing": True}
    s = client.patch("/api/settings", json={"fun_tone": {"spicy": False}}).json()
    assert s["fun_tone"] == {"spicy": False, "swearing": True}
    _upload(client, exports)
    client.post("/api/pipeline/run", json={})
    _wait(client)
    types = [c["type"] for c in client.get("/api/sets/2026", params={"mode": "fun"}).json()]
    assert "swearing" in types


def test_fun_stats_helpers():
    from app.pipeline import fun_stats as fs

    assert fs.language_of("Comment est-ce que je peux faire ça avec Docker ?") == "French"
    assert fs.language_of("How do I do this with the router?") == "English"
    assert fs.is_mixed("Comment je fais pour fix the bug with the router, c'est chiant")
    t = fs.typos(["I restarted the router"] * 40 + ["the rotuer is down"])
    assert t["typo_of_the_year"]["meant"] == "router"
    assert fs.emoji_stats(["nice 🔥🔥", "ok 😅"])["total"] == 3
    assert fs.leading_verbs(["Fix this", "can you explain it", "fix that"])[0] == {
        "verb": "fix",
        "times": 2,
    }
    assert fs.delegation(["Write me a poem", "Why is the sky blue"])["teach_me"] == 1
    assert fs.caps_and_bangs(["WHY IS THIS BROKEN", "ok!!!"])["longest_bang_run"] == 3


def test_remove_duplicate_import_keeps_data(client, exports):
    client.patch("/api/settings", json={"year": 2026})
    _upload(client, exports)
    before = client.get("/api/health").json()["conversations"]
    _upload(client, exports)  # same files again: the newer imports now hold the conversations
    imports = client.get("/api/imports").json()["imports"]
    assert all(b["duplicate"] for b in imports)
    newest = imports[0]
    assert newest["held"]["conversations"] > 0
    r = client.delete(f"/api/imports/{newest['id']}")
    assert r.status_code == 200, r.text
    assert r.json()["kept"] > 0 and r.json()["deleted_conversations"] == 0
    assert client.get("/api/health").json()["conversations"] == before
    left = client.get("/api/imports").json()["imports"]
    assert len(left) == len(imports) - 1
    assert sum(b["held"]["conversations"] for b in left) == before


def test_remove_import_deletes_its_data(client, exports):
    client.patch("/api/settings", json={"year": 2026})
    _upload(client, exports)
    client.post("/api/pipeline/run", json={})
    _wait(client)
    imports = client.get("/api/imports").json()["imports"]
    for b in imports:
        r = client.delete(f"/api/imports/{b['id']}")
        assert r.status_code == 200, r.text
    assert client.get("/api/health").json()["conversations"] == 0
    assert client.get("/api/imports").json()["imports"] == []
    assert client.delete("/api/imports/9999").status_code == 404
