"""Identity: organisation bootstrap, login, membership, actor resolution."""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from ...core.errors import (
    AuthenticationRequired,
    Conflict,
    NotFound,
    PermissionDenied,
    ValidationFailed,
)
from ...core.permissions import ROLE_PERMISSIONS, Actor, Perm, Role, resolve_actor
from ...core.security import create_access_token, hash_password, verify_password
from .models import Membership, Organization, User


def slugify(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    if len(slug) < 2:
        raise ValidationFailed("organisation name must contain letters or digits")
    return slug[:60]


def create_organization(
    session: Session,
    *,
    organization_name: str,
    admin_email: str,
    admin_password: str,
    admin_display_name: str,
    default_currency: str = "USD",
    timezone: str = "UTC",
) -> tuple[Organization, User]:
    email = admin_email.strip().lower()
    if session.scalar(select(User).where(User.email == email)):
        raise Conflict("a user with this email already exists")

    org = Organization(
        name=organization_name.strip(),
        slug=slugify(organization_name),
        default_currency=default_currency.upper(),
        timezone=timezone,
    )
    session.add(org)
    session.flush()

    user = User(
        email=email,
        display_name=admin_display_name.strip(),
        password_hash=hash_password(admin_password),
    )
    session.add(user)
    session.flush()

    session.add(
        Membership(
            organization_id=org.id, user_id=user.id, role=Role.ORG_ADMIN, is_active=True
        )
    )
    session.flush()
    return org, user


def authenticate(
    session: Session, *, email: str, password: str, organization_id: uuid.UUID | None = None
) -> tuple[User, Organization]:
    user = session.scalar(select(User).where(User.email == email.strip().lower()))
    if user is None or not user.is_active or not verify_password(password, user.password_hash):
        # Same error for unknown user and bad password: no account enumeration.
        raise AuthenticationRequired("invalid credentials")

    memberships = [
        m
        for m in session.scalars(
            select(Membership).where(
                Membership.user_id == user.id, Membership.is_active.is_(True)
            )
        )
        if m.is_active
    ]
    if not memberships:
        raise AuthenticationRequired("user is not a member of any organisation")

    if organization_id is not None:
        memberships = [m for m in memberships if m.organization_id == organization_id]
        if not memberships:
            raise AuthenticationRequired("user is not a member of that organisation")

    membership = memberships[0]
    org = session.get(Organization, membership.organization_id)
    if org is None:
        raise NotFound("organisation not found")
    return user, org


def issue_token(user: User, organization: Organization) -> str:
    return create_access_token(user_id=str(user.id), organization_id=str(organization.id))


@dataclass(frozen=True, slots=True)
class TokenPair:
    access_token: str
    token_type: str = "bearer"


def load_actor(
    session: Session, *, user_id: uuid.UUID, organization_id: uuid.UUID
) -> Actor:
    user = session.get(User, user_id)
    if user is None or not user.is_active:
        raise AuthenticationRequired("user is inactive or does not exist")
    roles = frozenset(
        m.role
        for m in session.scalars(
            select(Membership).where(
                Membership.user_id == user_id,
                Membership.organization_id == organization_id,
                Membership.is_active.is_(True),
            )
        )
    )
    if not roles:
        raise PermissionDenied("no active membership in this organisation")
    return resolve_actor(
        user_id=user.id,
        organization_id=organization_id,
        email=user.email,
        roles=roles,
    )


def add_member(
    session: Session, *, actor: Actor, email: str, display_name: str,
    password: str, role: Role,
) -> User:
    actor.require(Perm.ADMIN_USERS)
    email = email.strip().lower()
    user = session.scalar(select(User).where(User.email == email))
    if user is None:
        user = User(
            email=email,
            display_name=display_name.strip(),
            password_hash=hash_password(password),
        )
        session.add(user)
        session.flush()
    else:
        duplicate = session.scalar(
            select(Membership).where(
                Membership.user_id == user.id,
                Membership.organization_id == actor.organization_id,
                Membership.role == role,
            )
        )
        if duplicate:
            raise Conflict(f"{email} already has the {role.value} role")

    session.add(
        Membership(
            organization_id=actor.organization_id,
            user_id=user.id,
            role=role,
            is_active=True,
        )
    )
    session.flush()
    return user


def list_members(session: Session, *, actor: Actor) -> list[tuple[User, Membership]]:
    rows = session.execute(
        select(User, Membership)
        .join(Membership, Membership.user_id == User.id)
        .where(Membership.organization_id == actor.organization_id)
    ).all()
    return [(u, m) for u, m in rows]


def role_permission_matrix() -> dict[str, list[str]]:
    return {role.value: sorted(p.value for p in perms) for role, perms in ROLE_PERMISSIONS.items()}
