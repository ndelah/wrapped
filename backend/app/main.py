from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app import __version__
from app.api import cards, data, system
from app.config import get_config
from app.db import init_db


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    yield


def create_app() -> FastAPI:
    app = FastAPI(title="Wrapped", version=__version__, lifespan=lifespan)
    app.include_router(system.router)
    app.include_router(data.router)
    app.include_router(cards.router)

    static_dir = get_config().static_dir
    if static_dir and Path(static_dir).is_dir():
        static_dir = Path(static_dir).resolve()
        if (static_dir / "assets").is_dir():
            app.mount("/assets", StaticFiles(directory=static_dir / "assets"), name="assets")

        @app.get("/{path:path}", include_in_schema=False)
        def spa(path: str) -> FileResponse:
            if path.startswith("api/"):
                raise HTTPException(404)
            candidate = (static_dir / path).resolve()
            if path and candidate.is_file() and candidate.is_relative_to(static_dir):
                return FileResponse(candidate)
            # index.html names the hashed asset files of the current build: never cache it,
            # so a rebuilt image is picked up on the next load.
            return FileResponse(static_dir / "index.html", headers={"Cache-Control": "no-cache"})

    return app


app = create_app()
