"""In-app notifications for one person (the bell in the top bar)."""
import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Index, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.core.models import UUIDPKMixin
from app.modules.tenants.models.mixins import TenantScopedMixin


class UserNotification(UUIDPKMixin, TenantScopedMixin, Base):
    __tablename__ = "user_notifications"
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    kind: Mapped[str] = mapped_column(String(40), nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    body: Mapped[str | None] = mapped_column(Text, nullable=True)
    link: Mapped[str | None] = mapped_column(String(500), nullable=True)
    # The same event never notifies the same person twice (a retry, the hourly overdue check running again).
    dedupe_key: Mapped[str] = mapped_column(String(200), nullable=False)
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    __table_args__ = (
        Index("uq_user_notifications_user_dedupe", "user_id", "dedupe_key", unique=True),
        Index("ix_user_notifications_user_unread", "user_id", "read_at", "created_at"),
    )
