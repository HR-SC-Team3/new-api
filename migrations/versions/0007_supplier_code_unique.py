"""unique constraint on supplier.code

Revision ID: 0007
Revises: 0006
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0007"
down_revision: Union[str, Sequence[str], None] = "0006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # No policy says which supplier to keep, so this never deletes rows.
    duplicates = op.get_bind().execute(sa.text(
        "SELECT count(*) FROM (SELECT 1 FROM supplier "
        "GROUP BY code HAVING count(*) > 1) AS d"
    )).scalar_one()
    if duplicates:
        raise RuntimeError(
            f"Cannot add a unique constraint: {duplicates} supplier code(s) "
            "are used by more than one supplier. Fix them by hand, then retry."
        )
    op.create_unique_constraint("uq_supplier_code", "supplier", ["code"])


def downgrade() -> None:
    op.drop_constraint("uq_supplier_code", "supplier", type_="unique")
