"""Security helpers: password hashing, tokens, hashing of business keys."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from hashlib import sha256, pbkdf2_hmac
from hmac import compare_digest
from secrets import token_bytes
from typing import Any

from jose import JWTError, jwt

from .config import get_settings
from .errors import AuthenticationRequired

_PBKDF2_ROUNDS = 260_000
_ALGORITHM = "HS256"


def hash_password(password: str) -> str:
    if len(password) < 10:
        from .errors import ValidationFailed

        raise ValidationFailed("password must be at least 10 characters")
    salt = token_bytes(16)
    digest = pbkdf2_hmac("sha256", password.encode(), salt, _PBKDF2_ROUNDS)
    return f"pbkdf2_sha256${_PBKDF2_ROUNDS}${salt.hex()}${digest.hex()}"


def verify_password(password: str, encoded: str) -> bool:
    try:
        algo, rounds, salt_hex, digest_hex = encoded.split("$")
    except ValueError:
        return False
    if algo != "pbkdf2_sha256":
        return False
    candidate = pbkdf2_hmac(
        "sha256", password.encode(), bytes.fromhex(salt_hex), int(rounds)
    )
    return compare_digest(candidate.hex(), digest_hex)


def create_access_token(*, user_id: str, organization_id: str) -> str:
    settings = get_settings()
    now = datetime.now(UTC)
    payload: dict[str, Any] = {
        "sub": user_id,
        "org": organization_id,
        "iat": int(now.timestamp()),
        "exp": int(
            (now + timedelta(seconds=settings.access_token_ttl_seconds)).timestamp()
        ),
    }
    return jwt.encode(payload, settings.secret_key, algorithm=_ALGORITHM)


def decode_access_token(token: str) -> tuple[str, str]:
    settings = get_settings()
    try:
        payload = jwt.decode(token, settings.secret_key, algorithms=[_ALGORITHM])
    except JWTError as exc:
        raise AuthenticationRequired("invalid or expired token") from exc
    user_id = payload.get("sub")
    org_id = payload.get("org")
    if not user_id or not org_id:
        raise AuthenticationRequired("token is missing subject claims")
    return user_id, org_id


def content_hash(data: bytes) -> str:
    """SHA-256 of a document body. Used for duplicate-document detection."""
    return sha256(data).hexdigest()


def normalise_business_key(value: str) -> str:
    """Canonical form of an invoice number / PO number for uniqueness checks.

    Suppliers write ``INV-001``, ``inv 001`` and ``Inv.001`` for the same
    document. Collapsing separators and case lets the database uniqueness
    constraint catch what fuzzy matching would otherwise miss.
    """
    return "".join(ch for ch in value.upper() if ch.isalnum())


def hash_bank_account(account_number: str) -> str:
    """Store only a hash of bank details; the plaintext never persists."""
    return sha256(account_number.strip().encode()).hexdigest()
