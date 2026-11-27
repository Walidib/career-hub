# syntax=docker/dockerfile:1

# ---- builder: install dependencies and the app into /app/.venv ----
FROM python:3.14-slim AS builder

COPY --from=ghcr.io/astral-sh/uv:0.13.7 /uv /uvx /bin/

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=0

WORKDIR /app

# Dependencies first, so this layer is cached until uv.lock changes.
RUN --mount=type=cache,target=/root/.cache/uv \
    --mount=type=bind,source=uv.lock,target=uv.lock \
    --mount=type=bind,source=pyproject.toml,target=pyproject.toml \
    uv sync --locked --no-install-project --no-dev

COPY . /app
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --locked --no-dev --no-editable


# ---- dev: used by docker compose, with dev tools and auto-reload ----
FROM builder AS dev

RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --locked

RUN groupadd --system app && useradd --system --gid app --no-create-home app
USER app

ENV PATH="/app/.venv/bin:$PATH" \
    FLASK_APP=career_hub \
    PYTHONUNBUFFERED=1

EXPOSE 8000
CMD ["flask", "--app", "career_hub", "run", "--debug", "--host", "0.0.0.0", "--port", "8000"]


# ---- runtime: small production image, no build tools or source tree ----
FROM python:3.14-slim AS runtime

RUN groupadd --system app && useradd --system --gid app --no-create-home app

COPY --from=builder --chown=app:app /app/.venv /app/.venv

# Migrations, then gunicorn, for hosts with no separate migration step (see
# render.yaml). chmod makes it runnable whatever the file's mode on disk.
COPY deploy/start-web.sh /usr/local/bin/start-web
RUN chmod 755 /usr/local/bin/start-web

ENV PATH="/app/.venv/bin:$PATH" \
    FLASK_APP=career_hub \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

USER app
WORKDIR /app
EXPOSE 8000

# Checks /healthz on whatever port PORT says (8000 if unset).
HEALTHCHECK --interval=30s --timeout=3s --start-period=10s --retries=3 \
    CMD ["python", "-c", "import os, urllib.request; urllib.request.urlopen(f\"http://127.0.0.1:{os.environ.get('PORT', '8000')}/healthz\", timeout=2)"]

# Gunicorn's settings (port, workers, timeouts, logs) are in career_hub/gunicorn_conf.py.
CMD ["gunicorn", "-c", "python:career_hub.gunicorn_conf", "career_hub:create_app()"]
