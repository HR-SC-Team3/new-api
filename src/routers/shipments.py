from fastapi import APIRouter, HTTPException, Response, status
from sqlalchemy.orm import selectinload

from db import get_session_factory
from models import(
    Item,
    Order,
    Shipment as ShipmentModel,
)
from routers.common import(
    conflict_on_integrity_error,
    get_or_404,
    parse_id,
)
from routers.inventories import check_foreign_key
from routers.stub_helpers import NOT_IMPLEMENTED, _not_implemented
from schema_validations import (
    Shipment as ShipmentSchema,
    ShipmentCreate,
    ShipmentInput,
    OrderLineItem,
    OrderLineItemInput
)

router = APIRouter(prefix="/api/v2/shipments", tags=["shipments"])


@router.get("", response_model=list[ShipmentSchema])
def list_shipments(
    offset: int = 0,
    limit: int = 100
):
    if offset < 0 or limit < 1:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid offset or limit"
        )

    with get_session_factory() as session:
        return (session.query(ShipmentModel).
                order_by(ShipmentModel.id).
                offset(offset).
                limit(limit).
                all()
            )

@router.get("/{id}", response_model=ShipmentSchema)
def get_shipment(id: str):
    shipment_id = parse_id(id, "shipment")

    with get_session_factory() as session:
        shipment = get_or_404(
            session,
            ShipmentModel,
            shipment_id,
            "shipment",
        )
    return shipment


@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    responses=status.HTTP_200_OK,
)
def create_shipment(data: ShipmentCreate, response: Response):
    with get_session_factory() as session:

        if session.get(Order, data.order_id) is None:
            raise HTTPException(
                status_code=400,
                detail="Invalid order_id",
            )

        check_foreign_key(session, data)
        shipment = ShipmentModel(**data.model_dump())

        with conflict_on_integrity_error(
            session,
            "Could not create shipment because of a database constraint",
        ):
            session.add(shipment)
            session.commit()
            session.refresh(shipment)
        response.headers["Location"] = (f"/api/v2/shipments/{shipment.id}")
        return shipment


@router.put("/{id}", response_model=ShipmentSchema)
def update_shipment(id: int, data: dict):
    shipment_id = parse_id(id, "shipment")
    with get_session_factory() as session:
        shipment = get_or_404(
            session,
            ShipmentModel,
            shipment_id,
            "shipment"
        )
        if data.id != shipment.id:
            raise HTTPException(
                status_code=400,
                detail="ID in path and body do not match"
            )

        if session.get(Order, data.order_id) is None:
            raise HTTPException(
                status_code=400,
                detail="Invalid order_id",
            )

        for field , value in data.model_dump().items():
            if field != "id":
                setattr(shipment, field, value)

        with conflict_on_integrity_error(
            session,
            "Could not update shipment because of a database constraint",
        ):
            session.commit()
            session.refresh(shipment)
        return shipment


@router.delete("/{id}", responses=NOT_IMPLEMENTED)
def delete_shipment(id: int):
    _not_implemented()


@router.get("/{id}/orders", responses=NOT_IMPLEMENTED)
def list_shipment_orders(id: int):
    _not_implemented()


@router.put("/{id}/orders", responses=NOT_IMPLEMENTED)
def set_shipment_orders(id: int, data: list[int]):
    _not_implemented()


@router.get("/{id}/items", responses=NOT_IMPLEMENTED)
def list_shipment_items(id: int):
    _not_implemented()


@router.put("/{id}/items", responses=NOT_IMPLEMENTED)
def replace_shipment_items(id: int, data: list[dict]):
    _not_implemented()
