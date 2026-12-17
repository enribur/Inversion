"""Entorno de Alembic. La URL de la base de datos viene de INVERSION_DATABASE_URL."""

from __future__ import annotations

import os
from logging.config import fileConfig

from alembic import context
from sqlalchemy import create_engine
from sqlalchemy.pool import NullPool

from inversion.db.schema import metadata

config = context.config
# Quien migra desde otro proceso (el simulacro de recuperación, dentro de un trabajo de Dagster)
# pasa configure_logger=False: si no, fileConfig desactivaría los registros de ese proceso.
if config.config_file_name is not None and config.attributes.get("configure_logger", True):
    fileConfig(config.config_file_name, disable_existing_loggers=False)


def _url() -> str:
    url = config.attributes.get("url") or os.environ.get("INVERSION_DATABASE_URL")
    if not url:
        raise RuntimeError("Define INVERSION_DATABASE_URL (p. ej. postgresql+psycopg://...)")
    return str(url)


def run_migrations_offline() -> None:
    context.configure(url=_url(), target_metadata=metadata, literal_binds=True, compare_type=True)
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    # NullPool: no deja conexiones abiertas (el simulacro borra después la base migrada).
    engine = create_engine(_url(), poolclass=NullPool)
    with engine.connect() as connection:
        context.configure(connection=connection, target_metadata=metadata, compare_type=True)
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
