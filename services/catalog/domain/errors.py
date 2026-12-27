"""Domain exception classes for the Catalog service."""

from __future__ import annotations


class DomainError(Exception):
    """Base domain refusal carrying a readable message and machine code."""

    default_code: str = "DOMAIN_ERROR"

    def __init__(self, message: str, code: str | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.code = code or self.default_code


class ValidationError(DomainError):
    """Invalid input or business rule parameter violation (HTTP 400)."""

    default_code = "VALIDATION_ERROR"


class NotFoundError(DomainError):
    """Requested restaurant or menu item does not exist (HTTP 404)."""

    default_code = "NOT_FOUND"


class ConflictError(DomainError):
    """Domain state conflict (HTTP 409)."""

    default_code = "CONFLICT"
