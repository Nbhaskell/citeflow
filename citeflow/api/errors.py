"""One error shape for the whole API: {"error": {"code", "message", "request_id"}}.

Messages name fields, rules and ids only. They never hold document text, a model reply, a value
that was sent or a stack trace. Anything unexpected becomes a plain 500, logged by type only.
"""

import logging
import re
import uuid
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from starlette.exceptions import HTTPException as StarletteHTTPException

from citeflow.db.repository import InvalidProposal, NotFound
from citeflow.export import NothingToExport
from citeflow.statemachine import IllegalTransition

log = logging.getLogger("citeflow.api")

_SAFE_ID = re.compile(r"^[A-Za-z0-9._-]{8,64}$")


class ErrorBody(BaseModel):
    code: str
    message: str
    request_id: str
    details: dict[str, Any] | None = None


class ErrorResponse(BaseModel):
    error: ErrorBody


class ApiError(Exception):
    """A refusal that a route raises on purpose."""

    def __init__(self, status: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message


def new_request_id(incoming: str | None = None) -> str:
    """The caller's X-Request-ID when it is a plain token, otherwise a new one."""
    if incoming and _SAFE_ID.match(incoming):
        return incoming
    return uuid.uuid4().hex[:16]


def request_id_of(request: Request) -> str:
    return getattr(request.state, "request_id", None) or new_request_id()


def error_response(
    request: Request, status: int, code: str, message: str, details: dict[str, Any] | None = None
) -> JSONResponse:
    body = ErrorBody(code=code, message=message, request_id=request_id_of(request), details=details)
    return JSONResponse(
        {"error": body.model_dump(exclude_none=True)},
        status_code=status,
        headers={"X-Request-ID": body.request_id},
    )


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(ApiError)
    async def api_error(request: Request, error: ApiError) -> JSONResponse:
        return error_response(request, error.status, error.code, error.message)

    @app.exception_handler(NotFound)
    async def not_found(request: Request, error: NotFound) -> JSONResponse:
        return error_response(request, 404, "not_found", "No item with that id.")

    @app.exception_handler(InvalidProposal)
    async def invalid_proposal(request: Request, error: InvalidProposal) -> JSONResponse:
        return error_response(request, 422, "invalid_proposal", str(error))

    @app.exception_handler(IllegalTransition)
    async def illegal(request: Request, error: IllegalTransition) -> JSONResponse:
        return error_response(request, 409, "illegal_transition", str(error))

    @app.exception_handler(NothingToExport)
    async def nothing(request: Request, error: NothingToExport) -> JSONResponse:
        return error_response(request, 409, "nothing_to_export", str(error))

    @app.exception_handler(RequestValidationError)
    async def invalid(request: Request, error: RequestValidationError) -> JSONResponse:
        # The names of the fields that failed, never the values sent.
        where = sorted(
            {".".join(str(p) for p in e["loc"][1:]) or str(e["loc"][0]) for e in error.errors()}
        )
        return error_response(
            request, 422, "invalid_request", "The request is not valid.", {"fields": where}
        )

    @app.exception_handler(StarletteHTTPException)
    async def http_error(request: Request, error: StarletteHTTPException) -> JSONResponse:
        code = {404: "not_found", 405: "method_not_allowed"}.get(error.status_code, "http_error")
        message = "That address does not exist." if error.status_code == 404 else "Not allowed."
        return error_response(request, error.status_code, code, message)

    @app.exception_handler(Exception)
    async def unexpected(request: Request, error: Exception) -> JSONResponse:
        log.error("request %s: unexpected %s", request_id_of(request), type(error).__name__)
        return error_response(request, 500, "internal_error", "Something went wrong on our side.")
