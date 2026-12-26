from typing import Any

from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse

from app.core.cost_visibility import redact


def success_response(
    data: Any = None,
    message: str = "Success",
    status_code: int = 200
):
    return JSONResponse(
        status_code=status_code,
        content=redact(jsonable_encoder({
            "success": True,
            "message": message,
            "data": data
        }))
    )


def paginated_response(
    items: list,
    total: int,
    page: int,
    page_size: int,
    message: str = "Success",
    summary: dict | None = None,
):
    return JSONResponse(
        status_code=200,
        content=redact(jsonable_encoder({
            "success": True,
            "message": message,
            "data": {
                "items": items,
                "total": total,
                "page": page,
                "page_size": page_size,
                "total_pages": -(-total // page_size) if page_size else 0,
                **({"summary": summary} if summary is not None else {}),
            }
        }))
    )


def error_response(
    message: str,
    status_code: int = 400,
    errors: Any = None,
    *,
    code: str | None = None,
    field_errors: dict[str, list[str]] | None = None,
    headers: dict[str, str] | None = None,
    request_id: str | None = None,
):
    """The one error envelope. `message` (and its copy in `detail`, which older clients read first) is always safe to show
    a person; `code` is stable for programs; `field_errors` maps a field to its messages; `request_id` lets support find the
    request in the logs. Existing keys (success, message, errors) are unchanged."""
    from app.core.logging import request_id_var

    return JSONResponse(
        status_code=status_code,
        headers=headers,
        content=jsonable_encoder({
            "success": False,
            "message": message,
            "detail": message,
            "errors": errors,
            "code": code or default_error_code(status_code),
            "field_errors": field_errors or None,
            "request_id": request_id or request_id_var.get(),
        })
    )


def default_error_code(status_code: int) -> str:
    return {
        400: "BUSINESS_RULE", 401: "UNAUTHENTICATED", 403: "PERMISSION_DENIED", 404: "NOT_FOUND", 405: "NOT_ALLOWED",
        409: "CONFLICT", 413: "TOO_LARGE", 422: "VALIDATION_ERROR", 429: "RATE_LIMITED",
    }.get(status_code, "SERVER_ERROR" if status_code >= 500 else "BUSINESS_RULE")