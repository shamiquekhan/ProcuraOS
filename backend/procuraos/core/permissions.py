"""Organisation scoping and role-based access control.

Two rules hold everywhere:

1. Every repository query filters by ``organization_id``. The scope object is
   the only way to reach a repository, so "forgetting" the filter is not a
   thing a caller can do accidentally.
2. Separation of duties is enforced here, not in the UI. A user who created a
   request cannot approve it; a user who proposed an award cannot approve it.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from uuid import UUID

from .errors import AuthenticationRequired, PermissionDenied, SeparationOfDutiesViolation


class Role(StrEnum):
    REQUESTER = "REQUESTER"
    PROCUREMENT_OFFICER = "PROCUREMENT_OFFICER"
    APPROVER = "APPROVER"
    RECEIVING_OFFICER = "RECEIVING_OFFICER"
    FINANCE_REVIEWER = "FINANCE_REVIEWER"
    ORG_ADMIN = "ORG_ADMIN"
    AUDITOR = "AUDITOR"


# Permissions are coarse action names. Endpoint handlers assert on them.
class Perm(StrEnum):
    REQUEST_CREATE = "request:create"
    REQUEST_READ = "request:read"
    REQUEST_SUBMIT = "request:submit"
    REQUEST_DECIDE = "request:decide"
    SUPPLIER_READ = "supplier:read"
    SUPPLIER_WRITE = "supplier:write"
    SUPPLIER_SEARCH = "supplier:search"
    RFQ_CREATE = "rfq:create"
    RFQ_READ = "rfq:read"
    QUOTE_UPLOAD = "quote:upload"
    QUOTE_REVIEW = "quote:review"
    COMPARISON_RUN = "comparison:run"
    COMPARISON_READ = "comparison:read"
    AWARD_PROPOSE = "award:propose"
    AWARD_DECIDE = "award:decide"
    PO_CREATE = "po:create"
    PO_READ = "po:read"
    RECEIPT_CREATE = "receipt:create"
    INVOICE_UPLOAD = "invoice:upload"
    INVOICE_READ = "invoice:read"
    INVOICE_REVIEW = "invoice:review"
    INVOICE_DECIDE = "invoice:decide"
    LEDGER_POST = "ledger:post"
    LEDGER_READ = "ledger:read"
    ANALYTICS_READ = "analytics:read"
    ADMIN_USERS = "admin:users"
    ADMIN_POLICY = "admin:policy"
    AUDIT_READ = "audit:read"


ROLE_PERMISSIONS: dict[Role, frozenset[Perm]] = {
    Role.REQUESTER: frozenset({
        Perm.REQUEST_CREATE, Perm.REQUEST_READ, Perm.REQUEST_SUBMIT,
        Perm.SUPPLIER_READ, Perm.RFQ_READ, Perm.PO_READ, Perm.INVOICE_READ,
    }),
    Role.PROCUREMENT_OFFICER: frozenset({
        Perm.REQUEST_READ, Perm.SUPPLIER_READ, Perm.SUPPLIER_WRITE,
        Perm.SUPPLIER_SEARCH, Perm.RFQ_CREATE, Perm.RFQ_READ,
        Perm.QUOTE_UPLOAD, Perm.QUOTE_REVIEW, Perm.COMPARISON_RUN,
        Perm.COMPARISON_READ, Perm.AWARD_PROPOSE, Perm.PO_CREATE,
        Perm.PO_READ, Perm.INVOICE_READ, Perm.ANALYTICS_READ,
    }),
    Role.APPROVER: frozenset({
        Perm.REQUEST_READ, Perm.REQUEST_DECIDE, Perm.SUPPLIER_READ, Perm.RFQ_READ,
        Perm.COMPARISON_READ, Perm.AWARD_DECIDE, Perm.PO_READ,
        Perm.INVOICE_READ, Perm.INVOICE_DECIDE, Perm.ANALYTICS_READ,
        Perm.AUDIT_READ,
    }),
    Role.RECEIVING_OFFICER: frozenset({
        Perm.PO_READ, Perm.RECEIPT_CREATE, Perm.REQUEST_READ, Perm.SUPPLIER_READ,
    }),
    Role.FINANCE_REVIEWER: frozenset({
        Perm.INVOICE_READ, Perm.INVOICE_UPLOAD, Perm.INVOICE_REVIEW, Perm.INVOICE_DECIDE,
        Perm.LEDGER_POST, Perm.LEDGER_READ, Perm.PO_READ, Perm.SUPPLIER_READ,
        Perm.REQUEST_READ, Perm.ANALYTICS_READ,
    }),
    Role.ORG_ADMIN: frozenset(Perm),  # every permission
    Role.AUDITOR: frozenset({
        Perm.REQUEST_READ, Perm.SUPPLIER_READ, Perm.RFQ_READ,
        Perm.COMPARISON_READ, Perm.PO_READ, Perm.INVOICE_READ,
        Perm.LEDGER_READ, Perm.ANALYTICS_READ, Perm.AUDIT_READ,
    }),
}

# Roles that may never be combined on one membership for a high-impact action.
MUTUALLY_EXCLUSIVE_FOR_APPROVAL: dict[Perm, set[Role]] = {
    Perm.AWARD_DECIDE: {Role.PROCUREMENT_OFFICER},
}


@dataclass(frozen=True, slots=True)
class Actor:
    """The authenticated principal, already resolved to one organisation."""

    user_id: UUID
    organization_id: UUID
    email: str
    roles: frozenset[Role]

    def has(self, perm: Perm) -> bool:
        return any(perm in ROLE_PERMISSIONS[r] for r in self.roles)

    def require(self, perm: Perm) -> None:
        if not self.has(perm):
            held = ", ".join(sorted(role.value for role in self.roles))
            raise PermissionDenied(
                f"your role ({held}) does not grant {perm.value}"
            )

    def is_admin(self) -> bool:
        return Role.ORG_ADMIN in self.roles

    def assert_not_self(self, actor_id: UUID, *, action: str) -> None:
        """Separation of duties: you cannot approve your own high-impact action."""
        if actor_id == self.user_id:
            raise SeparationOfDutiesViolation(
                f"you cannot {action} an object you created or proposed"
            )


def resolve_actor(*, user_id: UUID, organization_id: UUID, email: str,
                  roles: frozenset[Role]) -> Actor:
    if not roles:
        raise AuthenticationRequired("user has no role in this organisation")
    return Actor(user_id=user_id, organization_id=organization_id, email=email, roles=roles)
