# Wrapped

A self-hosted, Spotify Wrapped-style recap of a year of your AI conversations, as a numbered
trading card set in the Solaris gradient club design (grainy glowing gradients; the earlier generative art stays available as an alternative). Runs as one Docker container on your own machine, with your
own API key or a local model. Your data never leaves the box except for calls to the model
provider you choose.

**Status:** v1 feature-complete on synthetic data. Import, the four-stage pipeline, the 15-card
set in the Solaris design (generative as an option), the reveal, the shelf, preview with edit/hide/sources, and 9:16 PNG and
print PDF exports all work. Not yet checked against real exports or real model output.

## Run it

```sh
cp .env.example .env        # add ANTHROPIC_API_KEY and/or OPENAI_API_KEY
docker compose up --build
```

Open http://localhost:8000. To try it without exports or a key, click **Try it with synthetic
demo data**, then **Make my cards**: the demo models run offline and cost nothing.

Data lives in the `wrapped-data` Docker volume; remove the volume to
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
- `frontend/` Vite, React and TypeScript. `src/art/` holds the card art: `solaris.ts` (main design) and `Art.tsx` (generative alternative).
- `Dockerfile` multi-stage build: React build, Python deps, slim runtime serving both on one port.

## How it works

1. **Import** (`app/importers`, `app/services.py`): parse each zip, upsert conversations, compute
   plain stats for the year window. Claude now exports several zips: Wrapped reads every
   `conversations-*.zip` part, `projects-*.zip` and `memories-*.zip`, skips the other parts with a
   note, and still accepts the older single Claude zip. Projects and memories are stored as
   background notes (`ContextDoc`); notes whose title hints at a private category stay out of
   the model calls while that category is off.
2. **Chunk and tag** (`app/pipeline/tag.py`): ~3k-token chunks, a small model returns JSON tags
   (topics, goals, struggles, skills, values, emotions, quotes, sensitivity). Cached per chunk.
3. **Year model** (`app/pipeline/yearmodel.py`): merge themes into storylines, judge each one's
   status with a confidence and a before/after. Project and memory notes help name storylines and
   tell goals from interests; the dated evidence still decides status.
4. **Story** (`app/pipeline/story.py`): code picks the facts for each card (so every claim links
   to its sources), a strong model words them, a cheap check pass enforces tone and privacy.
   Art parameters come from `app/pipeline/art.py`; the React app draws them (`src/art`).

**Two sets.** Under *Run*, pick **Goals** (the recap above) or **Fun**, "your year in
conversations" (`app/pipeline/fun.py`): headline numbers, top day, longest chat, top topics by
share, AI clock, binge weekend, new obsession, comeback, ride or die, question style,
politeness, "it still doesn't work", superlatives, Claude vs ChatGPT, micro-genres, archetype,
cover and a next-year prediction. Both reuse the same tags and storylines, so the second set only
costs the card writing (*Write the fun set only*). Each year keeps one set of each on the shelf.
Fun cards only quote or name conversations whose tags carry no switched-off category.

Synthetic exports for development: `uv run python -m app.fixtures.synthetic --out ./exports`.
