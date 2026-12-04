"""Helpers that every resource router shares."""

from contextlib import contextmanager

from fastapi import HTTPException, Request
from sqlalchemy.exc import IntegrityError

from schema_validations import MAX_INT32


def require_json_content_type(request: Request) -> None:
    if request.method not in ("POST", "PUT"):
        return

    content_type = request.headers.get("content-type", "")
    content_type = content_type.split(";")[0].strip().lower()

    if content_type != "application/json":
        raise HTTPException(
            status_code=415,
            detail="Content-Type must be application/json",
        )


def parse_id(id: str, name: str) -> int:
    """Return the path id as an int, or raise 400.

    `name` is the resource name in the error message, e.g. "item group".
    """
    try:
        parsed = int(id)
    except ValueError:
        raise HTTPException(
            status_code=400, detail=f"Invalid {name} ID"
        ) from None

    if not 1 <= parsed <= MAX_INT32:
        raise HTTPException(status_code=400, detail=f"Invalid {name} ID")

    return parsed


def get_or_404(session, model, row_id: int, name: str):
    row = session.get(model, row_id)

    if row is None:
        raise HTTPException(
            status_code=404, detail=f"{name.capitalize()} not found"
        )

    return row


@contextmanager
def conflict_on_integrity_error(session, detail: str):
    """Roll back and answer 409 when the database rejects the write."""
    try:
        yield
    except IntegrityError:
        session.rollback()
        raise HTTPException(status_code=409, detail=detail) from None
