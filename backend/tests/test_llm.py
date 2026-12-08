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
