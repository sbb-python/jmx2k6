from collections.abc import AsyncIterator

from alembic.migration import MigrationContext
from alembic.operations import Operations
from fastapi import Request
from sqlalchemy import Connection, inspect
from sqlalchemy.ext.asyncio import AsyncSession

from .limits import HARD_MAX_DURATION_SECONDS, HARD_MAX_VIRTUAL_USERS


def upgrade_sqlite_run_environment_schema(connection: Connection) -> None:
    columns = {
        column["name"]
        for column in inspect(connection).get_columns("runs")
    }
    additions = {
        "environment_id": "VARCHAR(36)",
        "environment_name": "VARCHAR(80) NOT NULL DEFAULT 'Local machine'",
        "target_url": (
            "VARCHAR(2048) NOT NULL DEFAULT 'http://127.0.0.1:8080/health'"
        ),
        "endpoint_id": "VARCHAR(36)",
        "endpoint_name": (
            "VARCHAR(120) NOT NULL DEFAULT 'Local health check'"
        ),
        "http_method": "VARCHAR(8) NOT NULL DEFAULT 'GET'",
        "request_body": "TEXT",
        "oauth_profile_id": "VARCHAR(36)",
        "thresholds": "JSON",
        "cancel_requested_at": "DATETIME",
        "heartbeat_at": "DATETIME",
        "claim_id": "VARCHAR(36)",
        "load_profile": "JSON",
        "scenario_plan": "JSON",
    }
    for column_name, definition in additions.items():
        if column_name not in columns:
            connection.exec_driver_sql(
                f"ALTER TABLE runs ADD COLUMN {column_name} {definition}"
            )

    constraints = {
        constraint["name"]: constraint.get("sqltext", "")
        for constraint in inspect(connection).get_check_constraints("runs")
    }
    users_check = constraints.get("ck_runs_vus", "")
    duration_check = constraints.get("ck_runs_duration", "")
    status_check = constraints.get("ck_runs_status", "")
    if (
        str(HARD_MAX_VIRTUAL_USERS) in users_check
        and str(HARD_MAX_DURATION_SECONDS) in duration_check
        and "CANCELLED" in status_check
    ):
        return

    operations = Operations(MigrationContext.configure(connection))
    with operations.batch_alter_table("runs") as batch:
        if status_check:
            batch.drop_constraint("ck_runs_status", type_="check")
        batch.create_check_constraint(
            "ck_runs_status",
            "status IN ('QUEUED', 'RUNNING', 'COMPLETED', 'FAILED', 'CANCELLED')",
        )
        if users_check:
            batch.drop_constraint("ck_runs_vus", type_="check")
        if duration_check:
            batch.drop_constraint("ck_runs_duration", type_="check")
        batch.create_check_constraint(
            "ck_runs_vus",
            f"virtual_users BETWEEN 1 AND {HARD_MAX_VIRTUAL_USERS}",
        )
        batch.create_check_constraint(
            "ck_runs_duration",
            f"duration_seconds BETWEEN 1 AND {HARD_MAX_DURATION_SECONDS}",
        )


async def get_session(request: Request) -> AsyncIterator[AsyncSession]:
    session_factory = request.app.state.session_factory
    async with session_factory() as session:
        yield session


def upgrade_sqlite_oauth_schema(connection: Connection) -> None:
    columns = {column["name"] for column in inspect(connection).get_columns("oauth_profiles")}
    if "grant_type" not in columns:
        connection.exec_driver_sql(
            "ALTER TABLE oauth_profiles ADD COLUMN grant_type VARCHAR(24) NOT NULL DEFAULT 'password'"
        )
