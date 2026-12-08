import pytest
from pydantic import ValidationError

from schema_validations import SupplierCreate, SupplierInput

MAX_INT32 = 2_147_483_647


def test_supplier_create_ignores_any_id():
    supplier = SupplierCreate(id="not-an-int", code="S1", name="Acme")

    assert not hasattr(supplier, "id")
    assert "id" not in supplier.model_dump()


@pytest.mark.parametrize("missing", ["code", "name"])
def test_supplier_create_requires_code_and_name(missing):
    data = {"code": "S1", "name": "Acme"}
    del data[missing]

    with pytest.raises(ValidationError):
        SupplierCreate(**data)


def test_supplier_input_id_is_optional_and_bounded():
    assert SupplierInput(code="S1", name="Acme").id is None
    assert SupplierInput(code="S1", name="Acme", id=MAX_INT32).id == MAX_INT32

    for bad in (0, -1, MAX_INT32 + 1):
        with pytest.raises(ValidationError):
            SupplierInput(code="S1", name="Acme", id=bad)
