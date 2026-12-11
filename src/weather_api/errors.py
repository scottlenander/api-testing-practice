"""Error type and handlers that give every error response the same shape.

Every error body looks like::

    {"error": {"code": "location_not_found", "message": "...", "details": [...]}}
"""

from typing import Any

from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException


class ApiError(Exception):
    """An error that maps directly to an HTTP error response.

    Attributes:
        status_code: HTTP status code to return.
        code: Machine-readable error code.
        message: Human-readable description.
        details: Optional extra information.
    """

    def __init__(
        self, status_code: int, code: str, message: str, details: list[Any] | None = None
    ) -> None:
        """Initialise the error.

        Args:
            status_code: HTTP status code to return.
            code: Machine-readable error code.
            message: Human-readable description.
            details: Optional extra information.
        """
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message
        self.details = details


def _body(code: str, message: str, details: list[Any] | None = None) -> dict[str, Any]:
    """Build the standard error body.

    Args:
        code: Machine-readable error code.
        message: Human-readable description.
        details: Optional extra information.

    Returns:
        The JSON-serialisable error body.
    """
    error: dict[str, Any] = {"code": code, "message": message}
    if details:
        error["details"] = details
    return {"error": error}


def validation_error(message: str, field: str) -> ApiError:
    """Create a 422 error for an invalid query parameter.

    Args:
        message: Human-readable description.
        field: Name of the offending query parameter.

    Returns:
        The error, ready to raise.
    """
    return ApiError(422, "validation_error", message, [{"loc": ["query", field], "msg": message}])


def register_error_handlers(app: FastAPI) -> None:
    """Attach the handlers that render errors in the standard shape.

    Args:
        app: The application to configure.
    """

    @app.exception_handler(ApiError)
    async def _api_error(_: Request, exc: ApiError) -> JSONResponse:
        return JSONResponse(
            _body(exc.code, exc.message, exc.details), status_code=exc.status_code
        )

    @app.exception_handler(RequestValidationError)
    async def _validation(_: Request, exc: RequestValidationError) -> JSONResponse:
        details = [
            {"loc": list(err.get("loc", ())), "msg": err.get("msg", "")} for err in exc.errors()
        ]
        return JSONResponse(
            jsonable_encoder(_body("validation_error", "Request parameters are invalid.", details)),
            status_code=422,
        )

    @app.exception_handler(StarletteHTTPException)
    async def _http(_: Request, exc: StarletteHTTPException) -> JSONResponse:
        codes = {404: "not_found", 405: "method_not_allowed"}
        return JSONResponse(
            _body(codes.get(exc.status_code, "http_error"), str(exc.detail)),
            status_code=exc.status_code,
            headers=getattr(exc, "headers", None),
        )
