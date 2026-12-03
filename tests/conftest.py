import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from procuraos.core.config import Settings  # noqa: E402
from procuraos.models import Base  # noqa: E402


@pytest.fixture()
def settings(monkeypatch):
    monkeypatch.setenv("PROCURAOS_ENVIRONMENT", "test")
    monkeypatch.setenv("PROCURAOS_SECRET_KEY", "test-secret-key-not-real-000000000000")
    from procuraos.core import config

    config.get_settings.cache_clear()
    yield Settings()
    config.get_settings.cache_clear()


@pytest.fixture()
def db_session(tmp_path):
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    from procuraos.db import session as session_mod

    engine = create_engine(
        f"sqlite+pysqlite:///{tmp_path / 'test.db'}",
        connect_args={"check_same_thread": False},
        future=True,
    )
    Base.metadata.create_all(engine)
    session_mod.reset_engine(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False, future=True)
    sess = factory()
    try:
        yield sess
    finally:
        sess.close()
        Base.metadata.drop_all(engine)
        engine.dispose()
        session_mod.reset_engine(None)
