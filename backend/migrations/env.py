"""Alembic environment.

The database URL comes from the same settings object the application uses, so
a migration can never run against a different database than the one the API is
configured for. ``PROCURAOS_DATABASE_URL`` wins over ``sqlalchemy.url`` in
``alembic.ini``.
"""

from __future__ import annotations

import os
import sys
from logging.config import fileConfig
from pathlib import Path

from alembic import context
from sqlalchemy import engine_from_config, pool

BACKEND = Path(__file__).resolve().parents[1]
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from procuraos.core.config import get_settings  # noqa: E402
from procuraos.db.base import (  # noqa: E402
    JSONType,
    MoneyColumn,
    StrEnumColumn,
    UTCDateTime,
)
from procuraos.models import Base  # noqa: E402  (registers every table)

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

settings = get_settings()
database_url = os.environ.get("PROCURAOS_DATABASE_URL", settings.database_url)
config.set_main_option("sqlalchemy.url", database_url.replace("%", "%%"))

target_metadata = Base.metadata


def _include_object(object_, name, type_, reflected, compare_to):
    """Ignore Alembic's own version table and SQLite internal tables."""
    if type_ == "table" and name == "alembic_version":
        return False
    return True


def _render_item(type_, obj, autogen_context):
    """Render our Python type decorators as plain SQLAlchemy types.

    Migrations should describe the database schema, not import application
    code. Every decorator reduces to a standard portable type; JSON keeps the
    PostgreSQL JSONB variant.
    """
    if type_ != "type":
        return False
    if isinstance(obj, UTCDateTime):
        return "sa.DateTime(timezone=True)"
    if isinstance(obj, MoneyColumn):
        return "sa.Numeric(precision=18, scale=6)"
    if isinstance(obj, JSONType):
        autogen_context.imports.add("from sqlalchemy.dialects import postgresql")
        return "sa.JSON().with_variant(postgresql.JSONB(), 'postgresql')"
    if isinstance(obj, StrEnumColumn):
        return "sa.String(length=48)"
    return False


def run_migrations_offline() -> None:
    context.configure(
        url=database_url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
        compare_server_default=True,
        include_object=_include_object,
        render_item=_render_item,
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    connectable = engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    with connectable.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            compare_type=True,
            compare_server_default=True,
            include_object=_include_object,
            render_item=_render_item,
            # SQLite cannot ALTER most columns; batch mode rebuilds the table.
            render_as_batch=connection.dialect.name == "sqlite",
        )
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
