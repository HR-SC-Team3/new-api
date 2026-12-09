"""warehouse code unique

Revision ID: 81f698e4318d
Revises: 0007
Create Date: 2026-12-09 12:50:09.698426

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "81f698e4318d"
down_revision: Union[str, Sequence[str], None] = "0007"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Check whether warehouse codes are duplicated.
    duplicates = (
        op.get_bind()
        .execute(
            sa.text(
                "SELECT count(*) FROM (SELECT 1 FROM warehouse "
                "GROUP BY code HAVING count(*) > 1) AS d"
            )
        )
        .scalar_one()
    )

    if duplicates:
        raise RuntimeError(
            f"Cannot add a unique constraint: {duplicates} warehouse "
            "code(s) are used by more than one warehouse. "
            "Fix them by hand, then retry."
        )

    op.create_unique_constraint(
        "uq_warehouse_code",
        "warehouse",
        ["code"],
    )


def downgrade() -> None:
    op.drop_constraint(
        "uq_warehouse_code",
        "warehouse",
        type_="unique",
    )
