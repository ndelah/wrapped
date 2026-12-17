"""Import, demo data, pipeline control and the year model."""

from __future__ import annotations

import shutil
import tempfile
from typing import Annotated

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from pydantic import BaseModel
from sqlmodel import Session, SQLModel, select

from app.db import get_engine, get_session
from app.importers import ImportFormatError, SkippedExport
from app.models import ImportBatch, Settings, Thread
from app.pipeline import runner
from app.services import (
    batch_holdings,
    compute_stats,
    get_settings,
    import_export,
    read_stats,
    remove_import,
    years_available,
)

router = APIRouter(prefix="/api")
SessionDep = Annotated[Session, Depends(get_session)]


@router.post("/imports")
def upload(session: SessionDep, files: Annotated[list[UploadFile], File()]) -> dict:
    """Import each zip on its own, so one unrecognised file does not block the rest.

    Fails with 422 only when no file could be used at all.
    """
    results, skipped, errors = [], [], []
    for f in files:
        name = f.filename or "export.zip"
        with tempfile.NamedTemporaryFile(suffix=".zip") as tmp:
            shutil.copyfileobj(f.file, tmp)
            tmp.flush()
            try:
                batch = import_export(session, tmp.name, name)
            except SkippedExport as exc:
                session.rollback()
                skipped.append({"file": name, "reason": str(exc)})
                continue
            except ImportFormatError as exc:
                session.rollback()
                errors.append({"file": name, "error": str(exc)})
                continue
        results.append(batch.model_dump())
    if errors and not results:
        raise HTTPException(422, "; ".join(f"{e['file']}: {e['error']}" for e in errors))
    stats = compute_stats(session)
    return {"imports": results, "skipped": skipped, "errors": errors, "stats": stats}


@router.get("/imports")
def list_imports(session: SessionDep) -> dict:
    batches = session.exec(select(ImportBatch).order_by(ImportBatch.id.desc())).all()
    settings = get_settings(session)
    held = batch_holdings(session)
    dupes: dict[tuple[str, str], int] = {}
    for b in batches:
        dupes[(b.source, b.file_name)] = dupes.get((b.source, b.file_name), 0) + 1
    return {
        "imports": [
            b.model_dump()
            | {
                "held": held.get(b.id, {"conversations": 0, "notes": 0}),
                "duplicate": dupes[(b.source, b.file_name)] > 1,
            }
            for b in batches
        ],
        "years": years_available(session, settings),
    }


@router.delete("/imports/{batch_id}")
def delete_import(batch_id: int, session: SessionDep) -> dict:
    """Remove one import. A duplicate hands its data to the other copy; otherwise it is deleted."""
    if runner.is_running():
        raise HTTPException(409, "Stop the current run first.")
    try:
        result = remove_import(session, batch_id)
    except KeyError as exc:
        raise HTTPException(404, "No such import.") from exc
    return result | {"stats": compute_stats(session)}


@router.post("/demo")
def load_demo(session: SessionDep) -> dict:
    """Import synthetic Claude and ChatGPT exports and switch every stage to the demo model."""
    from app.fixtures.synthetic import build_exports

    settings = get_settings(session)
    with tempfile.TemporaryDirectory() as d:
        from pathlib import Path

        from app.services import window_for

        year = window_for(settings).label
        from app.fixtures.synthetic import build_claude_context

        for path in (*build_exports(Path(d), year), *build_claude_context(Path(d))):
            import_export(session, str(path), f"demo-{path.name}")
    settings.model_tag = settings.model_year = settings.model_story = "demo/offline"
    session.add(settings)
    session.commit()
    return {"stats": compute_stats(session)}


@router.delete("/data")
def wipe(session: SessionDep) -> dict:
    """Delete everything except settings."""
    if runner.is_running():
        raise HTTPException(409, "Stop the current run first.")
    session.close()
    engine = get_engine()
    keep = {Settings.__tablename__}
    with engine.begin() as conn:
        for table in reversed(SQLModel.metadata.sorted_tables):
            if table.name not in keep:
                conn.execute(table.delete())
    return {"ok": True}


@router.get("/stats")
def stats(session: SessionDep) -> dict:
    return read_stats(session) or compute_stats(session)


@router.post("/pipeline/estimate")
def estimate(session: SessionDep) -> dict:
    return runner.estimate(session)


class RunRequest(BaseModel):
    from_stage: str = "tag"


@router.post("/pipeline/run")
async def run(req: RunRequest) -> dict:
    try:
        runner.start(req.from_stage)
    except (RuntimeError, ValueError) as exc:
        raise HTTPException(409, str(exc)) from exc
    return {"started": True}


@router.post("/pipeline/cancel")
async def cancel() -> dict:
    return {"cancelled": runner.cancel()}


@router.get("/pipeline/status")
def status(session: SessionDep) -> dict:
    return runner.status(session)


@router.get("/threads")
def threads(session: SessionDep) -> list[dict]:
    from app.pipeline.story import allowed

    settings = get_settings(session)
    return [
        t.model_dump() | {"named": allowed(t, settings)}
        for t in session.exec(select(Thread).order_by(Thread.active_days.desc())).all()
    ]
