"""Persist k6 and JMeter executable locations."""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0004_add_engine_configuration"
down_revision: Union[str, None] = "0003_add_environment_profiles"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "engine_configuration",
        sa.Column("id", sa.String(length=16), nullable=False),
        sa.Column("k6_path", sa.Text(), nullable=True),
        sa.Column("jmeter_path", sa.Text(), nullable=True),
        sa.PrimaryKeyConstraint("id"),
    )


def downgrade() -> None:
    op.drop_table("engine_configuration")
