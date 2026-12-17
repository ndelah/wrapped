# Wrapped

A self-hosted, Spotify Wrapped-style recap of a year of your AI conversations, as a numbered
trading card set with generative art. Runs as one Docker container on your own machine, with your
own API key or a local model. Your data never leaves the box except for calls to the model
provider you choose.

**Status:** v1 feature-complete on synthetic data. Import, the four-stage pipeline, the 15-card
set with generative art, the reveal, the shelf, preview with edit/hide/sources, and 9:16 PNG and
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

## Privacy

Your AI conversations are about as personal as data gets: your work, your health, your
relationships, the things you only ask a machine. Wrapped is built so that you never have to
trust us with any of it.

- **We collect nothing.** There is no account, no server of ours, no analytics, no telemetry and
  no crash reporting. Wrapped runs entirely in a Docker container on your own machine, and the
  port is bound to `127.0.0.1`, so nothing is exposed to your network.
- **Your data stays on your disk.** Your exports, the tags and your card sets live in a SQLite
  database in the `wrapped-data` Docker volume. Delete it any time with **Delete all data** or
  `docker compose down -v`.
- **Bring your own AI.** The only data that leaves your machine is the text sent to the model
  provider *you* pick, with *your* key (Anthropic, OpenAI, or anything LiteLLM supports). Their
  privacy terms apply to those calls, not ours. LiteLLM's own telemetry is switched off, and it
  uses its bundled price table instead of downloading one.
- **Or keep everything offline.** Point Wrapped at a local model through
  [Ollama](https://ollama.com) (`ollama/qwen2.5:14b` and the like) and no conversation text
  leaves your machine at all. The demo models run offline too.
- **Private topics stay private.** Under *Private topics* you choose which sensitive subjects
  (health, relationships, money and so on) may be named on a card. Off means a topic shapes the
  art but is never written down. Crisis content is never used.

### Don't take our word for it

The whole thing is open source, so you can check it yourself. If you don't trust the software,
ask an AI you do trust to audit it before you import anything. Clone the repo, open it in Claude
Code, Cursor, Codex or any coding assistant, and paste this prompt:

```text
You are auditing this repository for privacy before I import my personal AI chat history
into it. Assume nothing in the README or comments is true; verify everything from the code.

1. Map every place the app makes a network request or could send data off this machine:
   HTTP clients, SDKs, LiteLLM calls, webhooks, DNS lookups, fonts or scripts loaded from
   CDNs in the frontend, and anything fetched at build or start time (Dockerfile, package
   install scripts, postinstall hooks).
2. For each one, say exactly what data is sent, to which host, and whether the user chose it.
3. Look for analytics, telemetry, error reporting, tracking pixels, hidden endpoints,
   hard-coded URLs or keys, obfuscated or minified code that is checked in, and dependencies
   known to phone home.
4. Check where imported conversations are stored, whether anything is written outside the
   Docker volume, and whether the server listens on anything other than localhost.
5. Reverse engineer the data flow from upload to finished card and draw it as a list of
   steps, naming the file and function for each step.

End with a verdict: does any of my conversation data leave this machine other than the
calls to the model provider I configure? Quote the code that proves your answer.
```

Running it against a local model keeps even the audit on your own machine.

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

## How it works

1. **Import** (`app/importers`, `app/services.py`): parse each zip, upsert conversations, compute
   plain stats for the year window.
2. **Chunk and tag** (`app/pipeline/tag.py`): ~3k-token chunks, a small model returns JSON tags
   (topics, goals, struggles, skills, values, emotions, quotes, sensitivity). Cached per chunk.
3. **Year model** (`app/pipeline/yearmodel.py`): merge themes into storylines, judge each one's
   status with a confidence and a before/after.
4. **Story** (`app/pipeline/story.py`): code picks the facts for each card (so every claim links
   to its sources), a strong model words them, a cheap check pass enforces tone and privacy.
   Art parameters come from `app/pipeline/art.py`; the React app draws them (`src/art`).

Synthetic exports for development: `uv run python -m app.fixtures.synthetic --out ./exports`.

## License

MIT. See [LICENSE](LICENSE).
