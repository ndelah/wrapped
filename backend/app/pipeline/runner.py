"""Runs pipeline stages as one background job in the app's process, with progress and cost."""

from __future__ import annotations

import asyncio
import logging
from datetime import UTC, datetime

from sqlmodel import Session, select

from app import llm
from app.db import get_engine
from app.models import Run, Thread
from app.pipeline import fun, story, tag, yearmodel
from app.services import compute_stats, get_settings

log = logging.getLogger("wrapped.pipeline")

STAGES = ["tag", "year", "story"]
MODULES = {"tag": tag, "year": yearmodel, "story": story}
MODEL_FIELD = {"tag": "model_tag", "year": "model_year", "story": "model_story"}

_task: asyncio.Task | None = None


def is_running() -> bool:
    return _task is not None and not _task.done()


def start(from_stage: str = "tag") -> None:
    global _task
    if is_running():
        raise RuntimeError("A run is already in progress.")
    if from_stage not in STAGES:
        raise ValueError(f"Unknown stage {from_stage!r}.")
    _task = asyncio.create_task(_run(STAGES[STAGES.index(from_stage) :]))


def cancel() -> bool:
    if is_running():
        _task.cancel()
        return True
    return False


async def _run(stages: list[str]) -> None:
    with Session(get_engine()) as session:
        compute_stats(session)
        for stage in stages:
            settings = get_settings(session)
            model = getattr(settings, MODEL_FIELD[stage])
            mode = settings.mode if stage == "story" else None
            run = Run(stage=stage, model=model, mode=mode)
            session.add(run)
            session.commit()
            session.refresh(run)
            usage = llm.Usage()
            last_write = 0.0

            async def progress(
                done: int, total: int, run: Run = run, usage: llm.Usage = usage
            ) -> None:
                nonlocal last_write
                run.done, run.total = done, total
                now = asyncio.get_running_loop().time()
                if now - last_write > 0.5 or done == total:
                    last_write = now
                    run.tokens_in, run.tokens_out = usage.tokens_in, usage.tokens_out
                    run.cost = usage.cost if usage.cost_known else None
                    session.add(run)
                    session.commit()

            try:
                module = fun if mode == "fun" else MODULES[stage]
                result = await module.run(session, usage, progress)
                run.status = "done"
                run.details = result.pop("_details", None)
                run.message = ", ".join(f"{v} {k}" for k, v in result.items())
            except asyncio.CancelledError:
                session.rollback()
                run.status = "cancelled"
                _finish(session, run, usage)
                raise
            except Exception as exc:
                log.exception("stage %s failed", stage)
                session.rollback()
                run.status = "failed"
                run.message = f"{type(exc).__name__}: {exc}"[:1000]
                details = dict(getattr(exc, "details", None) or {})
                details.setdefault("error_type", type(exc).__name__)
                details.setdefault("error", str(exc)[:4000])
                run.details = details
                _finish(session, run, usage)
                return
            _finish(session, run, usage)
            if stage == "year" and not session.exec(select(Thread)).first():
                run.message = "No storylines found; nothing to write cards about yet."
                session.add(run)
                session.commit()
                return


def _finish(session: Session, run: Run, usage: llm.Usage) -> None:
    run.finished = datetime.now(UTC)
    run.tokens_in, run.tokens_out = usage.tokens_in, usage.tokens_out
    run.cost = usage.cost if usage.cost_known else None
    session.add(run)
    session.commit()


def status(session: Session) -> dict:
    runs = session.exec(select(Run).order_by(Run.id.desc()).limit(12)).all()
    return {"running": is_running(), "runs": [r.model_dump() for r in runs]}


# --- Cost estimate -----------------------------------------------------------------

# Rough per-call token budgets beyond the chunk text itself.
TAG_OVERHEAD_IN, TAG_OUT = 700, 350
THREADS_GUESS, THREAD_IN, THREAD_OUT = 30, 2500, 300
CARDS, CARD_IN, CARD_OUT, CHECK_IN, CHECK_OUT = 16, 1500, 400, 900, 150
FUN_CARDS, FUN_EXTRA_IN, FUN_EXTRA_OUT = 58, 22000, 5000


def estimate(session: Session) -> dict:
    settings = get_settings(session)
    stats = compute_stats(session)
    planned = tag.plan_chunks(session)
    from app.models import TagCache

    cached = {
        c.content_hash
        for c in session.exec(select(TagCache).where(TagCache.model == settings.model_tag)).all()
    }
    new = [p for p in planned if p.content_hash not in cached]
    tag_in = sum(p.tokens for p in new) + TAG_OVERHEAD_IN * len(new)
    tag_out = TAG_OUT * len(new)
    fun = settings.mode == "fun"
    # The fun set has about 58 cards plus four picking calls (questions, life, story, archetype).
    cards = FUN_CARDS if fun else CARDS
    extra_in, extra_out = (FUN_EXTRA_IN, FUN_EXTRA_OUT) if fun else (0, 0)
    stages = {
        "tag": (settings.model_tag, tag_in, tag_out),
        "year": (
            settings.model_year,
            THREADS_GUESS * (THREAD_IN + 250) + 4000 + 3000,  # + memory and project notes
            THREADS_GUESS * THREAD_OUT + 2000,
        ),
        "story": (
            settings.model_story,
            cards * CARD_IN + extra_in,
            cards * CARD_OUT + extra_out,
        ),
        "check": (settings.model_tag, cards * CHECK_IN, cards * CHECK_OUT),
    }
    rows = []
    total: float | None = 0.0
    for name, (model, tin, tout) in stages.items():
        price = llm.price_per_token(model)
        cost = None if price is None else tin * price[0] + tout * price[1]
        if cost is None:
            total = None
        elif total is not None:
            total += cost
        rows.append(
            {"stage": name, "model": model, "tokens_in": tin, "tokens_out": tout, "cost": cost}
        )
    return {
        "window": stats["window"],
        "conversations": stats["conversations"],
        "chunks": len(planned),
        "cached_chunks": len(planned) - len(new),
        "tokens": sum(p.tokens for p in planned),
        "stages": rows,
        "total_cost": total,
    }
