from fastapi import APIRouter, HTTPException, Response, status

from db import get_session_factory
from models import Item as ItemModel, Supplier as SupplierModel
from routers.common import (
    conflict_on_integrity_error,
    get_or_404,
    parse_id,
)
from schema_validations import (
    Item as ItemSchema,
    Supplier as SupplierSchema,
    SupplierCreate,
    SupplierInput,
)

router = APIRouter(prefix="/api/v1/suppliers", tags=["suppliers"])

DUPLICATE_CODE = "A supplier with this code already exists"


@router.get("", response_model=list[SupplierSchema])
def list_suppliers():
    with get_session_factory()() as session:
        return session.query(SupplierModel).order_by(SupplierModel.id).all()


@router.get("/{id}", response_model=SupplierSchema)
def get_supplier(id: str):
    supplier_id = parse_id(id, "supplier")

    with get_session_factory()() as session:
        return get_or_404(session, SupplierModel, supplier_id, "supplier")


@router.post(
    "", response_model=SupplierSchema, status_code=status.HTTP_201_CREATED
)
def create_supplier(data: SupplierCreate, response: Response):
    with get_session_factory()() as session:
        supplier = SupplierModel(**data.model_dump())
        session.add(supplier)

        with conflict_on_integrity_error(session, DUPLICATE_CODE):
            session.commit()
            session.refresh(supplier)

        response.headers["Location"] = f"/api/v1/suppliers/{supplier.id}"

        return supplier


@router.put("/{id}", response_model=SupplierSchema)
def update_supplier(id: str, data: SupplierInput):
    supplier_id = parse_id(id, "supplier")

    with get_session_factory()() as session:
        supplier = get_or_404(session, SupplierModel, supplier_id, "supplier")

        if data.id is not None and data.id != supplier_id:
            raise HTTPException(
                status_code=400,
                detail="The supplier ID in the body must match the URL",
            )

        for field, value in data.model_dump(exclude={"id"}).items():
            setattr(supplier, field, value)

        with conflict_on_integrity_error(session, DUPLICATE_CODE):
            session.commit()
            session.refresh(supplier)

        return supplier


@router.delete("/{id}")
def delete_supplier(id: str):
    supplier_id = parse_id(id, "supplier")

    with get_session_factory()() as session:
        supplier = get_or_404(session, SupplierModel, supplier_id, "supplier")

        # The item.supplier_id foreign key blocks a dangling id.
        with conflict_on_integrity_error(
            session, "Cannot delete supplier because items still reference it"
        ):
            session.delete(supplier)
            session.commit()

        return {"detail": "Supplier deleted successfully"}


@router.get("/{id}/items", response_model=list[ItemSchema], tags=["items"])
def list_supplier_items(id: str):
    supplier_id = parse_id(id, "supplier")

    with get_session_factory()() as session:
        get_or_404(session, SupplierModel, supplier_id, "supplier")

        return (
            session.query(ItemModel)
            .filter(ItemModel.supplier_id == supplier_id)
            .order_by(ItemModel.id)
            .all()
        )
