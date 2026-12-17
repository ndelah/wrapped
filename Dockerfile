# syntax=docker/dockerfile:1

# --- Front end: build the React app -------------------------------------------
FROM node:22-alpine AS web
WORKDIR /web
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

# --- Back end: install Python deps with uv ------------------------------------
FROM python:3.13-slim AS api
RUN pip install --no-cache-dir "uv>=0.9,<1"
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PROJECT_ENVIRONMENT=/app/.venv
WORKDIR /app
COPY backend/pyproject.toml backend/uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project
COPY backend/app ./app
RUN uv sync --frozen --no-dev

# --- Runtime --------------------------------------------------------------------
FROM python:3.13-slim
# Cairo renders the print PDF; the fonts keep card text consistent between screen and print.
RUN apt-get update \
 && apt-get install -y --no-install-recommends libcairo2 fonts-inter fonts-dejavu-core \
 && rm -rf /var/lib/apt/lists/*
RUN useradd --create-home --uid 1000 wrapped && mkdir -p /data && chown wrapped /data
WORKDIR /app
COPY --from=api /app /app
COPY --from=web /web/dist /app/static
ENV PATH="/app/.venv/bin:$PATH" \
    WRAPPED_DATA_DIR=/data \
    WRAPPED_STATIC_DIR=/app/static \
    PYTHONUNBUFFERED=1 \
    LITELLM_LOCAL_MODEL_COST_MAP=True
USER wrapped
VOLUME ["/data"]
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8000/api/health')"
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
