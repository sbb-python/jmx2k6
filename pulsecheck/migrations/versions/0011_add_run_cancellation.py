"""Add run cancellation and worker heartbeat tracking."""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0011_add_run_cancellation"
down_revision: Union[str, None] = "0010_oauth_grant_type"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("runs", sa.Column("cancel_requested_at", sa.DateTime(timezone=True)))
    op.add_column("runs", sa.Column("heartbeat_at", sa.DateTime(timezone=True)))
    op.add_column("runs", sa.Column("claim_id", sa.String(36)))
    # SQLite constraints are upgraded at application startup.
    if op.get_bind().dialect.name == "sqlite":
        return
    op.drop_constraint("ck_runs_status", "runs", type_="check")
    op.create_check_constraint(
        "ck_runs_status",
        "runs",
        "status IN ('QUEUED', 'RUNNING', 'COMPLETED', 'FAILED', 'CANCELLED')",
    )


def downgrade() -> None:
    if op.get_bind().dialect.name != "sqlite":
        op.execute("UPDATE runs SET status = 'FAILED' WHERE status = 'CANCELLED'")
        op.drop_constraint("ck_runs_status", "runs", type_="check")
        op.create_check_constraint(
            "ck_runs_status",
            "runs",
            "status IN ('QUEUED', 'RUNNING', 'COMPLETED', 'FAILED')",
        )
    op.drop_column("runs", "claim_id")
    op.drop_column("runs", "heartbeat_at")
    op.drop_column("runs", "cancel_requested_at")
