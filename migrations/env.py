"""Alembic environment. The DDL itself lives in slickforge.core.ledger.schema.

Keeping the statements there means the migration and the integration tests apply exactly
the same thing, and a schema change cannot land in one and not the other.
"""

from __future__ import annotations

import psycopg
from alembic import context
from sqlalchemy import create_engine, pool

from slickforge.core.config import Settings

config = context.config


def _dsn() -> str:
    dsn = Settings().database_url
    if not dsn:
        raise RuntimeError("SLICKFORGE_DATABASE_URL is not set")
    return dsn


def run_migrations_offline() -> None:
    context.configure(dialect_name="postgresql", literal_binds=True)
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    # psycopg parses the DSN, as it does for the ledger. SQLAlchemy reads no keyword DSN, and
    # before 2.1 takes postgresql:// to mean psycopg2.
    dsn = _dsn()
    engine = create_engine(
        "postgresql+psycopg://", creator=lambda: psycopg.connect(dsn), poolclass=pool.NullPool
    )
    with engine.connect() as connection:
        context.configure(connection=connection, target_metadata=None)
        with context.begin_transaction():
            context.run_migrations()
    engine.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
