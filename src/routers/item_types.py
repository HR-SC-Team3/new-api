from fastapi import APIRouter, HTTPException, Response, status

from db import get_session_factory
from models import Item as ItemModel, ItemType as ItemTypeModel
from routers.common import (
    conflict_on_integrity_error,
    get_or_404,
    parse_id,
)
from schema_validations import (
    Item as ItemSchema,
    ItemGroupCreate,
    ItemGroupInput,
    ItemType,
)

router = APIRouter(prefix="/api/v2/item_types", tags=["item_types"])


def _serialize_item_type(item_type):
    return {
        "id": item_type.id,
        "name": item_type.name,
        "description": item_type.description,
        "created_at": item_type.created_at,
        "updated_at": item_type.updated_at,
    }


@router.get("", response_model=list[ItemType])
def list_item_types():
    with get_session_factory()() as session:
        item_types = (
            session.query(ItemTypeModel).order_by(ItemTypeModel.id).all()
        )
        return [_serialize_item_type(item_type) for item_type in item_types]


@router.get("/{id}", response_model=ItemType)
def get_item_type(id: str):
    item_type_id = parse_id(id, "item type")

    with get_session_factory()() as session:
        item_type = get_or_404(
            session, ItemTypeModel, item_type_id, "item type"
        )
        return _serialize_item_type(item_type)


@router.post("", response_model=ItemType, status_code=status.HTTP_201_CREATED)
def create_item_type(data: ItemGroupCreate, response: Response):
    with get_session_factory()() as session:
        item_type = ItemTypeModel(**data.model_dump())
        session.add(item_type)

        with conflict_on_integrity_error(
            session,
            "Could not create item type because of a database constraint",
        ):
            session.commit()
            session.refresh(item_type)

        response.headers["Location"] = f"/api/v2/item_types/{item_type.id}"
        return _serialize_item_type(item_type)


@router.put("/{id}", response_model=ItemType)
def update_item_type(id: str, data: ItemGroupInput):
    item_type_id = parse_id(id, "item type")

    with get_session_factory()() as session:
        item_type = get_or_404(
            session, ItemTypeModel, item_type_id, "item type"
        )

        if data.id is not None and data.id != item_type_id:
            raise HTTPException(
                status_code=400,
                detail="The item type ID in the body must match the URL",
            )

        for field, value in data.model_dump(exclude={"id"}).items():
            setattr(item_type, field, value)

        with conflict_on_integrity_error(
            session,
            "Could not update item type because of a database constraint",
        ):
            session.commit()
            session.refresh(item_type)

        return _serialize_item_type(item_type)


@router.delete("/{id}")
def delete_item_type(id: str):
    item_type_id = parse_id(id, "item type")

    with get_session_factory()() as session:
        item_type = get_or_404(
            session, ItemTypeModel, item_type_id, "item type"
        )

        with conflict_on_integrity_error(
            session,
            "Cannot delete item type because items still reference it",
        ):
            session.delete(item_type)
            session.commit()

        return {"detail": "Item type deleted successfully"}


@router.get("/{id}/items", response_model=list[ItemSchema], tags=["items"])
def list_item_type_items(id: str):
    item_type_id = parse_id(id, "item type")

    with get_session_factory()() as session:
        get_or_404(session, ItemTypeModel, item_type_id, "item type")

        return (
            session.query(ItemModel)
            .filter(ItemModel.item_type_id == item_type_id)
            .order_by(ItemModel.id)
            .all()
        )
