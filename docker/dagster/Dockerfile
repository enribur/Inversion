# Imagen de Dagster para el sistema (arm64 en el Mac mini; multiarquitectura).
# Construye el entorno con las versiones exactas de uv.lock, sin dependencias de desarrollo.
FROM python:3.12-slim

COPY --from=ghcr.io/astral-sh/uv:0.13.12 /uv /usr/local/bin/uv

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PROJECT_ENVIRONMENT=/opt/venv \
    PATH="/opt/venv/bin:$PATH" \
    DAGSTER_HOME=/opt/dagster/home \
    INVERSION_CONFIG_DIR=/app/config \
    INVERSION_DATA_DIR=/data

WORKDIR /app
COPY pyproject.toml uv.lock README.md ./
RUN uv sync --locked --no-dev --no-install-project
COPY src ./src
RUN uv sync --locked --no-dev

COPY docker/dagster/dagster.yaml docker/dagster/workspace.yaml /opt/dagster/home/
WORKDIR /opt/dagster/home
