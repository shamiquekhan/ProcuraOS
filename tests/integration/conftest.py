"""Integration fixtures: a real FastAPI app over a disposable database.

By default each test gets its own temporary SQLite file. Set
``PROCURAOS_TEST_DATABASE_URL`` to run the same suite against PostgreSQL, e.g.

    PROCURAOS_TEST_DATABASE_URL=postgresql+psycopg://user:pass@localhost/procuraos_test

The schema is dropped and recreated for every test; never point this at a
database whose data you want to keep.
"""

from __future__ import annotations

import os

import pytest
from fastapi.testclient import TestClient


def _test_database_url(tmp_path) -> str:
    return os.environ.get("PROCURAOS_TEST_DATABASE_URL") or (
        f"sqlite+pysqlite:///{tmp_path / 'api.db'}"
    )


@pytest.fixture()
def api(tmp_path, monkeypatch):
    database_url = _test_database_url(tmp_path)
    monkeypatch.setenv("PROCURAOS_ENVIRONMENT", "test")
    monkeypatch.setenv("PROCURAOS_SECRET_KEY", "test-secret-key-not-real-000000000000")
    monkeypatch.setenv("PROCURAOS_DATABASE_URL", database_url)
    monkeypatch.setenv("PROCURAOS_STORAGE_LOCAL_ROOT", str(tmp_path / "storage"))
    monkeypatch.setenv("PROCURAOS_ALLOW_REGISTRATION", "true")

    from procuraos.core import config
    from procuraos.db import session as session_mod
    from procuraos.integrations import storage
    from procuraos.models import Base

    config.get_settings.cache_clear()
    session_mod.reset_engine(None)
    storage.reset_store(None)

    engine = session_mod.get_engine()
    if not database_url.startswith("sqlite"):
        # The app only auto-creates schema on SQLite. A PostgreSQL test run
        # gets the same tables through the metadata, not through Alembic, so
        # the suite also proves the ORM definition matches across dialects.
        Base.metadata.drop_all(engine)
        Base.metadata.create_all(engine)

    from procuraos.main import app

    try:
        with TestClient(app) as client:
            yield client
    finally:
        if not database_url.startswith("sqlite"):
            Base.metadata.drop_all(engine)
        session_mod.reset_engine(None)
        storage.reset_store(None)
        config.get_settings.cache_clear()
