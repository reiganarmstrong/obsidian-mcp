FROM ghcr.io/astral-sh/uv:python3.13-bookworm-slim AS build
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project
FROM python:3.13-slim-bookworm
WORKDIR /app
COPY --from=build /app/.venv .venv
COPY vault.py server.py ./
USER 1000:1000
ENV PYTHONDONTWRITEBYTECODE=1
EXPOSE 8000
ENTRYPOINT ["/app/.venv/bin/python", "server.py"]
