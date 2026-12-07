from fastapi import APIRouter, Depends, HTTPException, Query, Request, status, Response
from schema_validations import MAX_INT32, Inventory as InventorySchema
from sqlalchemy.exc import IntegrityError

from models import (
    Inventory as InventoryModel,
    Item as ItemModel,
    Location as LocationModel
)

from db import get_session_factory

from schema_validations import InventoryInput


def require_json_content_type(request: Request) -> None:
    if request.method not in ("POST", "PUT"):
        return
    content_type = request.headers.get("content-type", "")
    content_type = content_type.split(";")[0].strip().lower()

    if content_type != "application/json":
        raise HTTPException(status_code=415, detail="Content-type must be application/json")
    
router = APIRouter(prefix="/api/v1/inventories", tags=["inventories"], dependencies=[Depends(require_json_content_type)])

def parse_id(id: str) -> int:
    try:
        inventory_id = int(id)
    except ValueError:
        raise HTTPException(
            status_code=400,
            detail="Invalid inventory ID"
        ) from None

    if not 1 <= inventory_id <= MAX_INT32:
        raise HTTPException(
            status_code=400,
            detail="Invalid inventory ID"
        )

    return inventory_id

def check_foreign_key(session, data):
    foreign_keys = {
        "item_id": ItemModel,
        "location_id": LocationModel
    }
    for field, model in foreign_keys.items():
        value = getattr(data, field)

        if value is not None and session.get(model, value) is None:
            raise HTTPException(
                status_code=400,
                detail=f"Invalid {field}",)

def check_duplicate_inventory(session, data, exclude_id=None):
    query = session.query(InventoryModel).filter(
    InventoryModel.item_id == data.item_id, 
    InventoryModel.location_id == data.location_id)

    if exclude_id is not None:
        query = query.filter(InventoryModel.id != exclude_id)
    if query.first() is not None:
        raise HTTPException(
            status_code=409,
            detail="Inventory already exists for this item and location"
        )

@router.get("", response_model=list[InventorySchema])
def list_inventories(
    skip: int = Query(default =0 , ge= 0),
    limit: int = Query(default = 100, gt= 0),

    item_id: int | None = Query(default= None, gt = 0),
    location_id: int | None = Query(default=None, gt= 0),

    sort_by: str = Query(default="id"),
    sort_order:str = Query(default= "asc", pattern="^(asc|desc)$")

):
    allowed_sort_fields = {
    "id": InventoryModel.id,
    "item_id": InventoryModel.item_id,
    "location_id": InventoryModel.location_id,
    "quantity_on_hand": InventoryModel.quantity_on_hand,
    "quantity_expected": InventoryModel.quantity_expected,
    "quantity_ordered": InventoryModel.quantity_ordered,
    "quantity_allocated": InventoryModel.quantity_allocated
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
        if sort_order =="desc":
            query = query.order_by(sort_column.desc())
        else:
            query = query.order_by(sort_column.asc())

        inventory = query.offset(skip).limit(limit).all()
        if not inventory: 
            raise HTTPException(status_code=404, detail="No inventory found")
        return inventory
    
@router.get("/{id}", response_model=InventorySchema)
def get_inventory(id: str):
    inventory_id = parse_id(id)

    with get_session_factory()() as session:
        inventory = session.get(InventoryModel, inventory_id)
        if inventory is None:
                raise HTTPException(
                status_code=404,
                detail="Inventory not found",)

        return inventory

@router.post("", response_model=InventorySchema ,status_code=status.HTTP_201_CREATED)
def create_inventory(data: InventoryInput, response: Response):
    with get_session_factory()() as session:
        check_foreign_key(session, data)
        check_duplicate_inventory(session, data)
        inventory_data = data.model_dump()
        inventory = InventoryModel(**inventory_data)

        try:
            session.add(inventory)
            session.commit()
            session.refresh(inventory)
        except IntegrityError:
            session.rollback()
            raise HTTPException(
            status_code=409,
            detail=f"Could not create inventory because of a database constraint",)

        response.headers["Location"] = (
            f"/api/v1/inventories/{inventory.id}"
        )

        return inventory

@router.put("/{id}", response_model=InventorySchema, status_code=status.HTTP_200_OK)
def update_inventory(id: str, data: InventoryInput):
    inventory_id = parse_id(id)
    with get_session_factory()() as session:
        inventory = session.get(InventoryModel, inventory_id)
        if inventory is None:
            raise HTTPException(status_code=404, detail="Inventory not found")
        check_foreign_key(session, data)
        check_duplicate_inventory(session, data, exclude_id=inventory_id)
        for field, value in data.model_dump().items():
            setattr(inventory, field, value)
        try:
            session.commit()
            session.refresh(inventory)
        except IntegrityError:
            session.rollback()
            raise HTTPException(status_code=409,detail="Could not update the inventory")

        return inventory

@router.delete("/{id}", status_code=status.HTTP_200_OK)
def delete_inventory(id: str):
    inventory_id = parse_id(id)
    with get_session_factory()() as session:
        inventory = session.get(InventoryModel, inventory_id)
        if inventory is None:
            raise HTTPException(status_code=404, detail = "Inventory not found")
        try:
            session.delete(inventory)
            session.commit()
        except IntegrityError:
            session.rollback()
            raise HTTPException(status_code=409, detail = "Cannot delete the inventory because it is being used by another resource")
        return {"detail": "Inventory has been deleted successfully"}
