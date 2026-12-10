import asyncio
from types import SimpleNamespace

from app import llm


def _resp(content):
    return SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content=content))],
        usage=SimpleNamespace(prompt_tokens=100, completion_tokens=20),
    )


def test_extract_json_variants():
    assert llm.extract_json('{"a": 1}') == {"a": 1}
    assert llm.extract_json('Sure!\n```json\n{"a": 2}\n```') == {"a": 2}
    assert llm.extract_json('Here: {"a": 3} hope that helps') == {"a": 3}


def test_complete_json_retries_on_bad_output(monkeypatch):
    replies = iter(["not json at all", '{"ok": true}'])
    calls = []

    async def fake_complete(model, messages, **kw):
        calls.append(messages)
        return _resp(next(replies))

    monkeypatch.setattr(llm, "complete", fake_complete)
    usage = llm.Usage()
    out = asyncio.run(llm.complete_json("openai/gpt-5-mini", "t", "sys", {"x": 1}, usage))
    assert out == {"ok": True}
    assert len(calls) == 2 and "JSON" in calls[1][-1]["content"]
    assert usage.tokens_in == 200 and usage.calls == 2 and usage.cost > 0


def test_price_lookup():
    assert llm.price_per_token("ollama/qwen2.5:14b") == (0.0, 0.0)
    assert llm.price_per_token("anthropic/claude-haiku-5-5") is not None
    assert llm.price_per_token("someprovider/unknown-model-xyz") is None


def _resp_fin(content, finish="stop"):
    r = _resp(content)
    r.choices[0].finish_reason = finish
    return r


def test_extract_json_backticks_inside_strings():
    reply = '{"items": [{"label": "fix it", "quote": "why does ```rust fn main``` fail"}]}'
    assert llm.extract_json(reply)["items"][0]["label"] == "fix it"
    fenced = "Here you go:\n```json\n" + reply + "\n```"
    assert llm.extract_json(fenced)["items"][0]["label"] == "fix it"


def test_extract_json_truncated_never_returns_inner_item():
    cut = '{"items": [{"kind": "goal", "label": "a"}, {"kind": "skill", "label": "b"}, {"kind": "to'
    try:
        llm.extract_json(cut)
        raise AssertionError("should fail")
    except llm.ModelOutputError as exc:
        assert "not valid JSON" in str(exc) and "line 1" in str(exc)
    repaired = llm.extract_json(cut, allow_partial=True)
    assert [i["label"] for i in repaired["items"]] == ["a", "b"]


def test_truncated_reply_retries_with_more_tokens(monkeypatch):
    cut = '{"items": [{"kind": "goal", "label": "a"}, {"kind": "sk'
    replies = iter([_resp_fin(cut, "length"), _resp_fin('{"items": []}')])
    limits = []

    async def fake_complete(model, messages, **kw):
        limits.append(kw["max_tokens"])
        return next(replies)

    monkeypatch.setattr(llm, "complete", fake_complete)
    out = asyncio.run(
        llm.complete_json("anthropic/claude-haiku-5-5", "tag", "s", {}, max_tokens=1000)
    )
    assert out == {"items": []} and limits == [1000, 2000]


def test_failure_carries_details(monkeypatch):
    async def fake_complete(model, messages, **kw):
        return _resp_fin("I cannot help with that {oops", "stop")

    monkeypatch.setattr(llm, "complete", fake_complete)
    try:
        asyncio.run(llm.complete_json("anthropic/claude-haiku-5-5", "tag", "s", {}, retries=1))
        raise AssertionError("should fail")
    except llm.ModelOutputError as exc:
        d = exc.details
        assert d["model"] == "anthropic/claude-haiku-5-5" and len(d["attempts"]) == 2
        assert "I cannot help" in d["last_reply"] and d["attempts"][0]["finish_reason"] == "stop"
