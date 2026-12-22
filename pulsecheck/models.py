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
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.mutable import MutableDict
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column
from sqlalchemy.types import JSON


class Base(DeclarativeBase):
    pass


JSON_DOCUMENT = MutableDict.as_mutable(JSON().with_variant(JSONB(), "postgresql"))


class RunRecord(Base):
    __tablename__ = "runs"
    __table_args__ = (
        CheckConstraint("tool IN ('k6', 'jmeter')", name="ck_runs_tool"),
        CheckConstraint(
            "status IN ('QUEUED', 'RUNNING', 'COMPLETED', 'FAILED')",
            name="ck_runs_status",
        ),
        CheckConstraint("virtual_users BETWEEN 1 AND 3", name="ck_runs_vus"),
        CheckConstraint(
            "duration_seconds BETWEEN 1 AND 30",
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
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    virtual_users: Mapped[int] = mapped_column(Integer, nullable=False)
    duration_seconds: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    metrics: Mapped[dict[str, Any] | None] = mapped_column(JSON_DOCUMENT)
    error_message: Mapped[str | None] = mapped_column(Text)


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


class EngineConfiguration(Base):
    __tablename__ = "engine_configuration"

    id: Mapped[str] = mapped_column(String(16), primary_key=True)
    k6_path: Mapped[str | None] = mapped_column(Text)
    jmeter_path: Mapped[str | None] = mapped_column(Text)
