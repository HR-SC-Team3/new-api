from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from schema_validations import Inventory as InventorySchema
from sqlalchemy.exc import IntegrityError
from sqlalchemy import func

from models import (
    Inventory as InventoryModel,
    Item as ItemModel,
    Location as LocationModel
)

from db import get_session_factory

from schema_validations import (
    Item as ItemSchema,
    Location as LocationSchema
)


router = APIRouter(prefix="/api/v1/inventories", tags=["inventories"])

def parse_id(id: str) -> str:
    try:
        Inventory_id = int(id)
    except ValueError:
        raise HTTPException(
            status_code=400,
            detail="Invalid item ID")

    return Inventory_id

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

@router.get("", response_model=list[InventorySchema])
def list_inventories():
    with get_session_factory()() as session:
        inventory = session.query(InventoryModel).order_by(InventoryModel.id).all()
        return inventory
    
@router.get("/{id}", response_model=InventorySchema)
def get_inventory(id: int):
    inventory_id = parse_id(id)

    with get_session_factory()() as session:
        inventory = session.get(InventoryModel, inventory_id)
        if inventory is None:
                raise HTTPException(
                status_code=404,
                detail=f"Iventory not found",)

        return inventory

@router.post("", response_model=InventorySchema ,status_code=status.HTTP_201_CREATED)
def create_inventory(data: dict):
    with get_session_factory()() as session:
        if session.get(InventoryModel, data.id) is not None:
                raise HTTPException(
                status_code=409,
                detail=f"Iventory already exists",)
        check_foreign_key(session, data)
        inventory = InventoryModel(**data.model_dump())

        try:
            session.add(inventory)
            session.commit()
            session.refresh(inventory)
        except IntegrityError:
            session.rollback()
            raise HTTPException(
            status_code=409,
            detail=f"Iventory already exists",)

        return inventory

@router.put("/{id}", status_code=status.HTTP_404_NOT_FOUND)
def update_inventory(id: int):
    raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not Found",)

@router.delete("/{id}", status_code=status.HTTP_404_NOT_FOUND)
def delete_inventory(id: int):
    raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not Found",)
