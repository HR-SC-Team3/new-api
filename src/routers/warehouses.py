from fastapi import APIRouter, HTTPException, Response, status

from db import get_session_factory
from models import Location as LocationModel, Warehouse as WarehouseModel
from routers.common import (
    conflict_on_integrity_error,
    get_or_404,
    parse_id,
)
from schema_validations import (
    Location as LocationSchema,
    Warehouse as WarehouseSchema,
    WarehouseCreate,
    WarehouseInput,
)

router = APIRouter(prefix="/api/v2/warehouses", tags=["warehouses"])

DUPLICATE_CODE = "A warehouse with this code already exists"


@router.get("", response_model=list[WarehouseSchema])
def list_warehouses():
    with get_session_factory()() as session:
        return session.query(WarehouseModel).order_by(WarehouseModel.id).all()


@router.get("/{id}", response_model=WarehouseSchema)
def get_warehouse(id: str):
    warehouse_id = parse_id(id, "warehouse")

    with get_session_factory()() as session:
        return get_or_404(session, WarehouseModel, warehouse_id, "warehouse")


@router.post(
    "", status_code=status.HTTP_201_CREATED, response_model=WarehouseSchema
)
def create_warehouse(data: WarehouseCreate, response: Response):
    with get_session_factory()() as session:
        warehouse = WarehouseModel(**data.model_dump())
        session.add(warehouse)

        with conflict_on_integrity_error(session, DUPLICATE_CODE):
            session.commit()
            session.refresh(warehouse)

        response.headers["Location"] = f"/api/v2/warehouses/{warehouse.id}"

        return warehouse


@router.put("/{id}", response_model=WarehouseSchema)
def update_warehouse(id: str, data: WarehouseInput):
    warehouse_id = parse_id(id, "warehouse")

    with get_session_factory()() as session:
        warehouse = get_or_404(
            session, WarehouseModel, warehouse_id, "warehouse"
        )

        if data.id is not None and data.id != warehouse_id:
            raise HTTPException(
                status_code=400,
                detail="The warehouse ID in the body must match the URL",
            )

        for field, value in data.model_dump(exclude={"id"}).items():
            setattr(warehouse, field, value)

        with conflict_on_integrity_error(session, DUPLICATE_CODE):
            session.commit()
            session.refresh(warehouse)

        return warehouse


@router.delete("/{id}")
def delete_warehouse(id: str):
    warehouse_id = parse_id(id, "warehouse")

    with get_session_factory()() as session:
        warehouse = get_or_404(
            session, WarehouseModel, warehouse_id, "warehouse"
        )

        with conflict_on_integrity_error(
            session,
            "Cannot delete warehouse because locations still reference it",
        ):
            session.delete(warehouse)
            session.commit()

        return {"detail": "Warehouse deleted successfully"}


@router.get(
    "/{id}/locations", response_model=list[LocationSchema], tags=["locations"]
)
def list_warehouse_locations(id: str):
    warehouse_id = parse_id(id, "warehouse")

    with get_session_factory()() as session:
        get_or_404(session, WarehouseModel, warehouse_id, "warehouse")

        return (
            session.query(LocationModel)
            .filter(LocationModel.warehouse_id == warehouse_id)
            .order_by(LocationModel.id)
            .all()
        )
