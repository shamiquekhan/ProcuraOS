"""Domain errors.

Every error carries a stable machine-readable ``code``. API handlers map these
to HTTP responses; business logic never raises bare ``Exception`` for a
foreseeable failure.
"""

from __future__ import annotations

from typing import Any


class ProcuraError(Exception):
    code = "internal_error"
    status_code = 500

    def __init__(self, message: str, **details: Any) -> None:
        super().__init__(message)
        self.message = message
        self.details = details

    def to_dict(self) -> dict[str, Any]:
        return {"code": self.code, "message": self.message, "details": self.details}


class NotFound(ProcuraError):
    code = "not_found"
    status_code = 404


class InvalidTransition(ProcuraError):
    """Raised when a state machine is asked to make an illegal move."""

    code = "invalid_transition"
    status_code = 409


class PermissionDenied(ProcuraError):
    code = "permission_denied"
    status_code = 403


class AuthenticationRequired(ProcuraError):
    code = "authentication_required"
    status_code = 401


class ValidationFailed(ProcuraError):
    code = "validation_failed"
    status_code = 422


class Conflict(ProcuraError):
    code = "conflict"
    status_code = 409


class ApprovalRequired(ProcuraError):
    """A high-impact action was attempted without a valid approval."""

    code = "approval_required"
    status_code = 409


class SeparationOfDutiesViolation(PermissionDenied):
    code = "separation_of_duties"


class VersionMismatch(Conflict):
    """Optimistic concurrency failure: the object changed under the caller."""

    code = "version_mismatch"


class ExtractionFailed(ProcuraError):
    code = "extraction_failed"
    status_code = 422


class UnsupportedDocument(ProcuraError):
    code = "unsupported_document"
    status_code = 415


class UploadTooLarge(ProcuraError):
    code = "upload_too_large"
    status_code = 413
