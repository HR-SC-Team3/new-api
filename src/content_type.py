import json

from starlette.requests import Request
from starlette.responses import JSONResponse


async def _has_body(request: Request) -> bool:
    if request.headers.get("content-length", "0") != "0":
        return True

    # A chunked request can still be empty, so look at the body. Starlette
    # keeps the bytes it read, and the route gets them again.
    if "transfer-encoding" in request.headers:
        return bool(await request.body())

    return False


async def content_type_middleware(request: Request, call_next):
    """Answer 415 when a POST or PUT body is not JSON, 422 when it is broken.

    A request without a body has nothing to check. For example,
    PUT /transfers/{id}/commit sends no body.
    """
    if request.method in ("POST", "PUT") and await _has_body(request):
        content_type = request.headers.get("content-type", "")
        content_type = content_type.split(";")[0].strip().lower()

        if content_type != "application/json":
            return JSONResponse(
                {"detail": "Content-Type must be application/json"},
                status_code=415,
            )

        # shortcut: the body is parsed twice (here and in the route). Fine for
        # small bodies. Upgrade if a route accepts large uploads.
        try:
            json.loads(await request.body())
        except ValueError:
            # Same shape as the 422 handler in main.py. No parser details.
            return JSONResponse(
                {
                    "error": "JSON decode error",
                    "detail": [
                        {
                            "type": "json_invalid",
                            "loc": ["body"],
                            "msg": "JSON decode error",
                        }
                    ],
                },
                status_code=422,
            )

    return await call_next(request)
