from fastapi import (
    APIRouter,
    HTTPException,
    Response,
    Request,
    status)

from sqlalchemy.orm import selectinload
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


def shipment_response(shipment, items):
    return {
        "created_at": shipment.created_at,
        "updated_at": shipment.updated_at,
        "id": shipment.id,
        "reference": shipment.reference,
        "order_id": shipment.order_id,
        "shipment_date": shipment.shipment_date,
        "shipment_type": shipment.shipment_type,
        "shipment_status": shipment.shipment_status,
        "carrier_name": shipment.carrier_name,
        "shipping_method": shipment.shipping_method,
        "payment_type": shipment.payment_type,
        "items": [
            {
                "item_id": item.item_id,
                "amount": item.amount
            }
            for item in items
        ]
    }


@router.get("", response_model=list[ShipmentSchema])
def list_shipments(
    page: int = 1,
    limit: int = 100
):
    if page < 1 or limit < 1:
        raise HTTPException(
            status_code=400,
            detail="Invalid offset or limit"
        )

    offset = (page - 1) * limit

    with get_session_factory()() as session:
        shipments = (session.query(ShipmentModel).
                     order_by(ShipmentModel.id).
                     offset(offset).
                     limit(limit).
                     all()
                )
        if not shipments:
            return []

        shipment_ids = [shipment.id for shipment in shipments]

        all_items = session.query(ShipmentItem).filter(ShipmentItem.shipment_id.in_(shipment_ids)).all()
        items_by_shipment = {}
        for item in all_items:
            items_by_shipment.setdefault(item.shipment_id, []).append(item)

        return [
            shipment_response(shipment, items_by_shipment.get(shipment.id, []))
            for shipment in shipments
        ]



@router.get("/{id}", response_model=ShipmentSchema)
def get_shipment(id: str):
    shipment_id = parse_id(id, "shipment")

    with get_session_factory()() as session:
        shipment = get_or_404(
            session,
            ShipmentModel,
            shipment_id,
            "shipment",
        )

        items = (
            session.query(ShipmentItem)
            .filter(ShipmentItem.shipment_id == shipment_id)
            .all()
        )
        return shipment_response(shipment, items)


@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    response_model=ShipmentSchema,
)
def create_shipment(data: ShipmentCreate, response: Response):
    with get_session_factory()() as session:
        check_foreign_keys(session, data)

        item_ids = [item.item_id for item in data.items]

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
                    detail="Invalid item_id"
                )

        existing = session.get(ShipmentModel, data.id)
        if existing is not None:
            raise HTTPException(
                status_code=409,
                detail="Shipment ID already exists",
            )

        shipment = ShipmentModel(
            id=data.id,
            reference=data.reference,
            order_id=data.order_id,
            shipment_date=data.shipment_date,
            shipment_type=data.shipment_type,
            shipment_status=data.shipment_status,
            carrier_name=data.carrier_name,
            shipping_method=data.shipping_method,
            payment_type=data.payment_type,
        )

        with conflict_on_integrity_error(
            session,
            "Could not create shipment because of a database constraint",
        ):
            session.add(shipment)
            session.flush()
            for item in data.items:
                session.add(
                    ShipmentItem(
                        shipment_id=shipment.id,
                        item_id=item.item_id,
                        amount=item.amount,
                    )
                )
            session.flush()
            items = (
                session.query(ShipmentItem)
                .filter(
                    ShipmentItem.shipment_id == shipment.id
                )
                .all()
            )
            result = shipment_response(shipment, items)
            session.commit()
        response.status_code = status.HTTP_201_CREATED
        response.headers["Location"] = f"/api/v2/shipments/{shipment.id}"
        return Response(status_code=status.HTTP_201_CREATED, headers={
            "Location": f"/api/v2/shipments/{shipment.id}",
        })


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

        check_foreign_keys(session, data)

        shipment_data = data.model_dump(exclude={"id", "items"})

        for field , value in shipment_data.items():
            setattr(shipment, field, value)


        if data.items is not None:
            item_ids = [item.item_id for item in data.items]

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
                    detail="Invalid item_id"
                )

            session.query(ShipmentItem).filter(
                ShipmentItem.shipment_id == shipment_id
            ).delete(synchronize_session=False)

            for item in data.items:
                session.add(
                    ShipmentItem(
                        shipment_id=shipment_id,
                        item_id=item.item_id,
                        amount=item.amount
                    )
                )

        with conflict_on_integrity_error(
            session,
            "Could not update shipment because of a database constraint",
        ):
            session.commit()
            session.refresh(shipment)
        items = (
            session.query(ShipmentItem)
            .filter(ShipmentItem.shipment_id == shipment_id)
            .all()
        )

        return shipment_response(shipment, items)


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

        order = (
            session.query(Order)
            .options(selectinload(Order.items))
            .filter(Order.id == shipment.order_id)
            .one_or_none()
        )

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

        if len(data) > 1:
            raise HTTPException(
                status_code=400,
                detail="A shipment can have at most one order"
            )

        if len(data) == 0:
            shipment.order_id = None
            result = []
        else:
            order_id = data[0]
            order = (
                session.query(Order)
                .options(selectinload(Order.items))
                .filter(Order.id == order_id)
                .one_or_none()
            )

            if order is None:
                raise HTTPException(
                    status_code=400,
                    detail="Invalid order_id"
                )

            shipment.order_id = order_id
            result = [order]

        with conflict_on_integrity_error(
            session,
            "Could not update shipment orders because of a database constraint"
        ):
            session.commit()

        return result


@router.get("/{id}/items", response_model=list[OrderLineItem])
def list_shipment_items(id: str):
    shipment_id = parse_id(id, "shipment")
    with get_session_factory()() as session:
        get_or_404(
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

