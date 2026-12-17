"""Operational incident table; independent of business data and auth users."""

from sqlalchemy import Column, Float, Integer, String, Table, Text

from app.models.base import Base

IncidentTable = Table(
    "system_incidents",
    Base.metadata,
    Column("id", String(64), primary_key=True),
    Column("payload", Text, nullable=False),
    Column("first_seen", Float, nullable=False),
    Column("last_seen", Float, nullable=False, index=True),
    Column("occurrence_count", Integer, nullable=False),
    Column("status", String(16), nullable=False),
    Column("recovered_at", Float, nullable=True),
)
