"""Authentication and membership."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from ...core.config import get_settings
from ...core.permissions import Actor, Perm, Role
from ...modules.identity import service as identity
from .. import serializers
from ..deps import current_actor, db_session
from ..schemas import LoginIn, MemberIn, RegisterIn

router = APIRouter(prefix="/auth", tags=["auth"])


def _session_payload(user, org) -> dict:
    return {
        "access_token": identity.issue_token(user, org),
        "token_type": "bearer",
        "user": serializers.user_dict(user),
        "organization": serializers.organization_dict(org),
    }


@router.post("/register", status_code=201)
def register(payload: RegisterIn, session: Session = Depends(db_session, scope="function")) -> dict:
    settings = get_settings()
    if settings.environment not in ("dev", "test") and not settings.allow_registration:
        raise HTTPException(
            status_code=403,
            detail="self-service registration is disabled; ask an administrator for an account",
        )
    org, user = identity.create_organization(
        session,
        organization_name=payload.organization_name,
        admin_email=payload.admin_email,
        admin_password=payload.admin_password,
        admin_display_name=payload.admin_display_name,
        default_currency=payload.default_currency,
    )
    return _session_payload(user, org)


@router.post("/login")
def login(payload: LoginIn, session: Session = Depends(db_session, scope="function")) -> dict:
    user, org = identity.authenticate(
        session,
        email=payload.email,
        password=payload.password,
        organization_id=payload.organization_id,
    )
    return _session_payload(user, org)


@router.get("/me")
def me(
    actor: Actor = Depends(current_actor),
    session: Session = Depends(db_session, scope="function"),
) -> dict:
    user = session.get(identity.User, actor.user_id)
    org = session.get(identity.Organization, actor.organization_id)
    if user is None or org is None:
        raise HTTPException(status_code=404, detail="membership no longer exists")
    return {
        "user": serializers.user_dict(user),
        "organization": serializers.organization_dict(org),
        "roles": sorted(role.value for role in actor.roles),
        "permissions": sorted(
            perm.value
            for perm in Perm
            if actor.has(perm)
        ),
    }


@router.get("/users")
def list_users(
    actor: Actor = Depends(current_actor),
    session: Session = Depends(db_session, scope="function"),
) -> dict:
    actor.require(Perm.ADMIN_USERS)
    rows = identity.list_members(session, actor=actor)
    return {"members": [serializers.membership_dict(user, m) for user, m in rows]}


@router.post("/users", status_code=201)
def add_user(
    payload: MemberIn,
    actor: Actor = Depends(current_actor),
    session: Session = Depends(db_session, scope="function"),
) -> dict:
    user = identity.add_member(
        session,
        actor=actor,
        email=payload.email,
        display_name=payload.display_name,
        password=payload.password,
        role=Role(payload.role),
    )
    return serializers.user_dict(user)


@router.get("/permission-matrix")
def permission_matrix() -> dict:
    return identity.role_permission_matrix()
