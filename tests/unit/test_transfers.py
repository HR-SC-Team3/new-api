import pytest
from fastapi import HTTPException, Response

from models import Inventory, Item, Location, Transfer, TransferItem
from routers import transfers
from schema_validations import MAX_INT32, TransferCreate, TransferInput


class _Query:
    def __init__(self, rows):
        self.rows = rows

    def filter(self, *_):
        return self

    def order_by(self, *_):
        return self

    def with_for_update(self):
        return self

    def count(self):
        return len(self.rows)

    def all(self):
        return self.rows


class _Session:
    def __init__(self):
        self.transfers = {}
        self.inventory = []
        self.locations = {1, 2}
        self.items = [1]
        self.added = []
        self.deleted = []
        self.committed = False

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def get(self, model, key, **_):
        if model is Location:
            return key if key in self.locations else None
        return self.transfers.get(key)

    def query(self, what):
        if what is Inventory:
            return _Query(self.inventory)
        if what is Transfer:
            return _Query(list(self.transfers.values()))
        assert what is Item.id
        return _Query(self.items)

    def add(self, row):
        self.added.append(row)

    def delete(self, row):
        self.deleted.append(row)

    def commit(self):
        self.committed = True
        for row in self.added:
            if isinstance(row, Transfer):
                row.id = 7

    def refresh(self, _):
        pass


@pytest.fixture
def session(monkeypatch):
    fake = _Session()
    monkeypatch.setattr(transfers, "get_session_factory", lambda: lambda: fake)
    return fake


def _transfer(session, status="Scheduled", source=1, target=2, lines=None):
    transfer = Transfer(
        id=1,
        reference="TRF",
        from_location_id=source,
        to_location_id=target,
        transfer_status=status,
        items=[
            TransferItem(item_id=item_id, amount=amount)
            for item_id, amount in lines or [(1, 4)]
        ],
    )
    session.transfers[1] = transfer
    return transfer


def _stock(session, item_id, location_id, on_hand):
    row = Inventory(
        item_id=item_id,
        location_id=location_id,
        quantity_on_hand=on_hand,
    )
    session.inventory.append(row)
    return row


def _data(**overrides):
    values = {
        "reference": "TRF",
        "from_location_id": 1,
        "to_location_id": 2,
        "items": [{"item_id": 1, "amount": 4}],
    }
    return {**values, **overrides}


def _status_of(call):
    with pytest.raises(HTTPException) as error:
        call()
    return error.value.status_code


def test_list_and_get_transfer(session):
    transfer = _transfer(session)

    assert transfers.list_transfers() == [transfer]
    assert transfers.get_transfer(1) is transfer
    assert transfers.list_transfer_items(1) == transfer.items
    assert transfers.transfer_id_from_path("1") == 1


def test_create_transfer_is_scheduled(session):
    response = Response()

    transfer = transfers.create_transfer(TransferCreate(**_data()), response)

    assert transfer.transfer_status == "Scheduled"
    assert response.headers["Location"] == "/api/v2/transfers/7"


@pytest.mark.parametrize(
    "overrides",
    [
        {"from_location_id": 9},
        {"to_location_id": 9},
        {"items": [{"item_id": 1, "amount": 1}] * 2},
        {"items": [{"item_id": 1, "amount": 1}, {"item_id": 2, "amount": 1}]},
    ],
)
def test_create_transfer_rejects_bad_references(session, overrides):
    data = TransferCreate(**_data(**overrides))

    assert (
        _status_of(lambda: transfers.create_transfer(data, Response())) == 400
    )
    assert not session.committed


def test_update_transfer_keeps_lines_when_items_omitted(session):
    transfer = _transfer(session)
    data = _data(id=1, reference="NEW")
    del data["items"]
    session.items = []  # The query asks for no item ids.

    transfers.update_transfer(TransferInput(**data), 1)

    assert transfer.reference == "NEW"
    assert [line.amount for line in transfer.items] == [4]


def test_update_transfer_replaces_lines(session):
    transfer = _transfer(session)
    data = TransferInput(**_data(id=1, items=[{"item_id": 1, "amount": 9}]))

    transfers.update_transfer(data, 1)

    assert [line.amount for line in transfer.items] == [9]


def test_update_transfer_rejects_other_body_id(session):
    _transfer(session)
    data = TransferInput(**_data(id=2))

    assert _status_of(lambda: transfers.update_transfer(data, 1)) == 400


def test_delete_transfer(session):
    transfer = _transfer(session)

    transfers.delete_transfer(1)

    assert session.deleted == [transfer]


def test_processed_transfer_is_protected(session):
    _transfer(session, status="Processed")
    data = TransferInput(**_data(id=1))

    assert _status_of(lambda: transfers.update_transfer(data, 1)) == 409
    assert _status_of(lambda: transfers.delete_transfer(1)) == 409
    assert _status_of(lambda: transfers.commit_transfer(1)) == 409
    assert not session.committed


def test_commit_unknown_transfer_returns_404(session):
    assert _status_of(lambda: transfers.commit_transfer(1)) == 404


def test_commit_moves_stock_and_creates_destination_in_item_order(session):
    transfer = _transfer(session, lines=[(2, 1), (1, 4)])
    first = _stock(session, 1, 1, 10)
    second = _stock(session, 2, 1, 10)

    transfers.commit_transfer(1)

    assert (first.quantity_on_hand, second.quantity_on_hand) == (6, 9)
    assert [row.item_id for row in session.added] == [1, 2]
    assert transfer.transfer_status == "Processed"


def test_commit_adds_to_existing_destination(session):
    _transfer(session)
    _stock(session, 1, 1, 10)
    target = _stock(session, 1, 2, 1)

    transfers.commit_transfer(1)

    assert target.quantity_on_hand == 5


def test_commit_without_enough_stock_returns_409(session):
    _transfer(session)
    _stock(session, 1, 1, 3)

    assert _status_of(lambda: transfers.commit_transfer(1)) == 409
    assert not session.committed


def test_commit_above_the_maximum_stock_returns_409(session):
    _transfer(session)
    _stock(session, 1, 1, 10)
    _stock(session, 1, 2, MAX_INT32)

    assert _status_of(lambda: transfers.commit_transfer(1)) == 409


def test_commit_to_the_same_location_at_maximum_stock(session):
    _transfer(session, target=1)
    row = _stock(session, 1, 1, MAX_INT32)

    transfers.commit_transfer(1)

    assert row.quantity_on_hand == MAX_INT32
