"""Model access through LiteLLM. Every pipeline stage calls models only through here.

Model strings are LiteLLM names ("anthropic/claude-haiku-5-5", "openai/gpt-5-mini",
"ollama/qwen2.5:14b"). The special prefix "demo/" runs an offline stand-in that returns
plausible JSON, so the whole app can be tried with synthetic data and no key.
"""

from __future__ import annotations

import asyncio
import json
import re
from dataclasses import dataclass, field
from typing import Any

import litellm

from app.config import get_provider_env

litellm.telemetry = False
litellm.drop_params = True
litellm.suppress_debug_info = True

DEMO_PREFIX = "demo/"


def is_demo(model: str) -> bool:
    return model.startswith(DEMO_PREFIX)


def is_local(model: str) -> bool:
    return model.startswith(("ollama/", "ollama_chat/")) or is_demo(model)


def provider_status() -> dict[str, dict[str, Any]]:
    env = get_provider_env()
    return {
        "anthropic": {"configured": bool(env.anthropic_api_key)},
        "openai": {"configured": bool(env.openai_api_key)},
        "ollama": {"configured": bool(env.ollama_api_base), "base": env.ollama_api_base},
    }


def price_per_token(model: str) -> tuple[float, float] | None:
    """(input, output) USD per token, from LiteLLM's price table. None if unknown."""
    if is_local(model):
        return (0.0, 0.0)
    for key in (model, model.split("/", 1)[-1]):
        info = litellm.model_cost.get(key)
        if info and info.get("input_cost_per_token") is not None:
            return (info["input_cost_per_token"], info.get("output_cost_per_token") or 0.0)
    return None


@dataclass
class Usage:
    tokens_in: int = 0
    tokens_out: int = 0
    cost: float = 0.0
    cost_known: bool = True
    calls: int = 0
    lock: asyncio.Lock = field(default_factory=asyncio.Lock, repr=False)

    async def add(self, model: str, tin: int, tout: int) -> None:
        async with self.lock:
            self.tokens_in += tin
            self.tokens_out += tout
            self.calls += 1
            p = price_per_token(model)
            if p is None:
                self.cost_known = False
            else:
                self.cost += tin * p[0] + tout * p[1]


async def complete(model: str, messages: list[dict[str, str]], **kwargs: Any) -> Any:
    env = get_provider_env()
    if model.startswith("ollama") and env.ollama_api_base and "api_base" not in kwargs:
        kwargs["api_base"] = env.ollama_api_base
    return await litellm.acompletion(model=model, messages=messages, **kwargs)


class ModelOutputError(RuntimeError):
    pass


def extract_json(text: str) -> Any:
    text = text.strip()
    fence = re.search(r"```(?:json)?\s*(.*?)```", text, re.DOTALL)
    if fence:
        text = fence.group(1).strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass
    start = min((i for i in (text.find("{"), text.find("[")) if i >= 0), default=-1)
    if start < 0:
        raise ModelOutputError("No JSON found in the model reply.")
    for end in range(len(text), start, -1):
        if text[end - 1] in "}]":
            try:
                return json.loads(text[start:end])
            except json.JSONDecodeError:
                continue
    raise ModelOutputError("The model reply was not valid JSON.")


async def complete_json(
    model: str,
    task: str,
    system: str,
    payload: dict[str, Any],
    usage: Usage | None = None,
    max_tokens: int = 2000,
    retries: int = 2,
) -> dict[str, Any]:
    """Ask for a JSON object. Retries on malformed output, feeding the error back."""
    if is_demo(model):
        from app.pipeline import demo

        result = demo.respond(task, payload)
        if usage:
            await usage.add(model, len(json.dumps(payload)) // 4, len(json.dumps(result)) // 4)
        return result

    messages = [
        {"role": "system", "content": system + "\n\nReply with one JSON object and nothing else."},
        {"role": "user", "content": json.dumps(payload, ensure_ascii=False, default=str)},
    ]
    last_error: Exception | None = None
    for attempt in range(retries + 1):
        kwargs: dict[str, Any] = {"max_tokens": max_tokens, "timeout": 180}
        if not model.startswith("anthropic/"):
            kwargs["response_format"] = {"type": "json_object"}
        try:
            resp = await complete(model, messages, **kwargs)
        except (litellm.RateLimitError, litellm.APIConnectionError, litellm.Timeout) as exc:
            last_error = exc
            await asyncio.sleep(2 ** (attempt + 1))
            continue
        u = getattr(resp, "usage", None)
        if usage and u:
            await usage.add(model, u.prompt_tokens or 0, u.completion_tokens or 0)
        content = resp.choices[0].message.content or ""
        try:
            data = extract_json(content)
            if isinstance(data, dict):
                return data
            raise ModelOutputError("Expected a JSON object, got a list.")
        except ModelOutputError as exc:
            last_error = exc
            messages = messages[:2] + [
                {"role": "assistant", "content": content[:4000]},
                {"role": "user", "content": f"{exc} Reply again with only the JSON object."},
            ]
    raise ModelOutputError(f"{task}: {last_error}")


async def ping(model: str) -> dict[str, Any]:
    """Send a tiny request to check that a model is reachable with the configured key."""
    if is_demo(model):
        return {"ok": True, "model": model, "reply": "ready (offline demo model)"}
    try:
        resp = await complete(
            model,
            [{"role": "user", "content": "Reply with the single word: ready"}],
            max_tokens=10,
            timeout=30,
        )
    except Exception as exc:  # noqa: BLE001 - surface any provider error to the UI
        return {"ok": False, "model": model, "error": f"{type(exc).__name__}: {exc}"[:500]}
    usage = getattr(resp, "usage", None)
    return {
        "ok": True,
        "model": model,
        "reply": (resp.choices[0].message.content or "").strip()[:100],
        "tokens_in": getattr(usage, "prompt_tokens", None),
        "tokens_out": getattr(usage, "completion_tokens", None),
    }
