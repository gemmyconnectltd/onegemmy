from fastapi import Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import IntegrityError
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.core.error_messages import integrity_message, summarise_validation
from app.core.logging import get_logger
from app.core.response import error_response

log = get_logger("exceptions")


class AppError(Exception):
    """A failure the person can understand. `code` is the stable category for programs (default: from the status);
    `field_errors` ties messages to the fields that caused them."""

    status_code: int = status.HTTP_400_BAD_REQUEST
    detail: str = "We couldn't complete this request."
    code: str | None = None

    def __init__(self, detail: str | None = None, status_code: int | None = None, *, code: str | None = None,
                 field_errors: dict[str, list[str]] | None = None):
        self.detail = detail or self.detail
        self.status_code = status_code or self.status_code
        if code:
            self.code = code
        self.field_errors = field_errors


class NotFoundError(AppError):
    status_code = status.HTTP_404_NOT_FOUND
    detail = "We couldn't find that record. It may have been removed, or you may not have access to it."


class ConflictError(AppError):
    status_code = status.HTTP_409_CONFLICT
    detail = "Resource already exists"


class PriceChangedError(ConflictError):
    """The till's prices differ from the server's: refused with the corrected lines (in `errors`) for the till to show."""

    detail = "The prices changed"
    code = "PRICE_CHANGED"

    def __init__(self, detail: str | None = None, errors=None):
        super().__init__(detail)
        self.errors = errors


class UnauthorizedError(AppError):
    status_code = status.HTTP_401_UNAUTHORIZED
    detail = "Not authenticated"


class ForbiddenError(AppError):
    status_code = status.HTTP_403_FORBIDDEN
    detail = "You don't have permission to do this. Ask your administrator if you need access."


class ValidationError(AppError):
    status_code = status.HTTP_422_UNPROCESSABLE_CONTENT
    detail = "Please check the highlighted details and try again."


class ApprovalRequiredError(AppError):
    """The change is real but this person may not make it themselves: it has to be requested and approved."""

    status_code = status.HTTP_409_CONFLICT
    detail = "This change needs approval"
    code = "APPROVAL_REQUIRED"


class QuotaExceededError(AppError):
    status_code = status.HTTP_429_TOO_MANY_REQUESTS
    detail = "Usage limit exceeded"


async def app_error_handler(request: Request, exc: AppError) -> JSONResponse:
    log.warning(
        "app.error",
        extra={"_extra_fields": {
            "status_code": exc.status_code,
            "detail": exc.detail,
            "path": request.url.path,
            "method": request.method,
        }},
    )
    rewrite = getattr(request.state, "rewrite_message", None)  # a module's own words (e.g. manufacturing's industry words), set by its routes
    detail = rewrite(exc.detail) if callable(rewrite) and isinstance(exc.detail, str) else exc.detail
    return error_response(message=detail, status_code=exc.status_code, errors=getattr(exc, "errors", None),
                          code=exc.code, field_errors=getattr(exc, "field_errors", None))


async def request_validation_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
    """Invalid input -> one readable summary plus a message per field. FastAPI's default sent pydantic's raw list
    ("Field required, Input should be greater than 0") with no field names."""
    summary, fields, flat = summarise_validation(list(exc.errors()))
    log.info("request.invalid", extra={"_extra_fields": {"path": request.url.path, "fields": list(fields)}})
    return error_response(message=summary, status_code=422, errors=flat, code="VALIDATION_ERROR", field_errors=fields)


async def integrity_error_handler(request: Request, exc: IntegrityError) -> JSONResponse:
    """A database constraint the service didn't check first (a duplicate code, a removed linked record) is the
    person's to fix, not a server failure: answer with what conflicts, never the SQL or the other record's values."""
    status_code, code, message, fields = integrity_message(exc)
    log.warning("app.integrity_error", extra={"_extra_fields": {
        "path": request.url.path, "method": request.method, "code": code, "detail": str(getattr(exc, "orig", exc))[:500],
    }})
    return error_response(message=message, status_code=status_code, code=code, field_errors=fields)


async def http_exception_handler(request: Request, exc: StarletteHTTPException) -> JSONResponse:
    """Framework errors (unknown route, wrong method) in the same envelope, with readable words."""
    words = {404: "We couldn't find what you were looking for.", 405: "This action isn't available here.",
             401: "Please sign in again.", 403: "You don't have permission to do this."}
    detail = exc.detail if isinstance(exc.detail, str) and exc.detail not in {"Not Found", "Method Not Allowed", "Forbidden", "Unauthorized"} else words.get(exc.status_code, "We couldn't complete this request.")
    return error_response(message=detail, status_code=exc.status_code, headers=getattr(exc, "headers", None))


async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    """Catches anything AppError doesn't (DB errors, bugs, etc). Without this,
    FastAPI/Starlette falls through to its default handler, which in debug
    mode returns the full traceback — file paths, SQL, table/column names —
    to whoever sent the request. Always log the real detail server-side and
    only ever return a generic message to the client.
    """
    log.exception(
        "app.unhandled_error",
        extra={"_extra_fields": {
            "path": request.url.path,
            "method": request.method,
            "exception_type": type(exc).__name__,
        }},
    )
    from app.core.logging import request_id_var

    req_id = request_id_var.get() or getattr(request.state, "request_id", None)
    ref = (req_id or "")[:8]
    tail = f" If it keeps happening, contact support and quote reference {ref}." if ref else " If it keeps happening, contact support."
    return error_response(
        message="We couldn't complete your request because of a problem on our side. Please try again." + tail,
        status_code=500, code="SERVER_ERROR", request_id=req_id,
    )
