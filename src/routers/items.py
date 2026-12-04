from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    Response,
    status,
)
from sqlalchemy import func

from db import get_session_factory
from models import (
    Inventory as InventoryModel,
    Item as ItemModel,
    ItemGroup,
    ItemLine,
    ItemType,
    Supplier,
)
from routers.common import (
    conflict_on_integrity_error,
    get_or_404,
    parse_id,
    require_json_content_type,
)
from schema_validations import (
    Inventory as InventorySchema,
    InventoryTotals,
    Item as ItemSchema,
    ItemCreate,
    ItemInput,
)

router = APIRouter(
    prefix="/api/v1/items",
    tags=["items"],
    dependencies=[Depends(require_json_content_type)],
)


def check_foreign_keys(session, data):
    foreign_keys = {
        "item_line_id": ItemLine,
        "item_group_id": ItemGroup,
        "item_type_id": ItemType,
        "supplier_id": Supplier,
    }

    for field, model in foreign_keys.items():
        value = getattr(data, field)

        if value is not None and session.get(model, value) is None:
            raise HTTPException(
                status_code=400,
                detail=f"Invalid {field}",
            )


@router.get("", response_model=list[ItemSchema])
def list_items():
    with get_session_factory()() as session:
        items = session.query(ItemModel).order_by(ItemModel.id).all()

        return items


@router.get("/{id}", response_model=ItemSchema)
def get_item(id: str):
    item_id = parse_id(id, "item")

    with get_session_factory()() as session:
        item = get_or_404(session, ItemModel, item_id, "item")

        return item


@router.post(
    "", response_model=ItemSchema, status_code=status.HTTP_201_CREATED
)
def create_item(data: ItemCreate, response: Response):
    with get_session_factory()() as session:
        check_foreign_keys(session, data)

        item = ItemModel(**data.model_dump())

        with conflict_on_integrity_error(
            session, "Could not create item because of a database constraint"
        ):
            session.add(item)
            session.commit()
            session.refresh(item)

        response.headers["Location"] = f"/api/v1/items/{item.id}"

        return item


@router.put("/{id}", response_model=ItemSchema)
def save_item(id: str, data: ItemInput):
    item_id = parse_id(id, "item")

    with get_session_factory()() as session:
        item = get_or_404(session, ItemModel, item_id, "item")

        if data.id != item_id:
            raise HTTPException(
                status_code=400,
                detail="The item ID in the body must match the URL",
            )

        check_foreign_keys(session, data)

        for field, value in data.model_dump().items():
            setattr(item, field, value)

        with conflict_on_integrity_error(
            session, "Could not update item because of a database constraint"
        ):
            session.commit()
            session.refresh(item)

        return item


@router.delete("/{id}", status_code=status.HTTP_200_OK)
def delete_item(id: str):
    item_id = parse_id(id, "item")

    with get_session_factory()() as session:
        item = get_or_404(session, ItemModel, item_id, "item")

        with conflict_on_integrity_error(
            session,
            "Cannot delete item because it is being used by another resource",
        ):
            session.delete(item)
            session.commit()

        return {"detail": "Item deleted successfully"}


@router.get(
    "/{id}/inventory",
    response_model=list[InventorySchema],
    tags=["inventories"],
)
def get_item_inventory(id: str):
    item_id = parse_id(id, "item")

    with get_session_factory()() as session:
        get_or_404(session, ItemModel, item_id, "item")

        inventory = (
            session.query(InventoryModel)
            .filter(InventoryModel.item_id == item_id)
            .all()
        )

        result = []

        for record in inventory:
            result.append(
                {
                    "item_id": record.item_id,
                    "location_id": record.location_id,
                    "quantity_on_hand": record.quantity_on_hand or 0,
                    "quantity_expected": record.quantity_expected or 0,
                    "quantity_ordered": record.quantity_ordered or 0,
                    "quantity_allocated": record.quantity_allocated or 0,
                    "created_at": record.created_at,
                    "updated_at": record.updated_at,
                }
            )

        return result


@router.get(
    "/{id}/inventory/totals",
    response_model=InventoryTotals,
    tags=["inventories"],
)
def get_item_inventory_totals(id: str):
    item_id = parse_id(id, "item")

    with get_session_factory()() as session:
        get_or_404(session, ItemModel, item_id, "item")

        totals = (
            session.query(
                func.coalesce(
                    func.sum(InventoryModel.quantity_on_hand), 0
                ).label("quantity_on_hand"),
                func.coalesce(
                    func.sum(InventoryModel.quantity_expected), 0
                ).label("quantity_expected"),
                func.coalesce(
                    func.sum(InventoryModel.quantity_ordered), 0
                ).label("quantity_ordered"),
                func.coalesce(
                    func.sum(InventoryModel.quantity_allocated), 0
                ).label("quantity_allocated"),
            )
            .filter(InventoryModel.item_id == item_id)
            .one()
        )

        return {
            "item_id": item_id,
            "quantity_on_hand": totals.quantity_on_hand,
            "quantity_expected": totals.quantity_expected,
            "quantity_ordered": totals.quantity_ordered,
            "quantity_allocated": totals.quantity_allocated,
        }
