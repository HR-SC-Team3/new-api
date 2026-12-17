from datetime import datetime
from typing import Annotated

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    NonNegativeFloat,
    NonNegativeInt,
    PositiveInt,
)

MAX_INT32 = 2_147_483_647
PositiveInt32 = Annotated[int, Field(gt=0, le=MAX_INT32)]
Int32 = Annotated[int, Field(ge=-MAX_INT32 - 1, le=MAX_INT32)]
# item.unit_weight is NUMERIC(8, 3).
UnitWeight = Annotated[float, Field(ge=0, le=99999.999)]
OrderUnitPrice = Annotated[float, Field(ge=0, le=99_999_999.99)]


class ItemAmount(BaseModel):
    """A `{item_id, amount}` line, embedded in orders and transfers."""

    model_config = ConfigDict(from_attributes=True)

    item_id: PositiveInt
    amount: PositiveInt
    unit_price: NonNegativeFloat | None = None


class Warehouse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    created_at: datetime | None = None
    updated_at: datetime | None = None
    id: PositiveInt
    code: str
    name: str
    address: str | None = None
    city: str | None = None
    zip_code: str | None = None
    province: str | None = None
    country: str | None = None
    contact_name: str | None = None
    contact_phone: str | None = None
    contact_email: str | None = None


class WarehouseCreate(BaseModel):
    code: str
    name: str
    address: str | None = None
    city: str | None = None
    zip_code: str | None = None
    province: str | None = None
    country: str | None = None
    contact_name: str | None = None
    contact_phone: str | None = None
    contact_email: str | None = None


class WarehouseInput(WarehouseCreate):
    id: PositiveInt32 | None = None


class Location(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    created_at: datetime | None = None
    updated_at: datetime | None = None
    id: PositiveInt
    warehouse_id: PositiveInt
    code: str
    name: str


class LocationCreate(BaseModel):
    warehouse_id: PositiveInt32
    code: str
    name: str


class LocationInput(LocationCreate):
    id: PositiveInt32


class Supplier(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    created_at: datetime | None = None
    updated_at: datetime | None = None
    id: PositiveInt
    code: str
    name: str
    address: str | None = None
    city: str | None = None
    zip_code: str | None = None
    province: str | None = None
    country: str | None = None
    contact_name: str | None = None
    phone_number: str | None = None
    reference: str | None = None


class SupplierCreate(BaseModel):
    # No id: the server generates it, and an id from the client is ignored.
    code: str
    name: str
    address: str | None = None
    city: str | None = None
    zip_code: str | None = None
    province: str | None = None
    country: str | None = None
    contact_name: str | None = None
    phone_number: str | None = None
    reference: str | None = None


class SupplierInput(SupplierCreate):
    # Optional: PUT takes the id from the URL.
    id: PositiveInt32 | None = None


class ItemGroup(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    created_at: datetime | None = None
    updated_at: datetime | None = None
    id: PositiveInt
    name: str
    description: str | None = None


class ItemGroupCreate(BaseModel):
    # No id: the server generates it, and an id from the client is ignored.
    name: str
    description: str | None = None


class ItemGroupInput(ItemGroupCreate):
    # Optional: PUT takes the id from the URL.
    id: PositiveInt32 | None = None


class Inventory(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    created_at: datetime | None = None
    updated_at: datetime | None = None
    item_id: PositiveInt
    location_id: PositiveInt
    quantity_on_hand: NonNegativeInt
    quantity_expected: NonNegativeInt
    quantity_ordered: NonNegativeInt
    quantity_allocated: NonNegativeInt


class InventoryInput(BaseModel):
    item_id: PositiveInt32
    location_id: PositiveInt32
    quantity_on_hand: NonNegativeInt
    quantity_expected: NonNegativeInt
    quantity_ordered: NonNegativeInt
    quantity_allocated: NonNegativeInt


class Order(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    created_at: datetime | None = None
    updated_at: datetime | None = None
    id: PositiveInt
    client_id: PositiveInt
    order_date: datetime
    request_date: datetime
    reference: str
    customer_po_number: str
    order_status: str
    shipping_notes: str | None
    warehouse_id: PositiveInt
    ship_to_client_id: PositiveInt
    bill_to_client_id: PositiveInt
    items: list[ItemAmount]


class OrderLineItem(BaseModel):
    """A `{item_id, amount}` line of an order or a transfer."""

    model_config = ConfigDict(from_attributes=True)
    item_id: PositiveInt32
    amount: PositiveInt32


class OrderLineItemInput(BaseModel):
    item_id: PositiveInt32
    amount: PositiveInt32
    unit_price: OrderUnitPrice | None = None


class Transfer(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    created_at: datetime | None = None
    updated_at: datetime | None = None
    id: PositiveInt
    reference: str
    from_location_id: PositiveInt
    to_location_id: PositiveInt
    transfer_status: str
    items: list[OrderLineItem]


class TransferCreate(BaseModel):
    # No id and no status: the server sets both, and ignores them in a body.
    reference: str
    from_location_id: PositiveInt32
    to_location_id: PositiveInt32
    items: list[OrderLineItem] = []


class TransferInput(TransferCreate):
    id: PositiveInt32
    # Omitted items keep the stored lines.
    items: list[OrderLineItem] | None = None


class OrderCreate(BaseModel):
    client_id: PositiveInt32
    order_date: datetime
    request_date: datetime
    reference: str
    customer_po_number: str
    order_status: str
    shipping_notes: str | None = None
    warehouse_id: PositiveInt32
    ship_to_client_id: PositiveInt32
    bill_to_client_id: PositiveInt32
    items: list[OrderLineItemInput] | None = None


class OrderInput(OrderCreate):
    id: PositiveInt32


class Shipment(BaseModel):
    created_at: datetime | None = None
    updated_at: datetime | None = None
    id: PositiveInt
    reference: str
    order_id: PositiveInt
    shipment_date: datetime
    shipment_type: str
    shipment_status: str
    carrier_name: str
    shipping_method: str
    payment_type: str
    items: list[ItemAmount] | None = None


class Client(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    created_at: datetime | None = None
    updated_at: datetime | None = None
    id: PositiveInt
    name: str
    address: str
    city: str
    zip_code: str
    province: str
    country: str
    contact_name: str
    contact_phone: str
    contact_email: str


class ClientCreate(BaseModel):
    # No id: the server generates it, and an id from the client is ignored.
    name: str
    address: str
    city: str
    zip_code: str
    province: str
    country: str
    contact_name: str
    contact_phone: str
    contact_email: str


class ClientInput(ClientCreate):
    id: PositiveInt32


class ItemType(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    created_at: datetime | None = None
    updated_at: datetime | None = None
    id: PositiveInt
    name: str
    description: str | None = None


class ItemTypeCreate(BaseModel):
    # No id: the server generates it, and an id from the client is ignored.
    name: str
    description: str | None = None


class ItemTypeInput(ItemTypeCreate):
    # Optional: PUT takes the id from the URL.
    id: PositiveInt32 | None = None


class Item(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: PositiveInt
    code: str
    description: str | None = None
    barcode: str | None = None
    model_number: str | None = None
    commodity_code: int | None = None
    unit_weight: float | None = None
    item_line_id: PositiveInt | None = None
    item_group_id: PositiveInt | None = None
    item_type_id: PositiveInt | None = None
    min_purchase_qty: PositiveInt | None = None
    case_size: PositiveInt | None = None
    packaging_type: str | None = None
    order_multiple: PositiveInt | None = None
    supplier_id: PositiveInt | None = None
    supplier_sku: str | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None


class ItemCreate(BaseModel):
    # No id: the server generates it, and an id from the client is ignored.
    code: str
    description: str | None = None
    barcode: str | None = None
    model_number: str | None = None
    commodity_code: Int32 | None = None
    unit_weight: UnitWeight | None = None
    item_line_id: PositiveInt32 | None = None
    item_group_id: PositiveInt32 | None = None
    item_type_id: PositiveInt32 | None = None
    min_purchase_qty: PositiveInt32 | None = None
    case_size: PositiveInt32 | None = None
    packaging_type: str | None = None
    order_multiple: PositiveInt32 | None = None
    supplier_id: PositiveInt32 | None = None
    supplier_sku: str | None = None


class ItemInput(ItemCreate):
    id: PositiveInt32


class InventoryTotals(BaseModel):
    item_id: PositiveInt
    quantity_on_hand: int
    quantity_expected: int
    quantity_ordered: int
    quantity_allocated: int


class ItemLine(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    created_at: datetime | None = None
    updated_at: datetime | None = None
    id: PositiveInt
    name: str
    description: str | None = None


class ItemLineCreate(BaseModel):
    name: str
    description: str | None = None


class ItemLineInput(ItemLineCreate):
    id: PositiveInt32 | None = None
