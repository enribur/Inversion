# Imagen de Dagster para el sistema (arm64 en el Mac mini; multiarquitectura).
# Construye el entorno con las versiones exactas de uv.lock, sin dependencias de desarrollo.
FROM python:3.12-slim

COPY --from=ghcr.io/astral-sh/uv:0.13.12 /uv /usr/local/bin/uv

# Cliente de PostgreSQL 16 (la versión del servidor) para las copias de seguridad del 2.6:
# pg_dump y pg_restore, desde el repositorio oficial de PostgreSQL (PGDG).
RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates curl \
    && install -d /usr/share/postgresql-common/pgdg \
    && curl -fsSL https://www.postgresql.org/media/keys/ACCC4CF8.asc \
       -o /usr/share/postgresql-common/pgdg/apt.postgresql.org.asc \
    && . /etc/os-release \
    && echo "deb [signed-by=/usr/share/postgresql-common/pgdg/apt.postgresql.org.asc] https://apt.postgresql.org/pub/repos/apt ${VERSION_CODENAME}-pgdg main" \
       > /etc/apt/sources.list.d/pgdg.list \
    && apt-get update && apt-get install -y --no-install-recommends postgresql-client-16 \
    && apt-get purge -y curl && apt-get autoremove -y && rm -rf /var/lib/apt/lists/*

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
# Migraciones: el simulacro de recuperación (hito 3.5) lleva la copia restaurada al esquema del código.
COPY alembic.ini ./
COPY migrations ./migrations

# Versión del código desplegado (commit), para el diario de decisiones (hito 3.1):
# docker build --build-arg REVISION=$(git rev-parse --short HEAD) ...
ARG REVISION=desconocida
ENV INVERSION_CODE_REV=$REVISION

COPY docker/dagster/dagster.yaml docker/dagster/workspace.yaml /opt/dagster/home/
WORKDIR /opt/dagster/home
