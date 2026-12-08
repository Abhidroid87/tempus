# Build context is the repo root (see docker-compose.yml) so the dashboard can be built here too.

# ---- stage 1: build the dashboard. Node exists only in this stage, never in the runtime image.
FROM node:22.23.3-bookworm-slim AS web
WORKDIR /web
COPY web/package.json web/package-lock.json ./
RUN npm ci --no-audit --no-fund --loglevel=error
COPY web/ ./
RUN npm run build

# ---- stage 2: the API, which also serves the built dashboard at /
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    HOME=/tmp

WORKDIR /app
COPY api/pyproject.toml ./
COPY api/tempus ./tempus
RUN pip install ".[dev]"
COPY api/alembic.ini ./
COPY api/alembic ./alembic
COPY api/tests ./tests
COPY --from=web /web/dist ./web

EXPOSE 8000
