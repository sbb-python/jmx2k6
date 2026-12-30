"""Support OAuth client credentials alongside existing password grants."""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0010_oauth_grant_type"
down_revision: Union[str, None] = "0009_add_run_thresholds"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "oauth_profiles",
        sa.Column("grant_type", sa.String(24), nullable=False, server_default="password"),
    )


def downgrade() -> None:
    op.drop_column("oauth_profiles", "grant_type")
