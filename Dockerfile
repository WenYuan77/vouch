# syntax=docker/dockerfile:1

# ---- 1. Build the React front end -------------------------------------------
FROM node:22-slim AS web
WORKDIR /web
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
# The extension's own files; its build reads them from beside the front end.
COPY extension/ /extension/

# Where this site will be served, e.g. https://example.fly.dev. With it set, the
# browser extension is built to talk to that address and offered as a download.
ARG VOUCH_SITE_URL=""
# The Chrome Web Store listing, once there is one: the site then links to it.
ARG VOUCH_CHROME_STORE_URL=""
RUN VITE_CHROME_STORE_URL="$VOUCH_CHROME_STORE_URL" VITE_SITE_URL="$VOUCH_SITE_URL" npm run build
RUN mkdir -p /dist-extension && \
    if [ -n "$VOUCH_SITE_URL" ]; then VITE_API_BASE="$VOUCH_SITE_URL" npm run build:extension; fi

# ---- 2. Python API that also serves the built front end ----------------------
FROM python:3.12-slim
COPY --from=ghcr.io/astral-sh/uv:0.11 /uv /usr/local/bin/uv

ENV PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    FASTEMBED_CACHE_PATH=/srv/models \
    VOUCH_DB_PATH=/data/vouch.db

WORKDIR /srv/backend
COPY backend/pyproject.toml backend/uv.lock ./
RUN uv sync --frozen --no-dev --extra embeddings

# Bake the embedding model into the image so a cold start never waits on a download.
RUN uv run --no-sync python -c "from fastembed import TextEmbedding; TextEmbedding('BAAI/bge-small-en-v1.5')"

COPY backend/app ./app
# The calibration set and its last result: the How page shows those numbers.
COPY backend/evals ./evals
COPY backend/data/fixtures ./data/fixtures
COPY --from=web /web/dist /srv/frontend/dist
COPY --from=web /dist-extension /tmp/extension
RUN if [ -f /tmp/extension/manifest.json ]; then \
      mkdir -p /srv/frontend/dist/downloads && cd /tmp/extension && \
      python -m zipfile -c /srv/frontend/dist/downloads/vouch-extension.zip . ; \
    fi

RUN mkdir -p /data
EXPOSE 8080
# No access log: the privacy page says addresses are not stored, and a request log would store them.
CMD ["uv", "run", "--no-sync", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8080", "--no-access-log"]
