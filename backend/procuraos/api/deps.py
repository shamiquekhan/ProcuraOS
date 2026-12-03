"""FastAPI dependencies: database session and authenticated actor."""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from typing import Annotated

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from ..core.errors import AuthenticationRequired
from ..core.permissions import Actor
from ..core.security import decode_access_token
from ..db.session import get_session_factory
from ..modules.identity import service as identity

bearer = HTTPBearer(auto_error=False)


def db_session() -> Iterator[Session]:
    session = get_session_factory()()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


# ``scope="function"`` is load-bearing, not decoration. The default teardown
# runs *after* the response has been sent, so a client could receive 200 for a
# write and immediately read stale data -- and a crash in that window would
# lose the write while the caller believes it succeeded. Function scope commits
# before the response leaves the process.
DbSession = Annotated[Session, Depends(db_session, scope="function")]


def current_actor(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
    session: Session = Depends(db_session, scope="function"),
) -> Actor:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise AuthenticationRequired("a bearer token is required")
    user_id, organization_id = decode_access_token(credentials.credentials)
    try:
        actor = identity.load_actor(
            session, user_id=uuid.UUID(user_id), organization_id=uuid.UUID(organization_id)
        )
    except ValueError as exc:  # malformed UUID in the token
        raise AuthenticationRequired("token contains an invalid subject") from exc
    request.state.actor = actor
    return actor
