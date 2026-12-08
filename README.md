# Wrapped

A self-hosted, Spotify Wrapped-style recap of a year of your AI conversations, as a numbered
trading card set with generative art. Runs as one Docker container on your own machine, with your
own API key or a local model. Your data never leaves the box except for calls to the model
provider you choose.

**Status:** Phase 1 (skeleton). The app starts, stores settings in SQLite and can test a model
connection. Import, pipeline and cards come in the next phases.

## Run it

```sh
cp .env.example .env        # add ANTHROPIC_API_KEY and/or OPENAI_API_KEY
docker compose up --build
```

Open http://localhost:8000. Data lives in the `wrapped-data` Docker volume; remove the volume to
wipe everything (`docker compose down -v`).

For a local model, run Ollama on the host and use model names like `ollama/qwen2.5:14b`. The
compose file points `OLLAMA_API_BASE` at the host by default.

## Develop

```sh
# API on :8000
cd backend && uv sync && uv run uvicorn app.main:app --reload

# UI on :5173 (proxies /api to :8000)
cd frontend && npm install && npm run dev

# Checks
cd backend && uv run pytest && uv run ruff check .
cd frontend && npm run lint && npm run build
```

## Layout

- `backend/` FastAPI, SQLModel (SQLite) and LiteLLM. `app/models.py` holds every table in the plan.
- `frontend/` Vite, React and TypeScript. `src/art/` holds the seeded generative art.
- `Dockerfile` multi-stage build: React build, Python deps, slim runtime serving both on one port.

## Phases

1. Docker skeleton (done)
2. Import Claude and ChatGPT exports, plain stats, first real card (Rhythm)
3. Chunk and tag
4. Year model
5. Story, cards and art, preview and export
