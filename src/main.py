from fastapi import FastAPI
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.openapi.utils import get_openapi
from fastapi.responses import JSONResponse

from auth import API_KEY_HEADER, PUBLIC_PATHS, auth_middleware
from content_type import content_type_middleware
from routers.api import api_router

app = FastAPI()

app.include_router(api_router)


def custom_openapi() -> dict:
    """Add an API key scheme so Swagger UI shows an Authorize button."""
    if app.openapi_schema:
        return app.openapi_schema
    schema = get_openapi(
        title=app.title, version=app.version, routes=app.routes
    )
    schema.setdefault("components", {}).setdefault("securitySchemes", {})[
        "ApiKeyAuth"
    ] = {
        "type": "apiKey",
        "in": "header",
        "name": API_KEY_HEADER,
    }
    schema["security"] = [{"ApiKeyAuth": []}]
    # Public paths need no key, so an empty list overrides the global rule.
    for path in PUBLIC_PATHS & schema["paths"].keys():
        for operation in schema["paths"][path].values():
            operation["security"] = []
    app.openapi_schema = schema
    return schema


app.openapi = custom_openapi


@app.get("/")
def read_root():
    return {"Hello": "World"}


# Middleware added last runs first. Auth must run before the 415 check,
# so a request without an API key gets 401.
app.middleware("http")(content_type_middleware)
app.middleware("http")(auth_middleware)


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request, exc):
    # Drop "input" and "ctx": they can echo the client's payload back.
    errors = [
        {
            key: value
            for key, value in error.items()
            if key not in ("input", "ctx")
        }
        for error in exc.errors()
    ]
    messages = [error["msg"] for error in errors]

    return JSONResponse(
        status_code=422,
        content={
            "error": "; ".join(messages),
            "detail": jsonable_encoder(errors),
        },
    )


def main() -> None:
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=3000)


if __name__ == "__main__":
    main()
