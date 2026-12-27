"""Domain errors of the Delivery service.

The domain speaks in its own words (exceptions); it knows nothing about HTTP.
The API tier maps these to 400 / 404 / 409 / 503 in ONE place (ErrorMapper):
  ValidationError         -> 400 Bad Request
  NotFoundError           -> 404 Not Found
  ConflictError           -> 409 Conflict
  ServiceUnavailableError -> 503 Service Unavailable

Machine codes (VALIDATION_ERROR, NOT_FOUND, ...) are the same in all three
services, as the API contract's error envelope requires.
"""

from __future__ import annotations


class DomainError(Exception):
    """Base class of every failure the Delivery domain can report."""

    default_code: str = "DOMAIN_ERROR"

    def __init__(self, message: str, code: str | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.code = code or self.default_code


class ValidationError(DomainError):
    """Invalid input or rule parameter (HTTP 400)."""

    default_code = "VALIDATION_ERROR"


class NotFoundError(DomainError):
    """Unknown courier (HTTP 404)."""

    default_code = "NOT_FOUND"


class ConflictError(DomainError):
    """Valid request that violates a business rule right now (HTTP 409)."""

    default_code = "CONFLICT"


class ServiceUnavailableError(DomainError):
    """Ordering did not answer (HTTP 503)."""

    default_code = "SERVICE_UNAVAILABLE"
