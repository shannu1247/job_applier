"""Domain errors that routers turn into HTTP responses."""

from typing import Any


class AppError(Exception):
    status_code = 400

    def __init__(self, detail: str, **extra: Any) -> None:
        super().__init__(detail)
        self.detail = detail
        self.extra = extra


class NotFoundError(AppError):
    status_code = 404


class ConflictError(AppError):
    status_code = 409


class InvalidStateError(AppError):
    """The action is not allowed in the record's current state."""

    status_code = 409
