"""Loopback-only demo API for Streamlit Cloud.

The hosted dashboard has no reachable ProcuraOS API by default: its
``localhost`` is the Streamlit container, not the developer's machine. When no
``PROCURAOS_API_URL`` is configured, this module boots the real FastAPI app on a
free loopback port, using a disposable SQLite database seeded with the normal
demo organisation.

The API is bound to 127.0.0.1 only. It exists to serve the read-only dashboard,
not to expose a write endpoint to the internet.
"""

from __future__ import annotations

import os
import socket
import sys
import threading
import time
from pathlib import Path

import httpx

def _find_root() -> Path:
    for parent in Path(__file__).resolve().parents:
        if (parent / "backend" / "procuraos" / "main.py").exists():
            return parent
    return Path(__file__).resolve().parents[2]


_ROOT = _find_root()
_BACKEND = _ROOT / "backend"
_SCRIPTS = _ROOT / "scripts"
_DB = Path("/tmp/procuraos_streamlit_demo.db")
_STORAGE = Path("/tmp/procuraos_streamlit_demo_storage")

_lock = threading.Lock()
_api_base: str | None = None


def api_reachable(base: str, timeout: float = 1.5) -> bool:
    """Check for a ProcuraOS endpoint, not just any service on the port."""
    try:
        response = httpx.get(
            f"{base.rstrip('/')}/auth/permission-matrix", timeout=timeout
        )
        if response.status_code != 200:
            return False
        payload = response.json()
        return isinstance(payload, dict) and "ORG_ADMIN" in payload
    except (httpx.HTTPError, ValueError):
        return False


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def ensure_demo_api() -> str:
    """Start the seeded demo API once per process and return its base URL."""
    global _api_base
    with _lock:
        if _api_base is not None:
            return _api_base

        # These must be set before importing procuraos settings or the seed.
        os.environ["PROCURAOS_ENVIRONMENT"] = "dev"
        os.environ["PROCURAOS_DATABASE_URL"] = f"sqlite+pysqlite:///{_DB}"
        os.environ["PROCURAOS_STORAGE_LOCAL_ROOT"] = str(_STORAGE)
        os.environ["PROCURAOS_SECRET_KEY"] = (
            "streamlit-cloud-demo-only-secret-not-for-production-000000000000"
        )
        os.environ["PROCURAOS_CORS_ORIGINS"] = "http://localhost:8501"

        for path in (_BACKEND, _SCRIPTS):
            entry = str(path)
            if entry not in sys.path:
                sys.path.insert(0, entry)

        _DB.unlink(missing_ok=True)
        _STORAGE.mkdir(parents=True, exist_ok=True)

        import seed_demo  # noqa: PLC0415 - deliberate late import after env setup

        seed_demo.main()

        # Clear settings/engine caches in case a previous check imported them.
        from procuraos.core import config as core_config  # noqa: PLC0415
        from procuraos.db import session as db_session  # noqa: PLC0415

        core_config.get_settings.cache_clear()
        db_session.reset_engine(None)

        from procuraos.main import app as api_app  # noqa: PLC0415
        import uvicorn  # noqa: PLC0415

        port = _free_port()
        config = uvicorn.Config(
            api_app,
            host="127.0.0.1",
            port=port,
            log_level="warning",
            access_log=False,
        )
        server = uvicorn.Server(config)
        thread = threading.Thread(
            target=server.run,
            name="procuraos-demo-api",
            daemon=True,
        )
        thread.start()

        base = f"http://127.0.0.1:{port}/api/v1"
        deadline = time.monotonic() + 25
        while time.monotonic() < deadline:
            if api_reachable(base, timeout=0.5):
                _api_base = base
                return base
            time.sleep(0.2)

        raise RuntimeError("The bundled demo API did not start in time.")
