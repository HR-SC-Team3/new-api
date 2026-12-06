from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from fastapi.exceptions import RequestValidationError
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import selectinload

from db import get_session_factory
from models import (
    Client,
    Item,
    Order as OrderModel,
    OrderItem as OrderItemModel,
    Shipment,
    Warehouse,
)
from schema_validations import (
    Order as OrderSchema,
    OrderCreate,
    OrderInput,
    OrderLineItem,
    OrderLineItemInput,
)

MAX_ORDER_ID = 2_147_483_647


def require_json_content_type(request: Request) -> None:
    if request.method not in ("POST", "PUT"):
        return

    content_type = request.headers.get("content-type", "")
    content_type = content_type.split(";")[0].strip().lower()

    if content_type != "application/json":
        raise HTTPException(
            status_code=415,
            detail="Content-Type must be application/json",
        )


router = APIRouter(
    prefix="/api/v1/orders",
    tags=["orders"],
    dependencies=[Depends(require_json_content_type)],
)


def parse_id(id: str) -> int:
    try:
        order_id = int(id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid order ID")

    if not 1 <= order_id <= MAX_ORDER_ID:
        raise HTTPException(status_code=400, detail="Invalid order ID")

    return order_id


def check_foreign_keys(session, data: OrderCreate) -> None:
    foreign_keys = {
        "client_id": Client,
        "warehouse_id": Warehouse,
        "ship_to_client_id": Client,
        "bill_to_client_id": Client,
    }

    for field, model in foreign_keys.items():
        value = getattr(data, field)
        if value is not None and session.get(model, value) is None:
            raise HTTPException(status_code=400, detail=f"Invalid {field}")

    check_item_references(session, data.items or [])


def check_item_references(session, items: list[OrderLineItemInput]) -> None:
    item_ids = [item.item_id for item in items]
    if len(item_ids) != len(set(item_ids)):
        raise HTTPException(status_code=400, detail="Duplicate item_id")

    for item_id in item_ids:
        if session.get(Item, item_id) is None:
            raise HTTPException(status_code=400, detail="Invalid item_id")


def make_order_items(items: list[OrderLineItemInput]) -> list[OrderItemModel]:
    return [OrderItemModel(**item.model_dump()) for item in items]


@router.get("", response_model=list[OrderSchema])
def list_orders():
    with get_session_factory()() as session:
        return (
            session.query(OrderModel)
            .options(selectinload(OrderModel.items))
            .order_by(OrderModel.id)
            .all()
        )


@router.get("/{id}", response_model=OrderSchema)
def get_order(id: str):
    order_id = parse_id(id)

    with get_session_factory()() as session:
        order = (
            session.query(OrderModel)
            .options(selectinload(OrderModel.items))
            .filter(OrderModel.id == order_id)
            .one_or_none()
        )
        if order is None:
            raise HTTPException(status_code=404, detail="Order not found")

        return order


@router.post(
    "",
    response_model=OrderSchema,
    status_code=status.HTTP_201_CREATED,
)
def create_order(data: OrderCreate, response: Response):
    with get_session_factory()() as session:
        check_foreign_keys(session, data)
        order_data = data.model_dump(exclude={"items"})
        order = OrderModel(**order_data)
        order.items = make_order_items(data.items or [])

        try:
            session.add(order)
            session.commit()
            session.refresh(order)
            session.refresh(order, attribute_names=["items"])
        except IntegrityError:
            session.rollback()
            raise HTTPException(
                status_code=409,
                detail="Could not create order because of a database constraint",
            )

        response.headers["Location"] = f"/api/v1/orders/{order.id}"
        return order


@router.put("/{id}", response_model=OrderSchema)
def update_order(id: str, data: OrderInput):
    order_id = parse_id(id)

    with get_session_factory()() as session:
        order = (
            session.query(OrderModel)
            .options(selectinload(OrderModel.items))
            .filter(OrderModel.id == order_id)
            .one_or_none()
        )
        if order is None:
            raise HTTPException(status_code=404, detail="Order not found")

        if data.id != order_id:
            raise RequestValidationError(
                [
                    {
                        "loc": ("body", "id"),
                        "msg": (
                            "Value error, The order ID in the body must "
                            "match the URL"
                        ),
                        "type": "value_error",
                    }
                ]
            )

        check_foreign_keys(session, data)
        for field, value in data.model_dump(exclude={"items"}).items():
            setattr(order, field, value)
        if data.items is not None:
            order.items = make_order_items(data.items)

        try:
            session.commit()
            session.refresh(order)
            session.refresh(order, attribute_names=["items"])
        except IntegrityError:
            session.rollback()
            raise HTTPException(
                status_code=409,
                detail="Could not update order because of a database constraint",
            )

        return order


@router.delete("/{id}", status_code=status.HTTP_200_OK)
def delete_order(id: str):
    order_id = parse_id(id)

    with get_session_factory()() as session:
        order = session.get(OrderModel, order_id)
        if order is None:
            raise HTTPException(status_code=404, detail="Order not found")

        try:
            session.query(Shipment).filter(
                Shipment.order_id == order_id
            ).update(
                {Shipment.order_id: None},
                synchronize_session=False,
            )
            session.delete(order)
            session.commit()
        except IntegrityError:
            session.rollback()
            raise HTTPException(
                status_code=409,
                detail="Cannot delete order because it is being used by another resource",
            )

        return {"detail": "Order deleted successfully"}


@router.get("/{id}/items", response_model=list[OrderLineItem])
def list_order_items(id: str):
    order_id = parse_id(id)

    with get_session_factory()() as session:
        order = session.get(OrderModel, order_id)
        if order is None:
            raise HTTPException(status_code=404, detail="Order not found")

        return [
            {"item_id": item.item_id, "amount": item.amount}
            for item in order.items
        ]


@router.put("/{id}/items", response_model=list[OrderLineItem])
def replace_order_items(id: str, data: list[OrderLineItemInput]):
    order_id = parse_id(id)

    with get_session_factory()() as session:
        order = session.get(OrderModel, order_id)
        if order is None:
            raise HTTPException(status_code=404, detail="Order not found")

        check_item_references(session, data)
        order.items = make_order_items(data)
        try:
            session.commit()
        except IntegrityError:
            session.rollback()
            raise HTTPException(
                status_code=409,
                detail="Could not replace order items because of a database constraint",
            )

        return [
            {"item_id": item.item_id, "amount": item.amount}
            for item in order.items
        ]
