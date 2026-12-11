
from sqlalchemy import (
    Boolean, CheckConstraint, Column, DateTime, Float, ForeignKey, ForeignKeyConstraint,
    Index, Integer, MetaData, String, Table, UniqueConstraint, create_engine, func,
)
from sqlalchemy.dialects.postgresql import JSONB

metadata = MetaData()
engine = create_engine("postgresql+psycopg://", pool_pre_ping=True)
timestamp = DateTime(timezone=True)

accounts = Table(
    "accounts", metadata,
    Column("id", Integer, primary_key=True),
    Column("login", String(80), nullable=False, unique=True),
    Column("password_hash", String(256), nullable=False),
    Column("role", String(10), CheckConstraint("role in ('ANALYST', 'ADMIN')"), nullable=False),
    Column("is_active", Boolean, nullable=False, server_default="true"),
    Column("created_at", timestamp, nullable=False, server_default=func.now()),
)
sessions = Table(
    "sessions", metadata,
    Column("token_hash", String(64), primary_key=True),
    Column("account_id", ForeignKey("accounts.id"), nullable=False, index=True),
    Column("expires_at", timestamp, nullable=False),
)
sources = Table(
    "event_sources", metadata,
    Column("id", Integer, primary_key=True),
    Column("name", String(80), nullable=False, unique=True),
    Column("key_hash", String(64), nullable=False, unique=True),
    Column("historical", Boolean, nullable=False, server_default="false"),
    Column("is_active", Boolean, nullable=False, server_default="true"),
    Column("created_at", timestamp, nullable=False, server_default=func.now()),
)
users = Table(
    "service_users", metadata,
    Column("id", Integer, primary_key=True),
    Column("external_id", String(100), nullable=False),
    Column("source_id", ForeignKey("event_sources.id"), nullable=False),
    Column("registered_at", timestamp, nullable=False, index=True),
    Column("registration_method", String(16), nullable=False),
    Column("device_type", String(16), nullable=False),
    Column("acquisition_source", String(16), nullable=False),
    Column("scenario_version", String(8), nullable=False),
    UniqueConstraint("source_id", "external_id"),
    UniqueConstraint("source_id", "id"),
)
events = Table(
    "activation_events", metadata,
    Column("id", Integer, primary_key=True),
    Column("source_id", ForeignKey("event_sources.id"), nullable=False),
    Column("external_event_id", String(100), nullable=False),
    Column("service_user_id", Integer, nullable=False),
    Column("event_type", String(32), nullable=False),
    Column("step_code", String(32)),
    Column("occurred_at", timestamp, nullable=False),
    Column("received_at", timestamp, nullable=False, server_default=func.now(), index=True),
    Column("source_available_at", timestamp),
    Column("properties", JSONB, nullable=False),
    Column("scenario_version", String(8), nullable=False),
    ForeignKeyConstraint(["source_id", "service_user_id"], ["service_users.source_id", "service_users.id"]),
    UniqueConstraint("source_id", "external_event_id"),
    Index("ix_event_user_time", "service_user_id", "occurred_at"),
)
receipts = Table(
    "event_receipts", metadata,
    Column("id", Integer, primary_key=True),
    Column("source_id", ForeignKey("event_sources.id"), nullable=False),
    Column("created_at", timestamp, nullable=False, server_default=func.now()),
    Column("accepted", Integer, nullable=False),
    Column("duplicate", Integer, nullable=False),
    Column("rejected", Integer, nullable=False),
    Column("reasons", JSONB, nullable=False),
)
runs = Table(
    "model_runs", metadata,
    Column("id", String(48), primary_key=True),
    Column("created_at", timestamp, nullable=False, server_default=func.now()),
    Column("observation", timestamp, nullable=False),
    Column("seed", Integer, nullable=False),
    Column("artifact", String(200), nullable=False),
    Column("report", JSONB, nullable=False),
)
predictions = Table(
    "predictions", metadata,
    Column("id", Integer, primary_key=True),
    Column("service_user_id", ForeignKey("service_users.id"), nullable=False, index=True),
    Column("model_run_id", ForeignKey("model_runs.id"), nullable=False),
    Column("as_of", timestamp, nullable=False),
    Column("feature_snapshot", JSONB, nullable=False),
    Column("activation_score", Float, CheckConstraint("activation_score between 0 and 1"), nullable=False),
    Column("risk_level", String(10), nullable=False),
    Column("created_at", timestamp, nullable=False, server_default=func.now()),
    Column("mode", String(12), nullable=False),
    UniqueConstraint("service_user_id", "model_run_id", "as_of", "mode"),
)
