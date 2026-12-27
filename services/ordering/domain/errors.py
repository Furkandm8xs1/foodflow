"""Domain exception hierarchy for the Ordering service.

Mapped by services/ordering/api/routes.py to HTTP status codes:
  ValidationError         -> 400 Bad Request
  NotFoundError           -> 404 Not Found
  ConflictError           -> 409 Conflict
  ServiceUnavailableError -> 503 Service Unavailable
"""

from __future__ import annotations


class DomainError(Exception):
    """Base domain refusal carrying a machine-readable code and user-facing message."""

    default_code: str = "DOMAIN_ERROR"

    def __init__(self, message: str, code: str | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.code = code or self.default_code


class ValidationError(DomainError):
    """Invalid input or business rule parameter violation (HTTP 400)."""

    default_code = "VALIDATION_ERROR"


class NotFoundError(DomainError):
    """Requested resource does not exist (HTTP 404)."""

    default_code = "NOT_FOUND"


class ConflictError(DomainError):
    """State or rule conflict such as duplicate email or invalid order transition (HTTP 409)."""

    default_code = "CONFLICT"


class ServiceUnavailableError(DomainError):
    """Downstream microservice (Catalog or Delivery) did not answer (HTTP 503)."""

    default_code = "SERVICE_UNAVAILABLE"
