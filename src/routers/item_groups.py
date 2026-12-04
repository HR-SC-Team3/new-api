from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy.exc import IntegrityError

from db import get_session_factory
from models import Item as ItemModel
from models import ItemGroup as ItemGroupModel
from routers.items import require_json_content_type
from schema_validations import (
    MAX_INT32,
    ItemGroupCreate,
    ItemGroupInput,
)
from schema_validations import (
    Item as ItemSchema,
)
from schema_validations import (
    ItemGroup as ItemGroupSchema,
)

router = APIRouter(
    prefix="/api/v1/item_groups",
    tags=["item_groups"],
    dependencies=[Depends(require_json_content_type)],
)


def parse_id(id: str) -> int:
    try:
        item_group_id = int(id)
    except ValueError:
        raise HTTPException(
            status_code=400, detail="Invalid item group ID"
        ) from None

    if not 1 <= item_group_id <= MAX_INT32:
        raise HTTPException(status_code=400, detail="Invalid item group ID")

    return item_group_id


def get_or_404(session, item_group_id: int) -> ItemGroupModel:
    item_group = session.get(ItemGroupModel, item_group_id)

    if item_group is None:
        raise HTTPException(status_code=404, detail="Item group not found")

    return item_group


@router.get("", response_model=list[ItemGroupSchema])
def list_item_groups():
    with get_session_factory()() as session:
        return session.query(ItemGroupModel).order_by(ItemGroupModel.id).all()


@router.get("/{id}", response_model=ItemGroupSchema)
def get_item_group(id: str):
    item_group_id = parse_id(id)

    with get_session_factory()() as session:
        return get_or_404(session, item_group_id)


@router.post(
    "", response_model=ItemGroupSchema, status_code=status.HTTP_201_CREATED
)
def create_item_group(data: ItemGroupCreate, response: Response):
    with get_session_factory()() as session:
        item_group = ItemGroupModel(**data.model_dump())

        session.add(item_group)
        session.commit()
        session.refresh(item_group)

        response.headers["Location"] = f"/api/v1/item_groups/{item_group.id}"

        return item_group


@router.put("/{id}", response_model=ItemGroupSchema)
def update_item_group(id: str, data: ItemGroupInput):
    item_group_id = parse_id(id)

    with get_session_factory()() as session:
        item_group = get_or_404(session, item_group_id)

        if data.id is not None and data.id != item_group_id:
            raise HTTPException(
                status_code=400,
                detail="The item group ID in the body must match the URL",
            ) from None

        for field, value in data.model_dump(exclude={"id"}).items():
            setattr(item_group, field, value)

        try:
            session.commit()
            session.refresh(item_group)

        except IntegrityError:
            session.rollback()
            raise HTTPException(
                status_code=409,
                detail="Could not update item group because of a "
                "database constraint",
            ) from None

        return item_group


@router.delete("/{id}")
def delete_item_group(id: str):
    item_group_id = parse_id(id)

    with get_session_factory()() as session:
        item_group = get_or_404(session, item_group_id)

        try:
            session.delete(item_group)
            session.commit()

        except IntegrityError:
            # The item.item_group_id foreign key blocks a dangling id.
            session.rollback()
            raise HTTPException(
                status_code=409,
                detail="Cannot delete item group because items still "
                "reference it",
            ) from None

        return {"detail": "Item group deleted successfully"}


@router.get("/{id}/items", response_model=list[ItemSchema], tags=["items"])
def list_item_group_items(id: str):
    item_group_id = parse_id(id)

    with get_session_factory()() as session:
        get_or_404(session, item_group_id)

        return (
            session.query(ItemModel)
            .filter(ItemModel.item_group_id == item_group_id)
            .order_by(ItemModel.id)
            .all()
        )
