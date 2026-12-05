# Break the Bot: one small container. Build: docker build -t break-the-bot .
# ---- build stage: resolve dependencies with uv from the lockfile
FROM python:3.12-slim-bookworm AS build
COPY --from=ghcr.io/astral-sh/uv:0.9.28 /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project

# ---- runtime stage: plain slim Python, no uv, no build tools
FROM python:3.12-slim-bookworm
ENV PATH="/app/.venv/bin:$PATH" \
    PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 \
    HOST=0.0.0.0 PORT=8080 \
    BTB_DB_PATH=/data/attempts.db
RUN groupadd --system --gid 10001 app \
 && useradd --system --uid 10001 --gid app --home-dir /app --shell /usr/sbin/nologin app \
 && mkdir -p /data && chown app:app /data
WORKDIR /app
COPY --from=build /app/.venv /app/.venv
COPY app ./app
COPY static ./static
COPY deploy/entrypoint.sh /entrypoint.sh
# Starts as root only so the entrypoint can chown a freshly mounted volume (Fly mounts
# volumes root-owned), then drops to the unprivileged `app` user before Python runs.
ENTRYPOINT ["/entrypoint.sh"]
# One worker on purpose: live attempts and rate limiters are held in memory.
CMD ["python", "-m", "app"]
EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=3s --start-period=10s \
  CMD python -c "import os,urllib.request;urllib.request.urlopen(f'http://127.0.0.1:{os.environ.get(\"PORT\",\"8080\")}/healthz',timeout=2)" || exit 1
