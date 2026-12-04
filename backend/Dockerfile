# syntax=docker/dockerfile:1
FROM python:3.13-slim AS builder
COPY --from=ghcr.io/astral-sh/uv:0.11.19 /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
WORKDIR /app
COPY pyproject.toml uv.lock .python-version ./
RUN uv sync --frozen --no-dev --no-install-project
COPY alembic.ini entrypoint.sh ./
COPY alembic ./alembic
COPY app ./app
COPY profiles ./profiles

FROM python:3.13-slim
ENV PATH="/app/.venv/bin:$PATH" PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
RUN useradd --system --uid 10001 --create-home app \
    && mkdir -p /data/artifacts && chown -R app:app /data
WORKDIR /app
COPY --from=builder --chown=app:app /app /app
RUN chmod +x /app/entrypoint.sh
USER app
EXPOSE 8000
# Single worker on purpose (ADR 0005): run state lives in process memory.
ENTRYPOINT ["/app/entrypoint.sh"]
