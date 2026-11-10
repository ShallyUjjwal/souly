from typing import Any


class SoulyError(Exception):
    """Base application error. Carries a stable machine-readable code and a safe message.

    Raise this (or a subclass) from services/routers instead of leaking raw exceptions
    (stack traces, DB errors, file paths) back to API clients.
    """

    def __init__(self, code: str, message: str, status_code: int = 400, details: dict[str, Any] | None = None):
        self.code = code
        self.message = message
        self.status_code = status_code
        self.details = details or {}
        super().__init__(message)

    def to_response(self) -> dict[str, Any]:
        body: dict[str, Any] = {"code": self.code, "message": self.message}
        if self.details:
            body["details"] = self.details
        return {"error": body}


class NotFoundError(SoulyError):
    def __init__(self, code: str, message: str, details: dict[str, Any] | None = None):
        super().__init__(code=code, message=message, status_code=404, details=details)


class ValidationFailedError(SoulyError):
    def __init__(self, code: str, message: str, details: dict[str, Any] | None = None):
        super().__init__(code=code, message=message, status_code=422, details=details)
