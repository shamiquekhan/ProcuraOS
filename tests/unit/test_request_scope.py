"""Structural guard: a write must be durable before the client is told it succeeded.

FastAPI runs ``yield``-dependency teardown *after* the response is sent unless the
dependency is declared with ``scope="function"``. With the default scope the
database commit happens in that window, which means:

* a POST can return 200 and the very next GET can still read stale data, and
* a process crash in that window loses the write while the caller believes it
  was accepted.

``TestClient`` cannot catch this because it finishes teardown before returning,
so the check is a walk over the registered routes instead of a timing race.
"""

from __future__ import annotations

import pytest

from procuraos.api import deps
from procuraos.api.routers import (
    audit,
    auth,
    comparisons,
    documents,
    invoices,
    ledger,
    purchase_orders,
    quotations,
    requests,
    sourcing,
    suppliers,
)


def _routers():
    return [
        audit,
        auth,
        comparisons,
        documents,
        invoices,
        ledger,
        purchase_orders,
        quotations,
        requests,
        sourcing,
        suppliers,
    ]


def _session_dependencies(dependant, found=None):
    found = [] if found is None else found
    for sub in dependant.dependencies:
        if sub.call is deps.db_session:
            found.append(sub)
        _session_dependencies(sub, found)
    return found


def _all_routes():
    for module in _routers():
        yield from module.router.routes


def test_every_route_uses_a_function_scoped_session():
    offenders = []
    for route in _all_routes():
        dependant = getattr(route, "dependant", None)
        if dependant is None:
            continue
        for sub in _session_dependencies(dependant):
            if sub.scope != "function":
                offenders.append(f"{route.path} ({route.methods}) scope={sub.scope!r}")

    assert offenders == [], (
        "these routes commit after the response is sent; declare "
        "Depends(db_session, scope=\"function\"):\n" + "\n".join(offenders)
    )


# Static reference data: computed from code, never from the database.
_NO_DATABASE_PATHS = {"/auth/permission-matrix"}


def test_every_route_that_touches_the_database_declares_a_session():
    """A missing session dependency would commit nothing at all."""
    without_session = [
        route.path
        for route in _all_routes()
        if hasattr(route, "dependant")
        and not _session_dependencies(route.dependant)
        and route.path not in _NO_DATABASE_PATHS
    ]
    assert without_session == []


def test_session_is_closed_after_commit():
    """The dependency must not leak a connection on success or on error."""
    calls: list[str] = []

    class FakeSession:
        def commit(self):
            calls.append("commit")

        def rollback(self):
            calls.append("rollback")

        def close(self):
            calls.append("close")

    original = deps.get_session_factory
    deps.get_session_factory = lambda: (lambda: FakeSession())  # type: ignore[assignment]
    try:
        gen = deps.db_session()
        next(gen)
        with pytest.raises(StopIteration):
            next(gen)
        assert calls == ["commit", "close"]

        calls.clear()
        gen = deps.db_session()
        next(gen)
        with pytest.raises(RuntimeError):
            gen.throw(RuntimeError("boom"))
        assert calls == ["rollback", "close"]
    finally:
        deps.get_session_factory = original  # type: ignore[assignment]
