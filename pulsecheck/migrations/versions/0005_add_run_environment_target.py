"""Persist environment and target snapshots on performance runs."""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0005_add_run_environment_target"
down_revision: Union[str, None] = "0004_add_engine_configuration"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "runs",
        sa.Column("environment_id", sa.String(length=36), nullable=True),
    )
    op.add_column(
        "runs",
        sa.Column(
            "environment_name",
            sa.String(length=80),
            nullable=False,
            server_default="Local machine",
        ),
    )
    op.add_column(
        "runs",
        sa.Column(
            "target_url",
            sa.String(length=2048),
            nullable=False,
            server_default="http://127.0.0.1:8080/health",
        ),
    )


def downgrade() -> None:
    op.drop_column("runs", "target_url")
    op.drop_column("runs", "environment_name")
    op.drop_column("runs", "environment_id")
