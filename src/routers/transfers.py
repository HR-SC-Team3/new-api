from fastapi import APIRouter, Depends, HTTPException, Response, status

from db import get_session_factory
from models import (
    Inventory as InventoryModel,
    Item,
    Location,
    Transfer as TransferModel,
    TransferItem as TransferItemModel,
)
from routers.common import (
    conflict_on_integrity_error,
    get_or_404,
    parse_id,
)
from schema_validations import (
    MAX_INT32,
    OrderLineItem,
    Transfer as TransferSchema,
    TransferCreate,
    TransferInput,
)

router = APIRouter(prefix="/api/v2/transfers", tags=["transfers"])

SCHEDULED = "Scheduled"
PROCESSED = "Processed"


def transfer_id_from_path(id: str) -> int:
    # A dependency, so a malformed id gives 400 before the body is checked.
    return parse_id(id, "transfer")


def lock_transfer(session, transfer_id: int) -> TransferModel:
    """Load a transfer and lock its row, or raise 404.

    The lock makes a second write wait, so it sees a finished commit.
    """
    transfer = session.get(TransferModel, transfer_id, with_for_update=True)
    if transfer is None:
        raise HTTPException(status_code=404, detail="Transfer not found")

    return transfer


def reject_processed(transfer: TransferModel) -> None:
    # A processed transfer is the record of stock that already moved.
    if transfer.transfer_status == PROCESSED:
        raise HTTPException(
            status_code=409,
            detail="A processed transfer cannot be changed or deleted",
        )


def check_references(session, data: TransferCreate) -> None:
    for field in ("from_location_id", "to_location_id"):
        if session.get(Location, getattr(data, field)) is None:
            raise HTTPException(status_code=400, detail=f"Invalid {field}")

    item_ids = [line.item_id for line in data.items or []]
    if len(item_ids) != len(set(item_ids)):
        raise HTTPException(status_code=400, detail="Duplicate item_id")

    found = session.query(Item.id).filter(Item.id.in_(item_ids)).count()
    if found != len(item_ids):
        raise HTTPException(status_code=400, detail="Invalid item_id")


def make_transfer_items(
    lines: list[OrderLineItem],
) -> list[TransferItemModel]:
    return [TransferItemModel(**line.model_dump()) for line in lines]


def move_stock(session, transfer: TransferModel) -> None:
    """Move every line from the source to the destination.

    All lines are checked before any row changes.
    """
    amounts: dict[int, int] = {}
    for line in transfer.items:
        amounts[line.item_id] = amounts.get(line.item_id, 0) + line.amount

    # One ordered query locks the rows, so two commits cannot deadlock.
    locked = (
        session.query(InventoryModel)
        .filter(
            InventoryModel.item_id.in_(amounts),
            InventoryModel.location_id.in_(
                [transfer.from_location_id, transfer.to_location_id]
            ),
        )
        .order_by(InventoryModel.item_id, InventoryModel.location_id)
        .with_for_update()
        .all()
    )
    rows = {(row.item_id, row.location_id): row for row in locked}

    for item_id, amount in amounts.items():
        source = rows.get((item_id, transfer.from_location_id))
        if source is None or (source.quantity_on_hand or 0) < amount:
            raise HTTPException(
                status_code=409,
                detail=f"Not enough stock for item {item_id}",
            )

        target = rows.get((item_id, transfer.to_location_id))
        # Equal locations share one row, so its stock does not grow.
        if (
            target
            and target is not source
            and (target.quantity_on_hand or 0) + amount > MAX_INT32
        ):
            raise HTTPException(
                status_code=409,
                detail=f"Too much stock for item {item_id}",
            )

    # New destination rows are inserted in item order. Two commits then take
    # the same key order and cannot deadlock.
    for item_id, amount in sorted(amounts.items()):
        rows[item_id, transfer.from_location_id].quantity_on_hand -= amount

        target = rows.get((item_id, transfer.to_location_id))
        if target is None:
            session.add(
                InventoryModel(
                    item_id=item_id,
                    location_id=transfer.to_location_id,
                    quantity_on_hand=amount,
                    quantity_expected=0,
                    quantity_ordered=0,
                    quantity_allocated=0,
                )
            )
        else:
            target.quantity_on_hand = (target.quantity_on_hand or 0) + amount


@router.get("", response_model=list[TransferSchema])
def list_transfers():
    with get_session_factory()() as session:
        return session.query(TransferModel).order_by(TransferModel.id).all()


@router.get("/{id}", response_model=TransferSchema)
def get_transfer(transfer_id: int = Depends(transfer_id_from_path)):
    with get_session_factory()() as session:
        return get_or_404(session, TransferModel, transfer_id, "transfer")


@router.post(
    "",
    response_model=TransferSchema,
    status_code=status.HTTP_201_CREATED,
)
def create_transfer(data: TransferCreate, response: Response):
    with get_session_factory()() as session:
        check_references(session, data)
        transfer = TransferModel(
            **data.model_dump(exclude={"items"}),
            transfer_status=SCHEDULED,
        )
        transfer.items = make_transfer_items(data.items)

        with conflict_on_integrity_error(
            session,
            "Could not create transfer because of a database constraint",
        ):
            session.add(transfer)
            session.commit()
            session.refresh(transfer)

        response.headers["Location"] = f"/api/v2/transfers/{transfer.id}"
        return transfer


@router.put("/{id}", response_model=TransferSchema)
def update_transfer(
    data: TransferInput,
    transfer_id: int = Depends(transfer_id_from_path),
):
    with get_session_factory()() as session:
        transfer = lock_transfer(session, transfer_id)
        reject_processed(transfer)

        if data.id != transfer_id:
            raise HTTPException(
                status_code=400,
                detail="The transfer ID in the body must match the URL",
            )

        check_references(session, data)
        for field, value in data.model_dump(exclude={"id", "items"}).items():
            setattr(transfer, field, value)
        if data.items is not None:
            transfer.items = make_transfer_items(data.items)

        with conflict_on_integrity_error(
            session,
            "Could not update transfer because of a database constraint",
        ):
            session.commit()
            session.refresh(transfer)

        return transfer


@router.delete("/{id}", status_code=status.HTTP_200_OK)
def delete_transfer(transfer_id: int = Depends(transfer_id_from_path)):
    with get_session_factory()() as session:
        transfer = lock_transfer(session, transfer_id)
        reject_processed(transfer)

        with conflict_on_integrity_error(
            session,
            "Cannot delete transfer because it is being used by another "
            "resource",
        ):
            session.delete(transfer)
            session.commit()

        return {"detail": "Transfer deleted successfully"}


@router.get("/{id}/items", response_model=list[OrderLineItem])
def list_transfer_items(transfer_id: int = Depends(transfer_id_from_path)):
    with get_session_factory()() as session:
        transfer = get_or_404(session, TransferModel, transfer_id, "transfer")
        return transfer.items


@router.put("/{id}/commit", response_model=TransferSchema)
def commit_transfer(transfer_id: int = Depends(transfer_id_from_path)):
    with get_session_factory()() as session:
        transfer = lock_transfer(session, transfer_id)
        if transfer.transfer_status != SCHEDULED:
            raise HTTPException(
                status_code=409,
                detail="Only a scheduled transfer can be committed",
            )

        with conflict_on_integrity_error(
            session,
            "Could not commit transfer because of a database constraint",
        ):
            move_stock(session, transfer)
            transfer.transfer_status = PROCESSED
            session.commit()
            session.refresh(transfer)

        return transfer
