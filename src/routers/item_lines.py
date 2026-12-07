from fastapi import APIRouter, HTTPException, Response, status

from db import get_session_factory
from models import (
    Item as ItemModel,
    ItemLine as ItemLineModel,
)
from routers.common import (
    conflict_on_integrity_error,
    get_or_404,
    parse_id,
)
from schema_validations import (
    Item as ItemSchema,
    ItemLine as ItemLineSchema,
    ItemLineCreate,
    ItemLineInput,
)

router = APIRouter(
    prefix="/api/v1/item_lines",
    tags=["item_lines"],
)

@router.get("", response_model=list[ItemLineSchema])
def list_item_lines():
    with get_session_factory()() as session:
        return session.query(ItemLineModel).order_by(ItemLineModel.id).all()


@router.get("/{id}", response_model=ItemLineSchema)
def get_item_line(id: str):
    item_line_id = parse_id(id, "item line")

    with get_session_factory()() as session:
        return get_or_404(session, ItemLineModel, item_line_id, "item line")

@router.post(
    "", status_code=status.HTTP_201_CREATED, response_model=ItemLineSchema
)
def create_item_line(data: ItemLineCreate, response: Response):
    with get_session_factory()() as session:
        item_line = ItemLineModel(**data.model_dump())
        session.add(item_line)

        with conflict_on_integrity_error(
            session,
            "An item line with this name already exists"
        ):
            session.commit()
            session.refresh(item_line)

        response.headers["Location"] = f"/api/v1/item_lines/{item_line.id}"

        return item_line

@router.put("/{id}", response_model=ItemLineSchema)
def update_item_line(id: str, data: ItemLineInput):
    item_line_id = parse_id(id, "item line")

    with get_session_factory()() as session:
        item_line = get_or_404(
            session, ItemLineModel, item_line_id, "item line"
        )

        if data.id is not None and data.id != item_line_id:
            raise HTTPException(
                status_code=400,
                detail="The item line ID in the body must match the URL",
            )

        for field, value in data.model_dump(exclude={"id"}).items():
            setattr(item_line, field, value)

        with conflict_on_integrity_error(
            session,
            "Could not update item line because of a database constraint",
        ):
            session.commit()
            session.refresh(item_line)

        return item_line

@router.delete("/{id}")
def delete_item_line(id: str):
    item_line_id = parse_id(id, "item line")

    with get_session_factory()() as session:
        item_line = get_or_404(
            session, ItemLineModel, item_line_id, "item line"
        )

        with conflict_on_integrity_error(
            session,
            "Cannot delete item line because items still reference it",
        ):
            session.delete(item_line)
            session.commit()

        return {"detail": "Item line deleted successfully"}

@router.get("/{id}/items", response_model=list[ItemSchema], tags=["items"])
def list_item_line_items(id: str):
    item_line_id = parse_id(id, "item line")

    with get_session_factory()() as session:
        get_or_404(session, ItemLineModel, item_line_id, "item line")

        return (
            session.query(ItemModel)
            .filter(ItemModel.item_line_id == item_line_id)
            .order_by(ItemModel.id)
            .all()
        )
