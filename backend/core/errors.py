"""Exceptions that the API layer turns into clean JSON error responses."""
from __future__ import annotations


class ApiError(Exception):
    status = 400

    def __init__(self, message: str, details: list | None = None, status: int | None = None):
        super().__init__(message)
        self.message = message
        self.details = details or []
        if status:
            self.status = status


class Unauthorized(ApiError):
    status = 401


class Forbidden(ApiError):
    status = 403


class NotFound(ApiError):
    status = 404


class Conflict(ApiError):
    status = 409


class ValidationError(ApiError):
    """One or more input fields are invalid. ``errors`` maps field name -> message."""
    status = 422

    def __init__(self, errors: dict[str, str] | str):
        if isinstance(errors, str):
            errors = {"_": errors}
        details = [{"field": k, "message": v} for k, v in errors.items()]
        values = list(errors.values())
        message = values[0] if len(values) == 1 else f"{len(values)} problems found: " + " | ".join(values[:3]) + (" ..." if len(values) > 3 else "")
        super().__init__(message, details)
        self.errors = errors
