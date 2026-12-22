"""Add editable environment reference profiles."""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0003_add_environment_profiles"
down_revision: Union[str, None] = "0002_add_run_outbox"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "environment_profiles",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("name", sa.String(length=80), nullable=False),
        sa.Column("name_key", sa.String(length=240), nullable=False),
        sa.Column("base_url", sa.String(length=2048), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("name_key", name="uq_environment_profiles_name_key"),
    )


def downgrade() -> None:
    op.drop_table("environment_profiles")
