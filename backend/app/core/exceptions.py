from typing import Any


class AppError(Exception):
    def __init__(
        self,
        message: str,
        code: str = "BAD_REQUEST",
        status_code: int = 400,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.code = code
        self.status_code = status_code
        self.details = details or {}


class NotFoundError(AppError):
    def __init__(self, message: str = "Resource not found.", code: str = "NOT_FOUND") -> None:
        super().__init__(message=message, code=code, status_code=404)


class UnauthorizedError(AppError):
    def __init__(self, message: str = "Authentication required.", code: str = "UNAUTHORIZED") -> None:
        super().__init__(message=message, code=code, status_code=401)


class ForbiddenError(AppError):
    def __init__(self, message: str = "You do not have permission to perform this action.", code: str = "FORBIDDEN") -> None:
        super().__init__(message=message, code=code, status_code=403)


class ConflictError(AppError):
    def __init__(self, message: str = "Conflict with current resource state.", code: str = "CONFLICT", details: dict[str, Any] | None = None) -> None:
        super().__init__(message=message, code=code, status_code=409, details=details)


class ValidationError(AppError):
    def __init__(self, message: str = "Invalid request.", code: str = "VALIDATION_ERROR", details: dict[str, Any] | None = None) -> None:
        super().__init__(message=message, code=code, status_code=422, details=details)


class PlanLimitError(AppError):
    def __init__(self, message: str = "Subscription plan limit reached.", code: str = "PLAN_LIMIT_EXCEEDED", details: dict[str, Any] | None = None) -> None:
        super().__init__(message=message, code=code, status_code=403, details=details)
