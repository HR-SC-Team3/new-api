from fastapi import APIRouter, HTTPException, Response, status
from sqlalchemy import delete, or_

from db import get_session_factory
from models import Client as ClientModel, Order as OrderModel
from routers.common import (
    conflict_on_integrity_error,
    get_or_404,
    parse_id,
)
from schema_validations import (
    Client as ClientSchema,
    ClientCreate,
    ClientInput,
    Order as OrderSchema,
)

router = APIRouter(prefix="/api/v1/clients", tags=["clients"])


@router.get("", response_model=list[ClientSchema])
def list_clients():
    with get_session_factory()() as session:
        return session.query(ClientModel).order_by(ClientModel.id).all()


@router.get("/{id}", response_model=ClientSchema)
def get_client(id: str):
    client_id = parse_id(id, "client")

    with get_session_factory()() as session:
        return get_or_404(session, ClientModel, client_id, "client")


@router.post(
    "",
    response_model=ClientSchema,
    status_code=status.HTTP_201_CREATED,
)
def create_client(data: ClientCreate, response: Response):
    with get_session_factory()() as session:
        client = ClientModel(**data.model_dump())
        with conflict_on_integrity_error(
            session,
            "Could not create client because of a database constraint",
        ):
            session.add(client)
            session.commit()
            session.refresh(client)

        response.headers["Location"] = f"/api/v1/clients/{client.id}"
        return client


@router.put("/{id}", response_model=ClientSchema)
def update_client(id: str, data: ClientInput):
    client_id = parse_id(id, "client")

    with get_session_factory()() as session:
        client = get_or_404(session, ClientModel, client_id, "client")

        if data.id != client_id:
            raise HTTPException(
                status_code=400,
                detail="The client ID in the body must match the URL",
            )

        for field, value in data.model_dump(exclude={"id"}).items():
            setattr(client, field, value)

        with conflict_on_integrity_error(
            session,
            "Could not update client because of a database constraint",
        ):
            session.commit()
            session.refresh(client)

        return client


@router.delete("/{id}")
def delete_client(id: str):
    client_id = parse_id(id, "client")

    with get_session_factory()() as session:
        with conflict_on_integrity_error(
            session,
            "Cannot delete client because orders still reference it",
        ):
            result = session.execute(
                delete(ClientModel).where(ClientModel.id == client_id)
            )
            if result.rowcount == 0:
                raise HTTPException(status_code=404, detail="Client not found")
            session.commit()

        return {"detail": "Client deleted successfully"}


@router.get(
    "/{id}/orders",
    response_model=list[OrderSchema],
    tags=["orders"],
)
def list_client_orders(id: str):
    client_id = parse_id(id, "client")

    with get_session_factory()() as session:
        get_or_404(session, ClientModel, client_id, "client")

        orders = (
            session.query(OrderModel)
            .filter(
                or_(
                    OrderModel.client_id == client_id,
                    OrderModel.ship_to_client_id == client_id,
                    OrderModel.bill_to_client_id == client_id,
                )
            )
            .order_by(OrderModel.id)
            .all()
        )

        return [
            {
                "id": order.id,
                "client_id": order.client_id,
                "order_date": order.order_date,
                "request_date": order.request_date,
                "reference": order.reference,
                "customer_po_number": order.customer_po_number,
                "order_status": order.order_status,
                "shipping_notes": order.shipping_notes,
                "warehouse_id": order.warehouse_id,
                "ship_to_client_id": order.ship_to_client_id,
                "bill_to_client_id": order.bill_to_client_id,
                "created_at": order.created_at,
                "updated_at": order.updated_at,
                "items": [
                    {
                        "item_id": item.item_id,
                        "amount": item.amount,
                        "unit_price": item.unit_price,
                    }
                    for item in sorted(order.items, key=lambda line: line.id)
                ],
            }
            for order in orders
        ]
