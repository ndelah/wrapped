"""Model access through LiteLLM. Every pipeline stage calls models only through here.

Model strings are LiteLLM names ("anthropic/claude-haiku-5-5", "openai/gpt-5-mini",
"ollama/qwen2.5:14b"). The special prefix "demo/" runs an offline stand-in that returns
plausible JSON, so the whole app can be tried with synthetic data and no key.
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
from dataclasses import dataclass, field
from typing import Any

import litellm

from app.config import get_provider_env

litellm.telemetry = False
litellm.drop_params = True
litellm.suppress_debug_info = True

log = logging.getLogger("wrapped.llm")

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
    """A model reply could not be used. `details` says exactly what came back and why."""

    def __init__(self, message: str, details: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.details: dict[str, Any] = details or {}


_DECODER = json.JSONDecoder()


def _json_candidates(text: str) -> list[str]:
    """Texts worth parsing: the raw reply, then the inside of each code fence."""
    out = [text]
    out += [m.group(1).strip() for m in re.finditer(r"```(?:json)?\s*(.*?)```", text, re.DOTALL)]
    return out


def _repair_truncated(text: str) -> Any:
    """Best effort for a reply cut off mid-JSON: drop the unfinished tail, close brackets.

    Walks back from the end to the last point where a value was complete (after a
    closing bracket or a complete string followed by , ] or }), then closes every open
    bracket. Returns None if nothing usable remains.
    """
    start = min((i for i in (text.find("{"), text.find("[")) if i >= 0), default=-1)
    if start < 0:
        return None
    body = text[start:]
    stack: list[str] = []
    in_str = esc = False
    # Positions after which the prefix is a complete value list, with the stack at that point.
    cuts: list[tuple[int, list[str]]] = []
    for i, ch in enumerate(body):
        if in_str:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
            continue
        if ch == '"':
            in_str = True
        elif ch in "{[":
            stack.append("}" if ch == "{" else "]")
        elif ch in "}]":
            if not stack:
                break
            stack.pop()
            cuts.append((i + 1, list(stack)))
            if not stack:
                break
        elif ch == ",":
            cuts.append((i, list(stack)))
    for pos, open_stack in reversed(cuts):
        candidate = body[:pos].rstrip().rstrip(",") + "".join(reversed(open_stack))
        try:
            return json.loads(candidate)
        except json.JSONDecodeError:
            continue
    return None


def extract_json(text: str, allow_partial: bool = False) -> Any:
    """Find the JSON value in a model reply.

    Handles prose around the JSON, code fences, and backticks inside JSON strings (a quote
    of code). With allow_partial, a reply cut off mid-JSON is repaired by dropping the
    unfinished tail.
    """
    text = (text or "").strip()
    if not text:
        raise ModelOutputError("The model reply was empty.")
    first_error: json.JSONDecodeError | None = None
    for cand in _json_candidates(text):
        try:
            return json.loads(cand)
        except json.JSONDecodeError as exc:
            first_error = first_error or exc
        # The outermost value starts at the first bracket, or at the first object with a
        # key if prose before it has a stray bracket. Never try inner brackets: on a
        # cut-off reply they would return one nested item instead of the whole object.
        starts = {m.start() for m in (re.search(r"[{\[]", cand), re.search(r'\{\s*"', cand)) if m}
        for pos in sorted(starts):
            try:
                value, _ = _DECODER.raw_decode(cand, pos)
            except json.JSONDecodeError:
                continue
            if isinstance(value, (dict, list)):
                return value
    if allow_partial:
        repaired = _repair_truncated(text)
        if isinstance(repaired, dict):
            repaired["_partial"] = True
            return repaired
    if "{" not in text and "[" not in text:
        raise ModelOutputError("No JSON found in the model reply.")
    where = f" ({first_error.msg} at line {first_error.lineno}, column {first_error.colno})"
    raise ModelOutputError(
        "The model reply was not valid JSON" + (where if first_error else "") + "."
    )


def _excerpt(text: str, head: int = 1500, tail: int = 800) -> str:
    if len(text) <= head + tail + 50:
        return text
    return f"{text[:head]}\n\n[... {len(text) - head - tail} characters cut ...]\n\n{text[-tail:]}"


async def complete_json(
    model: str,
    task: str,
    system: str,
    payload: dict[str, Any],
    usage: Usage | None = None,
    max_tokens: int = 2000,
    retries: int = 2,
    allow_partial: bool = False,
) -> dict[str, Any]:
    """Ask for a JSON object. Retries on malformed output, feeding the error back.

    A reply cut off by the token limit is retried with a doubled limit. With allow_partial,
    a reply that is still cut off on the last attempt is repaired (unfinished tail dropped)
    instead of failing. On failure the ModelOutputError carries every attempt's details.
    """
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
    attempts: list[dict[str, Any]] = []
    last_error: Exception | None = None
    last_content = ""
    for attempt in range(retries + 1):
        kwargs: dict[str, Any] = {"max_tokens": max_tokens, "timeout": 180}
        if not model.startswith("anthropic/"):
            kwargs["response_format"] = {"type": "json_object"}
        try:
            resp = await complete(model, messages, **kwargs)
        except (litellm.RateLimitError, litellm.APIConnectionError, litellm.Timeout) as exc:
            last_error = exc
            attempts.append({"attempt": attempt + 1, "error": f"{type(exc).__name__}: {exc}"[:500]})
            await asyncio.sleep(2 ** (attempt + 1))
            continue
        u = getattr(resp, "usage", None)
        if usage and u:
            await usage.add(model, u.prompt_tokens or 0, u.completion_tokens or 0)
        choice = resp.choices[0]
        content = choice.message.content or ""
        finish = getattr(choice, "finish_reason", None)
        truncated = finish in ("length", "max_tokens")
        last_content = content
        final = attempt == retries
        try:
            data = extract_json(content, allow_partial=allow_partial and (final or not truncated))
            if isinstance(data, dict):
                if data.pop("_partial", False):
                    log.warning("%s: used a repaired, cut-off reply from %s", task, model)
                return data
            raise ModelOutputError("Expected a JSON object, got a list.")
        except ModelOutputError as exc:
            msg = str(exc)
            if truncated:
                msg = (
                    f"The reply was cut off at the {max_tokens}-token limit before the JSON "
                    f"was complete. {msg}"
                )
            last_error = ModelOutputError(msg)
            attempts.append(
                {
                    "attempt": attempt + 1,
                    "error": msg,
                    "finish_reason": finish,
                    "max_tokens": max_tokens,
                    "tokens_out": getattr(u, "completion_tokens", None),
                    "reply_chars": len(content),
                }
            )
            log.warning("%s: unusable reply from %s (%s). Reply:\n%s", task, model, msg, content)
            if truncated:
                max_tokens = min(max_tokens * 2, 16000)
                continue  # same request, more room
            messages = messages[:2] + [
                {"role": "assistant", "content": content[:4000]},
                {"role": "user", "content": f"{exc} Reply again with only the JSON object."},
            ]
    raise ModelOutputError(
        f"{task}: {last_error}",
        {
            "task": task,
            "model": model,
            "error": str(last_error),
            "attempts": attempts,
            "last_reply": _excerpt(last_content),
        },
    )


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
