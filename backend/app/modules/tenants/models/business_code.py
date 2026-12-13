"""PESAA Business Identification Code (PSA-YYYYMMDD-XXXX): the daily counter and the permanent registry of every code issued."""
import uuid
from datetime import date, datetime

from sqlalchemy import Date, DateTime, Integer, String, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class BusinessCodeSequence(Base):
    """One row per registration day: the last number issued that day. Incremented atomically (INSERT … ON CONFLICT DO UPDATE …
    RETURNING), which locks the row until the registration commits, so two registrations can never take the same number."""
    __tablename__ = "business_code_sequences"

    day: Mapped[date] = mapped_column(Date, primary_key=True)
    last_number: Mapped[int] = mapped_column(Integer, nullable=False)


class BusinessCodeRegistry(Base):
    """Every code ever issued, kept forever (a tombstone): a deleted, archived or suspended business never frees its code.
    `source` says how it was issued (registration, migration, migration_fallback) and `note` records any fallback decision."""
    __tablename__ = "business_code_registry"

    code: Mapped[str] = mapped_column(String(20), primary_key=True)
    tenant_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), index=True)  # no foreign key: outlives the business
    business_name: Mapped[str | None] = mapped_column(String(255))
    registration_day: Mapped[date] = mapped_column(Date, nullable=False)
    source: Mapped[str] = mapped_column(String(30), nullable=False, default="registration")
    note: Mapped[str | None] = mapped_column(String(500))
    issued_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
