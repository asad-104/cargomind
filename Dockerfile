# CargoMind backend image.
#
# Built and smoke-tested ONLY in GitHub Actions (.github/workflows/ci.yml, job `docker`);
# Docker is never run on the development Mac (CLAUDE.md rule 7). The image is NEVER pushed
# or published: it contains Tesseract and Debian packages with GPL components, and
# publishing it would be redistribution, which needs a new decision (ADR 0026). CI builds
# it to prove the backend installs and starts from the lockfile on Linux.
#
# Base images are pinned by digest (resolved 2026-12-09 from Docker Hub and ghcr.io).

FROM ghcr.io/astral-sh/uv:0.13.7@sha256:96f40d3904aad8d0bd010539001d36c8e2188b981e1334471a90c4a1d93bb490 AS uv

# --- Build stage: the locked runtime dependencies only (no dev group) ---
FROM python:3.12-slim-bookworm@sha256:44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64 AS build
COPY --from=uv /uv /usr/local/bin/uv
ENV UV_PYTHON_DOWNLOADS=never \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PROJECT_ENVIRONMENT=/app/.venv
WORKDIR /app/backend
COPY backend/pyproject.toml backend/uv.lock ./
RUN uv sync --locked --no-dev --no-install-project --python /usr/local/bin/python3.12

# --- Runtime stage ---
FROM python:3.12-slim-bookworm@sha256:44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64

# Tesseract runs as a separate process (ADR 0026). procps provides /bin/ps, which the upload
# sandbox uses to poll a parser's memory (ADR 0016); Linux also enforces RLIMIT_AS.
RUN apt-get update \
    && apt-get install -y --no-install-recommends tesseract-ocr tesseract-ocr-eng procps \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --system --uid 10001 --home-dir /app --shell /usr/sbin/nologin cargomind \
    && mkdir -p /data \
    && chown cargomind /data

COPY --from=build /app/.venv /app/.venv
COPY backend/src /app/backend/src
COPY backend/alembic.ini /app/backend/alembic.ini
COPY backend/migrations /app/backend/migrations

# No model key is baked in. Without GEMINI_API_KEY the app starts and uploads pause with
# `model_unconfigured` (it never invents output). API_HOST=0.0.0.0 is needed inside a
# container; publish the port on the host's loopback only (`-p 127.0.0.1:8000:8000`).
ENV PATH=/app/.venv/bin:$PATH \
    PYTHONPATH=/app/backend/src \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    APP_ENV=prod \
    API_HOST=0.0.0.0 \
    API_PORT=8000 \
    DATA_DIR=/data \
    DATABASE_URL=sqlite:////data/cargomind.db

USER cargomind
WORKDIR /app/backend
VOLUME ["/data"]
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD ["python", "-c", "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/api/v1/health', timeout=4).status == 200 else 1)"]
CMD ["sh", "-c", "alembic -c /app/backend/alembic.ini upgrade head && exec python -m cargomind"]
