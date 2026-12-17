# worker — deployable 3 (notifications HTTP API + SQS consumer). Was notification-svc.
# Migrations run from core_api; this image does not run them.
# Build from backend/, with the repo's config/ as the named context "config" (the one markets.json):
#   docker build -f worker/Dockerfile --build-context config=../config -t bhojango-worker .
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    PATH="/srv/.venv/bin:$PATH" \
    SERVICE_NAME=notification-svc \
    PORT=8006 \
    DB_POOL_SIZE=5

COPY --from=ghcr.io/astral-sh/uv:0.13.7 /uv /bin/uv

# Security (trivy): take the base image's pending Debian security fixes.
RUN apt-get update && apt-get upgrade -y --no-install-recommends && rm -rf /var/lib/apt/lists/*
WORKDIR /srv

COPY pyproject.toml uv.lock .python-version ./
RUN uv sync --frozen --no-dev --no-install-project

COPY shared shared
# config/markets.json is the one copy of where each country lives (shared/markets.py finds it at /srv/config).
COPY --from=config markets.json config/markets.json
COPY worker/app app

# Security (trivy DS002): run as an unprivileged user, not root.
RUN useradd --system --uid 10001 --no-create-home --home-dir /srv app && mkdir -p /srv/keys && chown app:app /srv/keys
USER app

EXPOSE 8006
# Keep idle connections 130 s (uvicorn's default is 5 s): longer than the load balancer's
# idle timeout (our ALB: 120 s), so it never reuses a connection we just closed (pilot soak).
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8006", "--timeout-keep-alive", "130"]
