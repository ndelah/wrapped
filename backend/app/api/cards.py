"""The card sets: shelf, preview edits, sources, and print PDF export."""

from __future__ import annotations

from datetime import UTC
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel
from sqlmodel import Session, delete, func, select

from app.db import get_session
from app.models import Card, Chunk, Conversation, Tag, Thread, ThreadEvidence
from app.services import get_settings, tz_of

router = APIRouter(prefix="/api")
SessionDep = Annotated[Session, Depends(get_session)]


@router.get("/sets")
def shelf(session: SessionDep) -> list[dict]:
    """Every set ever made, newest year first, then goals before fun, newest version first."""
    rows = session.exec(
        select(Card.year, Card.mode, Card.version, func.count(), func.max(Card.created)).group_by(
            Card.year, Card.mode, Card.version
        )
    ).all()
    order = {"goals": 0, "fun": 1}
    latest: dict[tuple[int, str], int] = {}
    for year, mode, version, _, _ in rows:
        latest[(year, mode)] = max(version, latest.get((year, mode), 0))
    out = []
    for year, mode, version, count, created in sorted(
        rows, key=lambda r: (-r[0], order.get(r[1], 9), -r[2])
    ):
        cover = session.exec(
            select(Card).where(
                Card.year == year, Card.mode == mode, Card.version == version, Card.type == "cover"
            )
        ).first()
        out.append(
            {
                "year": year,
                "mode": mode,
                "version": version,
                "latest": version == latest[(year, mode)],
                "cards": count,
                "created": created,
                "model": ((cover.back.get("set") or {}).get("model") if cover else None),
                "cover": cover.model_dump() if cover else None,
            }
        )
    return out


def _version(session: Session, year: int, mode: str, version: int | None) -> int | None:
    if version is not None:
        return version
    return session.exec(
        select(func.max(Card.version)).where(Card.year == year, Card.mode == mode)
    ).one()


@router.get("/sets/{year}")
def card_set(
    year: int, session: SessionDep, mode: str = "goals", version: int | None = None
) -> list[Card]:
    """One set; the latest version unless a version is given."""
    v = _version(session, year, mode, version)
    cards = session.exec(
        select(Card)
        .where(Card.year == year, Card.mode == mode, Card.version == v)
        .order_by(Card.position)
    ).all()
    if not cards:
        raise HTTPException(404, f"No {mode} set for {year} yet.")
    return list(cards)


@router.delete("/sets/{year}")
def delete_set(year: int, mode: str, version: int, session: SessionDep) -> dict:
    """Remove one version of a set from the shelf. Other versions are kept."""
    n = session.exec(
        delete(Card).where(Card.year == year, Card.mode == mode, Card.version == version)
    ).rowcount
    session.commit()
    if not n:
        raise HTTPException(404, "No such set.")
    return {"deleted": n}


class CardUpdate(BaseModel):
    hidden: bool | None = None
    title: str | None = None
    line: str | None = None
    body: str | None = None
    hidden_claims: list[str] | None = None


@router.patch("/cards/{card_id}")
def update_card(card_id: int, update: CardUpdate, session: SessionDep) -> Card:
    card = session.get(Card, card_id)
    if not card:
        raise HTTPException(404)
    data = update.model_dump(exclude_unset=True)
    if "hidden" in data:
        card.hidden = data.pop("hidden")
    if "hidden_claims" in data:
        card.hidden_claims = data.pop("hidden_claims")
    if data:
        card.back = {**card.back, **{k: v[:900] for k, v in data.items()}}
        card.edited = True
    session.add(card)
    session.commit()
    session.refresh(card)
    return card


@router.post("/cards/{card_id}/reset")
def reset_card(card_id: int, session: SessionDep) -> Card:
    card = session.get(Card, card_id)
    if not card:
        raise HTTPException(404)
    card.back = dict(card.original)
    card.edited = False
    card.hidden = False
    card.hidden_claims = []
    session.add(card)
    session.commit()
    session.refresh(card)
    return card


@router.get("/cards/{card_id}/sources")
def sources(card_id: int, session: SessionDep) -> dict[str, Any]:
    """Why do you think this? The threads behind a card and the conversations behind them."""
    card = session.get(Card, card_id)
    if not card:
        raise HTTPException(404)
    tz = tz_of(get_settings(session))
    out = []
    for tid in card.sources:
        t = session.get(Thread, tid)
        if not t:
            continue
        rows = session.exec(
            select(Conversation, Tag)
            .join(ThreadEvidence, ThreadEvidence.conversation_id == Conversation.id)
            .join(Tag, Tag.id == ThreadEvidence.tag_id)
            .join(Chunk, Chunk.id == Tag.chunk_id)
            .where(ThreadEvidence.thread_id == tid)
            .order_by(Conversation.started)
        ).all()
        convs: dict[int, dict] = {}
        for c, tag in rows:
            entry = convs.setdefault(
                c.id,
                {
                    "id": c.id,
                    "source": c.source,
                    "title": c.title,
                    "date": c.started.replace(tzinfo=UTC).astimezone(tz).date().isoformat()
                    if c.started
                    else None,
                    "quotes": [],
                },
            )
            if tag.quote and tag.quote not in entry["quotes"] and len(entry["quotes"]) < 3:
                entry["quotes"].append(tag.quote)
        out.append(
            {
                "thread": {
                    k: getattr(t, k)
                    for k in (
                        "id",
                        "name",
                        "status_guess",
                        "confidence",
                        "summary",
                        "before",
                        "after",
                        "active_days",
                        "sensitivity",
                    )
                },
                "conversations": list(convs.values())[:40],
                "conversation_count": len(convs),
            }
        )
    return {"card": card.id, "threads": out}


class PdfCard(BaseModel):
    number: int
    front: str  # SVG markup
    back: str
    large: bool = False  # the cover prints bigger


class PdfRequest(BaseModel):
    year: int
    mode: str = "goals"
    version: int | None = None
    cards: list[PdfCard]


@router.post("/export/pdf")
def export_pdf(req: PdfRequest) -> Response:
    from app.printing import build_pdf

    if not req.cards:
        raise HTTPException(422, "No cards to export.")
    suffix = ("" if req.mode == "goals" else f"-{req.mode}") + (
        f"-v{req.version}" if req.version else ""
    )
    pdf = build_pdf([c.model_dump() for c in req.cards])
    return Response(
        pdf,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="wrapped-{req.year}{suffix}-print.pdf"'
        },
    )
