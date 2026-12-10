import asyncio

import pytest
from sqlmodel import Session, select

from app import llm


def _setup(exports):
    from app.db import get_engine
    from app.models import Settings
    from app.services import import_export

    session = Session(get_engine())
    for z in exports:
        import_export(session, str(z), z.name)
    s = session.exec(select(Settings)).first()
    s.year, s.model_tag = 2026, "anthropic/claude-haiku-5-5"
    session.add(s)
    session.commit()
    return session


def _fake(fail_every):
    calls = {"n": 0}

    async def fake(model, task, system, payload, usage=None, **kw):
        calls["n"] += 1
        if calls["n"] % fail_every == 0:
            raise llm.ModelOutputError(
                "tag: The model reply was not valid JSON.",
                {"model": model, "error": "not valid JSON", "last_reply": "{oops"},
            )
        return {"items": [{"kind": "topic", "label": "x", "theme": "y"}]}

    return fake


async def _noop(done, total):
    return None


def test_a_few_bad_replies_are_skipped(client, exports, monkeypatch):
    from app.pipeline import tag

    session = _setup(exports)
    total = len(tag.plan_chunks(session))
    monkeypatch.setattr(llm, "complete_json", _fake(fail_every=total))  # exactly one fails
    out = asyncio.run(tag.run(session, llm.Usage(), _noop))
    assert out["skipped"] == 1 and out["chunks"] == total
    f = out["_details"]["failures"][0]
    assert f["last_reply"] == "{oops" and f["conversation"] and f["date"]


def test_many_bad_replies_fail_with_details(client, exports, monkeypatch):
    from app.pipeline import tag

    session = _setup(exports)
    monkeypatch.setattr(llm, "complete_json", _fake(fail_every=2))
    with pytest.raises(llm.ModelOutputError) as e:
        asyncio.run(tag.run(session, llm.Usage(), _noop))
    assert e.value.details["failed_chunks"] >= 2 and e.value.details["failures"]
