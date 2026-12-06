from starlette.requests import Request
from starlette.responses import JSONResponse


def _has_body(request: Request) -> bool:
    return (
        request.headers.get("content-length", "0") != "0"
        or "transfer-encoding" in request.headers
    )


async def content_type_middleware(request: Request, call_next):
    """Answer 415 when a POST or PUT body is not JSON.

    A request without a body has nothing to check. For example,
    PUT /transfers/{id}/commit sends no body.
    """
    if request.method in ("POST", "PUT") and _has_body(request):
        content_type = request.headers.get("content-type", "")
        content_type = content_type.split(";")[0].strip().lower()

        if content_type != "application/json":
            return JSONResponse(
                {"detail": "Content-Type must be application/json"},
                status_code=415,
            )

    return await call_next(request)
