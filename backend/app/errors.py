class AppError(Exception):
    """Domain error rendered as {"ok": false, "error": {...}} with the given HTTP status."""

    def __init__(self, status: int, code: str, message: str, details: dict | list | None = None):
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message
        self.details = details


def not_found(what: str, ident) -> AppError:
    return AppError(404, "not_found", f"{what} {ident} not found")


def conflict(code: str, message: str, details=None) -> AppError:
    return AppError(409, code, message, details)
