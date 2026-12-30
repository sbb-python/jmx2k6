"""Add microservice endpoints and encrypted OAuth profiles."""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0006_add_service_catalog_and_oauth"
down_revision: Union[str, None] = "0005_add_run_environment_target"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "oauth_profiles",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("name", sa.String(length=80), nullable=False),
        sa.Column("name_key", sa.String(length=240), nullable=False),
        sa.Column("token_url", sa.String(length=2048), nullable=False),
        sa.Column(
            "client_auth_method",
            sa.String(length=8),
            server_default="basic",
            nullable=False,
        ),
        sa.Column("scopes", sa.Text(), nullable=False),
        sa.Column("credentials_encrypted", sa.Text(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("name_key", name="uq_oauth_profiles_name_key"),
    )
    op.create_table(
        "microservices",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("name_key", sa.String(length=360), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("default_oauth_profile_id", sa.String(length=36), nullable=True),
        sa.ForeignKeyConstraint(
            ["default_oauth_profile_id"],
            ["oauth_profiles.id"],
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("name_key", name="uq_microservices_name_key"),
    )
    op.create_table(
        "service_base_urls",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("service_id", sa.String(length=36), nullable=False),
        sa.Column("environment_id", sa.String(length=36), nullable=False),
        sa.Column("base_url", sa.String(length=2048), nullable=False),
        sa.ForeignKeyConstraint(
            ["environment_id"],
            ["environment_profiles.id"],
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(["service_id"], ["microservices.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "service_id",
            "environment_id",
            name="uq_service_base_urls_service_environment",
        ),
    )
    op.create_table(
        "service_endpoints",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("service_id", sa.String(length=36), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("name_key", sa.String(length=360), nullable=False),
        sa.Column("path", sa.String(length=2048), nullable=False),
        sa.Column("method", sa.String(length=8), nullable=False),
        sa.Column("request_body", sa.Text(), nullable=True),
        sa.Column("oauth_profile_id", sa.String(length=36), nullable=True),
        sa.ForeignKeyConstraint(["service_id"], ["microservices.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["oauth_profile_id"],
            ["oauth_profiles.id"],
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "service_id",
            "name_key",
            name="uq_service_endpoints_service_name_key",
        ),
    )
    op.add_column("runs", sa.Column("endpoint_id", sa.String(length=36), nullable=True))
    op.add_column(
        "runs",
        sa.Column(
            "endpoint_name",
            sa.String(length=120),
            nullable=False,
            server_default="Local health check",
        ),
    )
    op.add_column(
        "runs",
        sa.Column("http_method", sa.String(length=8), nullable=False, server_default="GET"),
    )
    op.add_column("runs", sa.Column("request_body", sa.Text(), nullable=True))
    op.add_column("runs", sa.Column("oauth_profile_id", sa.String(length=36), nullable=True))


def downgrade() -> None:
    op.drop_column("runs", "oauth_profile_id")
    op.drop_column("runs", "request_body")
    op.drop_column("runs", "http_method")
    op.drop_column("runs", "endpoint_name")
    op.drop_column("runs", "endpoint_id")
    op.drop_table("service_endpoints")
    op.drop_table("service_base_urls")
    op.drop_table("microservices")
    op.drop_table("oauth_profiles")
