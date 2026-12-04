from fastapi import APIRouter, Depends, HTTPException, Response, status

from db import get_session_factory
from models import Item as ItemModel, ItemGroup as ItemGroupModel
from routers.common import (
    conflict_on_integrity_error,
    get_or_404,
    parse_id,
    require_json_content_type,
)
from schema_validations import (
    Item as ItemSchema,
    ItemGroup as ItemGroupSchema,
    ItemGroupCreate,
    ItemGroupInput,
)

router = APIRouter(
    prefix="/api/v1/item_groups",
    tags=["item_groups"],
    dependencies=[Depends(require_json_content_type)],
)


@router.get("", response_model=list[ItemGroupSchema])
def list_item_groups():
    with get_session_factory()() as session:
        return session.query(ItemGroupModel).order_by(ItemGroupModel.id).all()


@router.get("/{id}", response_model=ItemGroupSchema)
def get_item_group(id: str):
    item_group_id = parse_id(id, "item group")

    with get_session_factory()() as session:
        return get_or_404(session, ItemGroupModel, item_group_id, "item group")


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
    item_group_id = parse_id(id, "item group")

    with get_session_factory()() as session:
        item_group = get_or_404(
            session, ItemGroupModel, item_group_id, "item group"
        )

        if data.id is not None and data.id != item_group_id:
            raise HTTPException(
                status_code=400,
                detail="The item group ID in the body must match the URL",
            )

        for field, value in data.model_dump(exclude={"id"}).items():
            setattr(item_group, field, value)

        with conflict_on_integrity_error(
            session,
            "Could not update item group because of a database constraint",
        ):
            session.commit()
            session.refresh(item_group)

        return item_group


@router.delete("/{id}")
def delete_item_group(id: str):
    item_group_id = parse_id(id, "item group")

    with get_session_factory()() as session:
        item_group = get_or_404(
            session, ItemGroupModel, item_group_id, "item group"
        )

        # The item.item_group_id foreign key blocks a dangling id.
        with conflict_on_integrity_error(
            session,
            "Cannot delete item group because items still reference it",
        ):
            session.delete(item_group)
            session.commit()

        return {"detail": "Item group deleted successfully"}


@router.get("/{id}/items", response_model=list[ItemSchema], tags=["items"])
def list_item_group_items(id: str):
    item_group_id = parse_id(id, "item group")

    with get_session_factory()() as session:
        get_or_404(session, ItemGroupModel, item_group_id, "item group")

        return (
            session.query(ItemModel)
            .filter(ItemModel.item_group_id == item_group_id)
            .order_by(ItemModel.id)
            .all()
        )
