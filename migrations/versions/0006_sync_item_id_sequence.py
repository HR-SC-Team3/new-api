"""Move the item id sequence past the existing item ids.

POST /items now takes the id from the sequence. Before this, it stored the id
that the client sent, which does not advance the sequence. Without this step a
generated id can collide with an existing item.

The sequence never moves backwards. downgrade() is a no-op: the old sequence
position is not stored, and a higher position is also valid for the old code.

Revision ID: 0006
Revises: 0005
"""

from typing import Sequence, Union

from alembic import op

revision: str = "0006"
down_revision: Union[str, Sequence[str], None] = "0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # An empty table gives no row, so the sequence stays as it is.
    op.execute(
        """
        SELECT setval(
            pg_get_serial_sequence('item', 'id'),
            GREATEST(MAX(id), (SELECT last_value FROM item_id_seq))
        )
        FROM item
        HAVING MAX(id) IS NOT NULL
        """
    )


def downgrade() -> None:
    pass
