import pytest
from pydantic import ValidationError

from schema_validations import WarehouseCreate, WarehouseInput

MAX_INT32 = 2_147_483_647


def test_warehouse_create_ignores_any_id():
    warehouse = WarehouseCreate(
        id="not-an-int",
        code="WH1",
        name="Main Warehouse",
    )

    assert not hasattr(warehouse, "id")
    assert "id" not in warehouse.model_dump()


@pytest.mark.parametrize("missing", ["code", "name"])
def test_warehouse_create_requires_code_and_name(missing):
    data = {"code": "WH1", "name": "Main Warehouse"}
    del data[missing]

    with pytest.raises(ValidationError):
        WarehouseCreate(**data)


def test_warehouse_input_id_is_optional_and_bounded():
    assert WarehouseInput(code="WH1", name="Main Warehouse").id is None

    assert (
        WarehouseInput(code="WH1", name="Main Warehouse", id=MAX_INT32).id
        == MAX_INT32
    )

    for bad in (0, -1, MAX_INT32 + 1):
        with pytest.raises(ValidationError):
            WarehouseInput(code="WH1", name="Main Warehouse", id=bad)
