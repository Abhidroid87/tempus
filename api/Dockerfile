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
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    HOME=/tmp

WORKDIR /app
# Third-party dependencies first, read from pyproject.toml alone, so editing code never re-downloads them.
# The BuildKit cache mount keeps wheels between builds (and partial progress after a failed one); the long
# timeout and retries ride out slow PyPI mirrors. setuptools comes from [build-system] for the step below.
COPY api/pyproject.toml ./
RUN --mount=type=cache,target=/root/.cache/pip \
    python -c "import tomllib; p = tomllib.load(open('pyproject.toml', 'rb')); \
print('\n'.join(p['project']['dependencies'] + p['project']['optional-dependencies']['dev'] + p['build-system']['requires']))" \
      > /tmp/requirements.txt \
 && pip install --cache-dir /root/.cache/pip --default-timeout=300 --retries 10 -r /tmp/requirements.txt \
 && rm /tmp/requirements.txt
# Then the package itself: no dependency resolution, no network.
COPY api/tempus ./tempus
RUN pip install --no-cache-dir --no-deps --no-build-isolation . && rm -rf build *.egg-info
COPY api/alembic.ini ./
COPY api/alembic ./alembic
COPY api/tests ./tests
COPY api/evals ./evals
COPY --from=web /web/dist ./web

EXPOSE 8000
