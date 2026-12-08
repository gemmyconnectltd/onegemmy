"""Notifications: what each person sees under the bell, how the business wants to be told, and every email sent.

* ``UserNotification``: one in-app notification for one person (category, severity, branch, reference, link).
* ``NotificationSetting``: the business's switches (in-app, email) and the hours emails may go out.
* ``NotificationRule``: the business's choice for one event (in-app, email, which roles, branch scope, severity). No row =
  the event's defaults from ``events.EVENTS``.
* ``NotificationRecipient``: a named person who also receives an event (or every event), optionally only for one branch.
* ``NotificationDelivery``: one queued email and what happened to it (sent, failed with the reason, retries).
"""
import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.core.models import TimestampMixin, UUIDPKMixin
from app.modules.tenants.models.mixins import TenantScopedMixin


class UserNotification(UUIDPKMixin, TenantScopedMixin, Base):
    __tablename__ = "user_notifications"
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    kind: Mapped[str] = mapped_column(String(40), nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    body: Mapped[str | None] = mapped_column(Text, nullable=True)
    link: Mapped[str | None] = mapped_column(String(500), nullable=True)
    # approvals | pos | inventory | pricing | finance | purchasing | sales | system
    category: Mapped[str] = mapped_column(String(20), nullable=False, default="system", server_default="system")
    severity: Mapped[str] = mapped_column(String(10), nullable=False, default="info", server_default="info")  # info | warning | critical
    branch_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("branches.id", ondelete="SET NULL"), nullable=True)
    reference: Mapped[str | None] = mapped_column(String(80), nullable=True)
    # The same event never notifies the same person twice (a retry, the hourly overdue check running again).
    dedupe_key: Mapped[str] = mapped_column(String(200), nullable=False)
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    __table_args__ = (
        Index("uq_user_notifications_user_dedupe", "user_id", "dedupe_key", unique=True),
        Index("ix_user_notifications_user_unread", "user_id", "read_at", "created_at"),
        Index("ix_user_notifications_user_category", "user_id", "category", "created_at"),
    )


class NotificationSetting(UUIDPKMixin, TenantScopedMixin, TimestampMixin, Base):
    __tablename__ = "notification_settings"
    __table_args__ = (UniqueConstraint("tenant_id", name="uq_notification_settings_tenant"),)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default="true")
    in_app: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default="true")
    email: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default="true")
    # Emails wait until this window (hours in the business's time zone); None = any time.
    email_from_hour: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    email_to_hour: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)


class NotificationRule(UUIDPKMixin, TenantScopedMixin, TimestampMixin, Base):
    __tablename__ = "notification_rules"
    __table_args__ = (UniqueConstraint("tenant_id", "event", name="uq_notification_rule_event"),)
    event: Mapped[str] = mapped_column(String(60), nullable=False)
    in_app: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    email: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    roles: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    branch_scope: Mapped[str] = mapped_column(String(12), nullable=False, default="branch")  # branch | all
    severity: Mapped[str | None] = mapped_column(String(10), nullable=True)


class NotificationRecipient(UUIDPKMixin, TenantScopedMixin, TimestampMixin, Base):
    __tablename__ = "notification_recipients"
    __table_args__ = (Index("ix_notification_recipients_tenant_event", "tenant_id", "event"),)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    event: Mapped[str | None] = mapped_column(String(60), nullable=True)  # None = every event
    branch_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("branches.id", ondelete="CASCADE"), nullable=True)


class NotificationDelivery(UUIDPKMixin, TenantScopedMixin, Base):
    __tablename__ = "notification_deliveries"
    __table_args__ = (
        UniqueConstraint("tenant_id", "dedupe_key", name="uq_notification_delivery_dedupe"),
        Index("ix_notification_deliveries_due", "status", "next_attempt_at"),
        Index("ix_notification_deliveries_tenant_created", "tenant_id", "created_at"),
    )
    event: Mapped[str] = mapped_column(String(60), nullable=False)
    user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    email: Mapped[str] = mapped_column(String(255), nullable=False)
    subject: Mapped[str] = mapped_column(String(255), nullable=False)
    html: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(10), nullable=False, default="queued")  # queued | sent | failed
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    last_error: Mapped[str | None] = mapped_column(String(500), nullable=True)
    next_attempt_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    dedupe_key: Mapped[str] = mapped_column(String(220), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
