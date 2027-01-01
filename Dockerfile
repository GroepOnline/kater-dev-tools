# Keep the builder venv and runtime interpreter on the same supported image.
ARG PYTHON_IMAGE=python:3.14.4-slim@sha256:2ca02f32b4d9d893863367ce07ec1972819f476dd38d8612f2a9cb6a41cbb727
FROM ${PYTHON_IMAGE} AS builder

ENV UV_LINK_MODE=copy
ENV PYTHONUNBUFFERED=1
WORKDIR /app

COPY --from=ghcr.io/astral-sh/uv:0.14.0@sha256:63f073253f2826c7776cfd6072c08003422c4ada0ed87c7edc734ad2358f2c7f /uv /usr/local/bin/uv

# Install dependencies first (cached unless pyproject/lock change), then add
# source so a code edit does not invalidate the dependency layer.
COPY pyproject.toml uv.lock README.md ./
RUN uv sync --frozen --no-dev --no-install-project

COPY src ./src
RUN uv sync --frozen --no-dev

# ── runtime ───────────────────────────────────────────────────────
FROM ${PYTHON_IMAGE}

ENV PYTHONUNBUFFERED=1
ENV PYTHONDONTWRITEBYTECODE=1
ENV PATH="/app/.venv/bin:$PATH"
# The Vault entrypoint uses uv run; the image venv is already complete.
# Runtime root is read-only, so do not sync or write cache under the home dir.
ENV UV_NO_SYNC=1
ENV UV_CACHE_DIR=/tmp/uv-cache
ENV KATER_PUBLIC=1
ENV KATER_AUTH_MODE=oauth
ENV KATER_RATE_LIMIT=60
ENV KATER_CORS_ORIGINS=https://kater.example.com
WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    curl ca-certificates nodejs npm \
    && rm -rf /var/lib/apt/lists/* \
    && useradd -r -u 10001 kater

COPY --from=builder /app /app
COPY config ./config

# Vault-auth bootstrap wrapper (fail-closed) + the uv runner it execs. The
# wrapper is the container entrypoint for vault-auth deploys (see deploy/).
COPY scripts ./scripts
COPY --from=builder /usr/local/bin/uv /usr/local/bin/uv
RUN chmod +x scripts/kater-with-chefvault.py && chown -R kater:kater scripts

# State dir for the ChefVault materializer and kater SQLite. Pre-create it
# owner-only so a named volume mounted at /app/.kater inherits kater ownership
# on first use (the pod runs with a read-only root FS).
RUN install -d -o kater -g kater -m 0700 /app/.kater

USER kater

HEALTHCHECK --interval=30s --timeout=5s --start-period=5s --retries=3 \
    CMD curl -sf http://localhost:9091/health || exit 1

EXPOSE 9090 9091 9092

CMD ["kater", "serve", "--host", "127.0.0.1"]
