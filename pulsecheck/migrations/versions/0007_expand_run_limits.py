"""Expand bounded run limits for higher-throughput local tests."""

from typing import Sequence, Union

from alembic import op

revision: str = "0007_expand_run_limits"
down_revision: Union[str, None] = "0006_add_service_catalog_and_oauth"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    if op.get_bind().dialect.name == "sqlite":
        return
    op.drop_constraint("ck_runs_vus", "runs", type_="check")
    op.drop_constraint("ck_runs_duration", "runs", type_="check")
    op.create_check_constraint(
        "ck_runs_vus",
        "runs",
        "virtual_users BETWEEN 1 AND 50",
    )
    op.create_check_constraint(
        "ck_runs_duration",
        "runs",
        "duration_seconds BETWEEN 1 AND 300",
    )


def downgrade() -> None:
    if op.get_bind().dialect.name == "sqlite":
        return
    op.drop_constraint("ck_runs_vus", "runs", type_="check")
    op.drop_constraint("ck_runs_duration", "runs", type_="check")
    op.create_check_constraint(
        "ck_runs_vus",
        "runs",
        "virtual_users BETWEEN 1 AND 3",
    )
    op.create_check_constraint(
        "ck_runs_duration",
        "runs",
        "duration_seconds BETWEEN 1 AND 30",
    )
