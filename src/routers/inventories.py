from fastapi import APIRouter, HTTPException, Query, Response, status
from fastapi.responses import JSONResponse

from db import get_session_factory
from models import (
    Inventory as InventoryModel,
    Item as ItemModel,
    Location as LocationModel,
)
from routers.common import conflict_on_integrity_error, parse_id
from schema_validations import (
    MAX_INT32,
    Inventory as InventorySchema,
    InventoryInput,
)

router = APIRouter(prefix="/api/v1/inventories", tags=["inventories"])


def parse_inventory_key(item_id: str, location_id: str) -> tuple[int, int]:
    return parse_id(item_id, "item"), parse_id(location_id, "location")


def check_foreign_key(session, data):
    foreign_keys = {
        "item_id": ItemModel,
        "location_id": LocationModel,
    }
    for field, model in foreign_keys.items():
        value = getattr(data, field)

        if session.get(model, value) is None:
            raise HTTPException(
                status_code=400,
                detail=f"Invalid {field}",
            )


def check_duplicate_inventory(session, data):
    duplicate = (
        session.query(InventoryModel)
        .filter(
            InventoryModel.item_id == data.item_id,
            InventoryModel.location_id == data.location_id,
        )
        .first()
    )
    if duplicate is not None:
        raise HTTPException(
            status_code=409,
            detail="Inventory already exists for this item and location",
        )


def inventory_response(inventory):
    return {
        "item_id": inventory.item_id,
        "location_id": inventory.location_id,
        "quantity_on_hand": inventory.quantity_on_hand or 0,
        "quantity_expected": inventory.quantity_expected or 0,
        "quantity_ordered": inventory.quantity_ordered or 0,
        "quantity_allocated": inventory.quantity_allocated or 0,
        "created_at": inventory.created_at,
        "updated_at": inventory.updated_at,
    }


@router.get("", response_model=list[InventorySchema])
def list_inventories(
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=100, gt=0),
    item_id: int | None = Query(default=None, gt=0, le=MAX_INT32),
    location_id: int | None = Query(default=None, gt=0, le=MAX_INT32),
    sort_by: str = Query(default="item_id"),
    sort_order: str = Query(default="asc", pattern="^(asc|desc)$"),
):
    allowed_sort_fields = {
        "item_id": InventoryModel.item_id,
        "location_id": InventoryModel.location_id,
        "quantity_on_hand": InventoryModel.quantity_on_hand,
        "quantity_expected": InventoryModel.quantity_expected,
        "quantity_ordered": InventoryModel.quantity_ordered,
        "quantity_allocated": InventoryModel.quantity_allocated,
    }

    if sort_by not in allowed_sort_fields:
        raise HTTPException(status_code=400, detail="Invalid sorting field")

    with get_session_factory()() as session:
        query = session.query(InventoryModel)
        if item_id is not None:
            query = query.filter(InventoryModel.item_id == item_id)

        if location_id is not None:
            query = query.filter(InventoryModel.location_id == location_id)

        sort_column = allowed_sort_fields[sort_by]
        query = query.order_by(
            sort_column.desc() if sort_order == "desc" else sort_column.asc()
        )

        inventory = query.offset(skip).limit(limit).all()
        if not inventory:
            return JSONResponse(status_code=404, content=[])
        return [inventory_response(row) for row in inventory]


@router.get(
    "/{item_id}/{location_id}",
    response_model=InventorySchema,
)
def get_inventory(item_id: str, location_id: str):
    key = parse_inventory_key(item_id, location_id)

    with get_session_factory()() as session:
        inventory = session.get(InventoryModel, key)
        if inventory is None:
            raise HTTPException(status_code=404, detail="Inventory not found")
        return inventory_response(inventory)


@router.post(
    "", response_model=InventorySchema, status_code=status.HTTP_201_CREATED
)
def create_inventory(data: InventoryInput, response: Response):
    with get_session_factory()() as session:
        check_foreign_key(session, data)
        key = (data.item_id, data.location_id)
        inventory = session.get(InventoryModel, key)
        if inventory is not None:
            for field, value in data.model_dump().items():
                setattr(inventory, field, value)
        else:
            inventory = InventoryModel(**data.model_dump())
            session.add(inventory)
        with conflict_on_integrity_error(
            session,
            "Could not create or update inventory "
            "because of a database constraint",
        ):
            session.commit()
            session.refresh(inventory)
        response.headers["Location"] = (
            f"/api/v1/inventories/{inventory.item_id}/{inventory.location_id}"
        )
        return inventory_response(inventory)


@router.put(
    "/{item_id}/{location_id}",
    response_model=InventorySchema,
)
def update_inventory(item_id: str, location_id: str, data: InventoryInput):
    key = parse_inventory_key(item_id, location_id)

    with get_session_factory()() as session:
        inventory = session.get(InventoryModel, key)
        if inventory is None:
            raise HTTPException(status_code=404, detail="Inventory not found")
        if (data.item_id, data.location_id) != key:
            raise HTTPException(
                status_code=400,
                detail="The inventory key in the body must match the URL",
            )

        check_foreign_key(session, data)
        for field, value in data.model_dump().items():
            setattr(inventory, field, value)

        with conflict_on_integrity_error(
            session,
            "Could not update inventory because of a database constraint",
        ):
            session.commit()
            session.refresh(inventory)

        return inventory_response(inventory)


@router.delete(
    "/{item_id}/{location_id}",
    status_code=status.HTTP_200_OK,
)
def delete_inventory(item_id: str, location_id: str):
    key = parse_inventory_key(item_id, location_id)

    with get_session_factory()() as session:
        inventory = session.get(InventoryModel, key)
        if inventory is None:
            raise HTTPException(status_code=404, detail="Inventory not found")

        with conflict_on_integrity_error(
            session,
            "Cannot delete the inventory because it is being used by "
            "another resource",
        ):
            session.delete(inventory)
            session.commit()
        return {"detail": "Inventory has been deleted successfully"}
