"""One error format for every failure (M1, section 6.3):

    {"error": {"code": "SPACE_UNAVAILABLE", "message": "...", "details": {}}}

This module has no FastAPI import, so the service layer can use it alone.
"""
from __future__ import annotations


def error_body(code: str, message: str, details: dict | None = None) -> dict:
    return {"error": {"code": code, "message": message, "details": details or {}}}


class ApiError(Exception):
    """A rejection the client can interpret. Raised inside an operation, it is
    recorded as outcome REJECTED and replayed for retries (M1 6.4, point 5)."""

    def __init__(self, status: int, code: str, message: str, details: dict | None = None):
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message
        self.details = details or {}

    def body(self) -> dict:
        return error_body(self.code, self.message, self.details)


def validation_error(fields: dict[str, str], message: str = "Some fields are invalid.") -> ApiError:
    return ApiError(422, "VALIDATION_ERROR", message, {"fields": fields})
