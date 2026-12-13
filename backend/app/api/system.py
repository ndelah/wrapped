from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlmodel import Session, func, select

from app import __version__, llm
from app.db import get_session
from app.models import MODES, SENSITIVE_CATEGORIES, Conversation, Settings

router = APIRouter(prefix="/api")
SessionDep = Annotated[Session, Depends(get_session)]


@router.get("/health")
def health(session: SessionDep) -> dict:
    conversations = session.exec(select(func.count()).select_from(Conversation)).one()
    return {"status": "ok", "version": __version__, "conversations": conversations}


@router.get("/providers")
def providers() -> dict:
    return llm.provider_status()


class PingRequest(BaseModel):
    model: str


@router.post("/providers/test")
async def test_provider(req: PingRequest) -> dict:
    return await llm.ping(req.model)


class SettingsUpdate(BaseModel):
    model_tag: str | None = None
    model_year: str | None = None
    model_story: str | None = None
    year_window: str | None = None
    year: int | None = None
    sensitivity: dict[str, bool] | None = None
    timezone: str | None = None
    mode: str | None = None
    fun_tone: dict[str, bool] | None = None


@router.get("/settings")
def read_settings(session: SessionDep) -> Settings:
    return session.get(Settings, 1)


@router.patch("/settings")
def update_settings(update: SettingsUpdate, session: SessionDep) -> Settings:
    settings = session.get(Settings, 1)
    data = update.model_dump(exclude_unset=True)
    if "year_window" in data and data["year_window"] not in ("calendar", "last_12_months"):
        raise HTTPException(422, "year_window must be 'calendar' or 'last_12_months'")
    if "mode" in data and data["mode"] not in MODES:
        raise HTTPException(422, f"mode must be one of {list(MODES)}")
    if "fun_tone" in data:
        unknown = set(data["fun_tone"]) - {"spicy", "absurd", "swearing"}
        if unknown:
            raise HTTPException(422, f"unknown fun_tone toggles: {sorted(unknown)}")
        data["fun_tone"] = {**(settings.fun_tone or {}), **data["fun_tone"]}
    if "timezone" in data:
        from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

        try:
            ZoneInfo(data["timezone"])
        except (ZoneInfoNotFoundError, ValueError) as exc:
            raise HTTPException(422, "unknown timezone") from exc
    if "sensitivity" in data:
        unknown = set(data["sensitivity"]) - set(SENSITIVE_CATEGORIES)
        if unknown:
            raise HTTPException(422, f"unknown sensitivity categories: {sorted(unknown)}")
        data["sensitivity"] = {**settings.sensitivity, **data["sensitivity"]}
    for key, value in data.items():
        setattr(settings, key, value)
    session.add(settings)
    session.commit()
    session.refresh(settings)
    return settings
