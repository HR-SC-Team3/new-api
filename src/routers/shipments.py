from fastapi import (
    APIRouter,
    HTTPException,
    Response,
    Request,
    status)

from db import get_session_factory
from models import(
    Item,
    Order,
    ShipmentItem,
    Shipment as ShipmentModel,
)
from routers.common import(
    conflict_on_integrity_error,
    get_or_404,
    parse_id,
)
from schema_validations import (
    Shipment as ShipmentSchema,
    ShipmentCreate,
    ShipmentInput,
    Order as OrderSchema,
    OrderLineItem,
    OrderLineItemInput,
)

router = APIRouter(prefix="/api/v2/shipments", tags=["shipments"])

def check_content_type(request: Request):
    content_type = request.headers.get("content-type", "")

    media_type = content_type.split(";")[0].strip().lower()

    if media_type != "application/json":
        raise HTTPException(
            status_code=415,
            detail="Content-Type must be application/json",
        )


def check_foreign_keys(session, data):
    foreign_keys = {
        "order_id": Order
    }

    for field, model in foreign_keys.items():
        value = getattr(data, field)

        if value is not None and session.get(model, value) is None:
                raise HTTPException(
                status_code=400,
                detail=f"Invalid {field}",
            )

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

        check_foreign_keys(session, data)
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
def update_shipment(id: str, data: ShipmentInput):
    shipment_id = parse_id(id, "shipment")
    with get_session_factory()() as session:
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


@router.delete("/{id}")
def delete_shipment(id: str):
    shipment_id = parse_id(id, "shipment")
    with get_session_factory()() as session:
        shipment = get_or_404(
            session,
            ShipmentModel,
            shipment_id,
            "shipment"
        )

        with conflict_on_integrity_error(
            session,
            "Could not delete shipment because of a database constraint",
        ):
            session.delete(shipment)
            session.commit()
        return {"detail": "Shipment deleted successfully"}


@router.get("/{id}/orders", response_model=list[OrderSchema])
def list_shipment_orders(id: str):
    shipment_id = parse_id(id, "shipment")

    with get_session_factory()() as session:
        shipment = get_or_404(
            session,
            ShipmentModel,
            shipment_id,
            "shipment"
        )

        order = session.get(Order, shipment.order_id)

        if order is None:
            return []

        return[order]


@router.put("/{id}/orders", response_model=list[OrderSchema])
def set_shipment_orders(id: str, data: list[int]):
    shipment_id = parse_id(id, "shipment")

    with get_session_factory()() as session:
        shipment = get_or_404(
            session,
            ShipmentModel,
            shipment_id,
            "shipment"
        )

    if len(data) != 1:
        raise HTTPException(
                status_code=400,
                detail="A shipment must have exactly one order",
            )

    order_id = data[0]

    order = session.get(Order, order_id)

    if order is None:
        raise HTTPException(
            status_code=400,
            detail="Invalid order_id",
        )

    shipment.order_id = order_id

    with conflict_on_integrity_error(
        session,
        "Could not update shipment orders because of a database constraint",
    ):
        session.commit()
        session.refresh(shipment)

    return [order]


@router.get("/{id}/items", response_model=list[OrderLineItem])
def list_shipment_items(id: str):
    shipment_id = parse_id(id, "shipment")
    with get_session_factory() as session:
        shipment = get_or_404(
            session,
            ShipmentModel,
            shipment_id,
            "shipment"
        )

        shipment_items = (
            session.query(ShipmentItem)
            .filter(ShipmentItem.shipment_id == shipment_id)
            .all()
        )

        return[
            {
                "item_id": item.item_id,
                "amount": item.amount
            }
            for item in shipment_items
        ]


@router.put("/{id}/items",response_model= list[OrderLineItem])
def replace_shipment_items(id: str, data: list[OrderLineItemInput]):
    shipment_id = parse_id(id, "shipment")

    with get_session_factory()() as session:
        get_or_404(
            session,
            ShipmentModel,
            shipment_id,
            "shipment"
        )

        item_ids = [item.item_id for item in data]

        if len(item_ids) != len(set(item_ids)):
            raise HTTPException(
                status_code=400,
                detail="Duplicate item_id"
            )

        existing_item_ids = {
            row[0]
            for row in session.query(Item.id)
            .filter(Item.id.in_(item_ids))
            .all()
        }

        if existing_item_ids != set(item_ids):
            raise HTTPException(
                status_code=400,
                detail="Invalid item_id",
            )

        session.query(ShipmentItem).filter(
            ShipmentItem.shipment_id == shipment_id
        ).delete(synchronize_session=False)

        for item in data:
            session.add(
                ShipmentItem(
                    shipment_id=shipment_id,
                    item_id=item.item_id,
                    amount=item.amount
                )
            )

        with conflict_on_integrity_error(
            session,
            "Could not update shipment items because of a database constraint",
        ):
            session.commit()

        shipment_items = (
            session.query(ShipmentItem)
            .filter(ShipmentItem.shipment_id == shipment_id)
            .all()
        )


        return [
            {
                "item_id": item.item_id,
                "amount": item.amount
            }
            for item in shipment_items
        ]

