from datetime import datetime
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.mutable import MutableDict
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column
from sqlalchemy.types import JSON

from .limits import HARD_MAX_DURATION_SECONDS, HARD_MAX_VIRTUAL_USERS


class Base(DeclarativeBase):
    pass


JSON_DOCUMENT = MutableDict.as_mutable(JSON().with_variant(JSONB(), "postgresql"))


class RunRecord(Base):
    __tablename__ = "runs"
    __table_args__ = (
        CheckConstraint("tool IN ('k6', 'jmeter')", name="ck_runs_tool"),
        CheckConstraint(
            "status IN ('QUEUED', 'RUNNING', 'COMPLETED', 'FAILED', 'CANCELLED')",
            name="ck_runs_status",
        ),
        CheckConstraint(
            f"virtual_users BETWEEN 1 AND {HARD_MAX_VIRTUAL_USERS}",
            name="ck_runs_vus",
        ),
        CheckConstraint(
            f"duration_seconds BETWEEN 1 AND {HARD_MAX_DURATION_SECONDS}",
            name="ck_runs_duration",
        ),
        Index("ix_runs_created_at", "created_at"),
        Index("ix_runs_status_created_at", "status", "created_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    tool: Mapped[str] = mapped_column(String(16), nullable=False)
    scenario_id: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
        default="local-health-check",
    )
    environment_id: Mapped[str | None] = mapped_column(String(36))
    environment_name: Mapped[str] = mapped_column(
        String(80),
        nullable=False,
        default="Local machine",
        server_default="Local machine",
    )
    target_url: Mapped[str] = mapped_column(
        String(2048),
        nullable=False,
        default="http://127.0.0.1:8080/health",
        server_default=text("'http://127.0.0.1:8080/health'"),
    )
    endpoint_id: Mapped[str | None] = mapped_column(String(36))
    endpoint_name: Mapped[str] = mapped_column(
        String(120),
        nullable=False,
        default="Local health check",
        server_default="Local health check",
    )
    http_method: Mapped[str] = mapped_column(
        String(8),
        nullable=False,
        default="GET",
        server_default="GET",
    )
    request_body: Mapped[str | None] = mapped_column(Text)
    oauth_profile_id: Mapped[str | None] = mapped_column(String(36))
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    virtual_users: Mapped[int] = mapped_column(Integer, nullable=False)
    duration_seconds: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    metrics: Mapped[dict[str, Any] | None] = mapped_column(JSON_DOCUMENT)
    thresholds: Mapped[dict[str, Any] | None] = mapped_column(JSON_DOCUMENT)
    load_profile: Mapped[dict[str, Any] | None] = mapped_column(JSON_DOCUMENT)
    scenario_plan: Mapped[dict[str, Any] | None] = mapped_column(JSON_DOCUMENT)
    error_message: Mapped[str | None] = mapped_column(Text)
    cancel_requested_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    heartbeat_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    claim_id: Mapped[str | None] = mapped_column(String(36))


class OutboxMessage(Base):
    __tablename__ = "run_outbox"
    __table_args__ = (
        Index("ix_run_outbox_published_created", "published_at", "created_at"),
    )

    run_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("runs.id", ondelete="CASCADE"),
        primary_key=True,
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    next_attempt_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    last_error: Mapped[str | None] = mapped_column(Text)


class EnvironmentProfile(Base):
    __tablename__ = "environment_profiles"
    __table_args__ = (
        UniqueConstraint("name_key", name="uq_environment_profiles_name_key"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    name_key: Mapped[str] = mapped_column(String(240), nullable=False)
    base_url: Mapped[str] = mapped_column(String(2048), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")


class OAuthProfile(Base):
    __tablename__ = "oauth_profiles"
    __table_args__ = (
        UniqueConstraint("name_key", name="uq_oauth_profiles_name_key"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    name_key: Mapped[str] = mapped_column(String(240), nullable=False)
    token_url: Mapped[str] = mapped_column(String(2048), nullable=False)
    grant_type: Mapped[str] = mapped_column(
        String(24), nullable=False, default="password", server_default="password",
    )
    client_auth_method: Mapped[str] = mapped_column(
        String(8),
        nullable=False,
        default="basic",
        server_default="basic",
    )
    scopes: Mapped[str] = mapped_column(Text, nullable=False, default="")
    credentials_encrypted: Mapped[str] = mapped_column(Text, nullable=False)


class Microservice(Base):
    __tablename__ = "microservices"
    __table_args__ = (
        UniqueConstraint("name_key", name="uq_microservices_name_key"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    name_key: Mapped[str] = mapped_column(String(360), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    default_oauth_profile_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("oauth_profiles.id", ondelete="SET NULL"),
    )


class ServiceBaseUrl(Base):
    __tablename__ = "service_base_urls"
    __table_args__ = (
        UniqueConstraint(
            "service_id",
            "environment_id",
            name="uq_service_base_urls_service_environment",
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    service_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("microservices.id", ondelete="CASCADE"),
        nullable=False,
    )
    environment_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("environment_profiles.id", ondelete="CASCADE"),
        nullable=False,
    )
    base_url: Mapped[str] = mapped_column(String(2048), nullable=False)


class ServiceEndpoint(Base):
    __tablename__ = "service_endpoints"
    __table_args__ = (
        UniqueConstraint(
            "service_id",
            "name_key",
            name="uq_service_endpoints_service_name_key",
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    service_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("microservices.id", ondelete="CASCADE"),
        nullable=False,
    )
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    name_key: Mapped[str] = mapped_column(String(360), nullable=False)
    path: Mapped[str] = mapped_column(String(2048), nullable=False)
    method: Mapped[str] = mapped_column(String(8), nullable=False)
    request_body: Mapped[str | None] = mapped_column(Text)
    oauth_profile_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("oauth_profiles.id", ondelete="SET NULL"),
    )


class ScenarioDefinition(Base):
    __tablename__ = "scenario_definitions"
    __table_args__ = (
        UniqueConstraint("name_key", name="uq_scenario_definitions_name_key"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    name_key: Mapped[str] = mapped_column(String(240), nullable=False)
    definition: Mapped[dict[str, Any]] = mapped_column(JSON_DOCUMENT, nullable=False)


class EngineConfiguration(Base):
    __tablename__ = "engine_configuration"

    id: Mapped[str] = mapped_column(String(16), primary_key=True)
    k6_path: Mapped[str | None] = mapped_column(Text)
    jmeter_path: Mapped[str | None] = mapped_column(Text)
