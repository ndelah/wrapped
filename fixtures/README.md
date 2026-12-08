# Fake exports for trying Wrapped

Two small, made-up exports in the same format as the real ones (35 conversations across 2026
for a fictional person, plus two from 2025 that fall outside the default window):

- `claude-export-minimal.zip`: 19 conversations, Claude export format
- `chatgpt-export-minimal.zip`: 16 conversations, ChatGPT export format, including an edited
  branch, a tool call and an image attachment that the importer must skip

Drop both on the Import area, pick the **Demo (offline)** models to run at no cost (or real
models with a key), then **Make my cards**.

Regenerate them, or a full-size year, with:

```sh
cd backend
uv run python -m app.fixtures.synthetic --minimal --year 2026 --out ../fixtures
uv run python -m app.fixtures.synthetic --year 2026 --out ../exports   # ~340 conversations
```
