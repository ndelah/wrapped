"""Model access through LiteLLM. Every pipeline stage calls models only through here."""

from typing import Any

import litellm

from app.config import get_provider_env

litellm.telemetry = False
litellm.drop_params = True


def provider_status() -> dict[str, dict[str, Any]]:
    env = get_provider_env()
    return {
        "anthropic": {"configured": bool(env.anthropic_api_key)},
        "openai": {"configured": bool(env.openai_api_key)},
        "ollama": {"configured": bool(env.ollama_api_base), "base": env.ollama_api_base},
    }


async def complete(model: str, messages: list[dict[str, str]], **kwargs: Any) -> Any:
    env = get_provider_env()
    if model.startswith("ollama") and env.ollama_api_base and "api_base" not in kwargs:
        kwargs["api_base"] = env.ollama_api_base
    return await litellm.acompletion(model=model, messages=messages, **kwargs)


async def ping(model: str) -> dict[str, Any]:
    """Send a tiny request to check that a model is reachable with the configured key."""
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
