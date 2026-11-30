from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from db import get_session_factory
from models import Item as ItemModel, ItemGroup as ItemGroupModel
from routers.items import require_json_content_type
from schema_validations import (
    MAX_INT32,
    Item as ItemSchema,
    ItemGroup as ItemGroupSchema,
    ItemGroupInput,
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
        raise HTTPException(status_code=400, detail="Invalid item group ID")

    if not 1 <= item_group_id <= MAX_INT32:
        raise HTTPException(status_code=400, detail="Invalid item group ID")

    return item_group_id


def get_or_404(session, item_group_id: int) -> ItemGroupModel:
    item_group = session.get(ItemGroupModel, item_group_id)

    if item_group is None:
        raise HTTPException(status_code=404, detail="Item group not found")

    return item_group


def next_free_id(session) -> int:
    """The next sequence value that no row uses.

    A client may choose its own id on POST. That does not advance the sequence,
    so a sequence value can already be taken.
    """
    next_value = select(
        func.nextval(func.pg_get_serial_sequence(ItemGroupModel.__tablename__, "id"))
    )

    while True:
        item_group_id = session.scalar(next_value)

        if session.get(ItemGroupModel, item_group_id) is None:
            return item_group_id


@router.get("", response_model=list[ItemGroupSchema])
def list_item_groups():
    with get_session_factory()() as session:
        return session.query(ItemGroupModel).order_by(ItemGroupModel.id).all()


@router.get("/{id}", response_model=ItemGroupSchema)
def get_item_group(id: str):
    item_group_id = parse_id(id)

    with get_session_factory()() as session:
        return get_or_404(session, item_group_id)


@router.post("", response_model=ItemGroupSchema, status_code=status.HTTP_201_CREATED)
def create_item_group(data: ItemGroupInput, response: Response):
    with get_session_factory()() as session:
        if data.id is None:
            item_group_id = next_free_id(session)
        elif session.get(ItemGroupModel, data.id) is not None:
            raise HTTPException(status_code=409, detail="Item group already exists")
        else:
            item_group_id = data.id

        item_group = ItemGroupModel(**data.model_dump(exclude={"id"}), id=item_group_id)

        try:
            session.add(item_group)
            session.commit()
            session.refresh(item_group)

        except IntegrityError:
            session.rollback()
            raise HTTPException(
                status_code=409,
                detail="Could not create item group because of a database constraint",
            )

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
            )

        for field, value in data.model_dump(exclude={"id"}).items():
            setattr(item_group, field, value)

        try:
            session.commit()
            session.refresh(item_group)

        except IntegrityError:
            session.rollback()
            raise HTTPException(
                status_code=409,
                detail="Could not update item group because of a database constraint",
            )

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
            # item.item_group_id has a foreign key, so no item can be left dangling.
            session.rollback()
            raise HTTPException(
                status_code=409,
                detail="Cannot delete item group because items still reference it",
            )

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
