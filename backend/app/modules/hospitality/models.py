"""Hospitality: dining areas and tables, preparation stations (kitchen, bar), menu settings and modifiers, and the open orders
(table orders, bar tabs, takeaway and counter orders) that kitchen and bar prepare until the bill is paid.

The menu is the product catalogue: an item's price, variants, serving sizes (packages), tax and recipe stay in Inventory and
Manufacturing. A paid bill becomes an ordinary Completed sale (sales_orders), so stock, recipes, cost, payments and accounting
move only there, once, when the bill is paid. See docs/HOSPITALITY.md for the event rules."""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.core.models import TimestampMixin, UUIDPKMixin
from app.modules.tenants.models.mixins import TenantScopedMixin

STATION_KINDS = ("kitchen", "bar")
CHANNELS = ("dine_in", "takeaway", "counter", "bar_tab", "delivery")
ORDER_STATUSES = ("open", "closed", "cancelled")
# An item's own life: new (on the order, not sent) → sent → preparing → ready → served; cancelled at any point before it is paid.
ITEM_STATUSES = ("new", "sent", "preparing", "ready", "served", "cancelled")
TABLE_HOLDS = ("cleaning", "unavailable")  # set by staff; occupied and reserved come from real orders and reservations


class DiningArea(UUIDPKMixin, TenantScopedMixin, TimestampMixin, Base):
    __tablename__ = "hospitality_areas"
    __table_args__ = (UniqueConstraint("tenant_id", "branch_id", "name", name="uq_hospitality_areas_name"),)

    branch_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("branches.id", ondelete="CASCADE"), nullable=False)
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class DiningTable(UUIDPKMixin, TenantScopedMixin, TimestampMixin, Base):
    __tablename__ = "hospitality_tables"
    __table_args__ = (UniqueConstraint("tenant_id", "branch_id", "name", name="uq_hospitality_tables_name"),)

    branch_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("branches.id", ondelete="CASCADE"), nullable=False)
    area_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("hospitality_areas.id", ondelete="SET NULL"), nullable=True)
    name: Mapped[str] = mapped_column(String(30), nullable=False)  # "T1", "12", "Terrace 3"
    seats: Mapped[int] = mapped_column(Integer, nullable=False, default=4)
    shape: Mapped[str] = mapped_column(String(10), nullable=False, default="square")  # square, round, long
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    hold: Mapped[str | None] = mapped_column(String(15), nullable=True)  # cleaning / unavailable
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class PrepStation(UUIDPKMixin, TenantScopedMixin, TimestampMixin, Base):
    """Where an item is prepared (Main kitchen, Grill, Bar). Items reach a station by their own setting, else by their category."""

    __tablename__ = "hospitality_stations"
    __table_args__ = (UniqueConstraint("tenant_id", "name", name="uq_hospitality_stations_name"),)

    name: Mapped[str] = mapped_column(String(60), nullable=False)
    kind: Mapped[str] = mapped_column(String(10), nullable=False, default="kitchen")
    category_ids: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    late_after_minutes: Mapped[int] = mapped_column(Integer, nullable=False, default=15)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class MenuItemSetting(UUIDPKMixin, TenantScopedMixin, TimestampMixin, Base):
    """Hospitality settings of one product on the menu: its station and whether it can be ordered right now."""

    __tablename__ = "hospitality_menu_items"
    __table_args__ = (UniqueConstraint("tenant_id", "product_id", name="uq_hospitality_menu_items_product"),)

    product_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("inventory_products.id", ondelete="CASCADE"), nullable=False)
    station_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("hospitality_stations.id", ondelete="SET NULL"), nullable=True)
    available: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)  # "86'd": sold out for now


class ModifierGroup(UUIDPKMixin, TenantScopedMixin, TimestampMixin, Base):
    """Choices for an item, e.g. "Cooking" (pick 1: rare, medium, well done) or "Extras" (pick up to 3, each with a price)."""

    __tablename__ = "hospitality_modifier_groups"
    __table_args__ = (UniqueConstraint("tenant_id", "name", name="uq_hospitality_modifier_groups_name"),)

    name: Mapped[str] = mapped_column(String(60), nullable=False)
    min_choices: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    max_choices: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    product_ids: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    category_ids: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    options: Mapped[list[ModifierOption]] = relationship(lazy="selectin", order_by="ModifierOption.sort_order", cascade="all, delete-orphan")


class ModifierOption(UUIDPKMixin, TimestampMixin, Base):
    __tablename__ = "hospitality_modifier_options"

    group_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("hospitality_modifier_groups.id", ondelete="CASCADE"), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(60), nullable=False)
    price: Mapped[float] = mapped_column(Numeric(14, 2), nullable=False, default=0)
    # An extra that is a stocked product (extra cheese): sold as its own line so its stock moves when the bill is paid.
    product_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("inventory_products.id", ondelete="SET NULL"), nullable=True)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class HospitalityOrder(UUIDPKMixin, TenantScopedMixin, TimestampMixin, Base):
    """An open order: a table, a bar tab, a takeaway or counter order. It holds what was ordered until it is paid."""

    __tablename__ = "hospitality_orders"
    __table_args__ = (
        UniqueConstraint("tenant_id", "number", name="uq_hospitality_orders_number"),
        # One open order per table: two waiters can't open the same table twice.
        Index("uq_hospitality_orders_open_table", "table_id", unique=True, postgresql_where=text("status = 'open' AND table_id IS NOT NULL")),
        Index("ix_hospitality_orders_branch_status", "tenant_id", "branch_id", "status"),
    )

    number: Mapped[int] = mapped_column(Integer, nullable=False)
    branch_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("branches.id", ondelete="RESTRICT"), nullable=False)
    channel: Mapped[str] = mapped_column(String(10), nullable=False, default="dine_in")
    status: Mapped[str] = mapped_column(String(10), nullable=False, default="open")
    table_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("hospitality_tables.id", ondelete="SET NULL"), nullable=True)
    name: Mapped[str | None] = mapped_column(String(80), nullable=True)  # a tab's name ("Eric"), a takeaway's caller
    guests: Mapped[int | None] = mapped_column(Integer, nullable=True)
    waiter_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    customer_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("sales_customers.id", ondelete="SET NULL"), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    opened_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    opened_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    bill_printed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    cancel_reason: Mapped[str | None] = mapped_column(String(300), nullable=True)

    items: Mapped[list[HospitalityOrderItem]] = relationship(lazy="selectin", order_by="HospitalityOrderItem.line_no", back_populates="order")


class HospitalityOrderItem(UUIDPKMixin, TenantScopedMixin, TimestampMixin, Base):
    """One line of an open order, with the price it was ordered at (later menu changes never change it)."""

    __tablename__ = "hospitality_order_items"
    __table_args__ = (Index("ix_hospitality_order_items_station", "tenant_id", "station_id", "status"),)

    order_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("hospitality_orders.id", ondelete="CASCADE"), nullable=False, index=True)
    line_no: Mapped[int] = mapped_column(Integer, nullable=False, default=0)  # the order items were taken in
    product_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("inventory_products.id", ondelete="SET NULL"), nullable=True)
    variant_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("inventory_product_variants.id", ondelete="SET NULL"), nullable=True)
    packaging_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("inventory_product_packaging.id", ondelete="SET NULL"), nullable=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    size_name: Mapped[str | None] = mapped_column(String(60), nullable=True)  # the serving or variant shown ("Tot 50 ml", "Large")
    quantity: Mapped[float] = mapped_column(Numeric(12, 3), nullable=False)
    unit_price: Mapped[float] = mapped_column(Numeric(14, 2), nullable=False)
    modifiers: Mapped[list] = mapped_column(JSON, nullable=False, default=list)  # [{option_id, group, name, price, product_id}]
    notes: Mapped[str | None] = mapped_column(String(300), nullable=True)
    station_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("hospitality_stations.id", ondelete="SET NULL"), nullable=True)
    status: Mapped[str] = mapped_column(String(10), nullable=False, default="new")
    paid_quantity: Mapped[float] = mapped_column(Numeric(12, 3), nullable=False, default=0)
    added_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    ready_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    served_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    cancelled_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    cancel_reason: Mapped[str | None] = mapped_column(String(300), nullable=True)

    order: Mapped[HospitalityOrder] = relationship(back_populates="items")


class HospitalityPayment(UUIDPKMixin, TenantScopedMixin, TimestampMixin, Base):
    """One paid bill (or one part of a split bill): the sale it became and the items and quantities it covered."""

    __tablename__ = "hospitality_payments"
    __table_args__ = (UniqueConstraint("tenant_id", "request_key", name="uq_hospitality_payments_key"),)

    order_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("hospitality_orders.id", ondelete="CASCADE"), nullable=False, index=True)
    # Written in the same transaction as the sale; set from the sale once it is created.
    sales_order_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("sales_orders.id", ondelete="RESTRICT"), nullable=True)
    request_key: Mapped[str] = mapped_column(String(80), nullable=False)  # the till's key: a retry returns this payment, never a second sale
    lines: Mapped[list] = mapped_column(JSON, nullable=False, default=list)  # [{item_id, quantity}]
    total: Mapped[float] = mapped_column(Numeric(14, 2), nullable=False)
    paid_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)


RESERVATION_STATUSES = ("booked", "waiting", "seated", "cancelled", "no_show")


class HospitalityReservation(UUIDPKMixin, TenantScopedMixin, TimestampMixin, Base):
    """A table booking, or a walk-in on the waiting list (no time). Seating it opens an order on its table."""

    __tablename__ = "hospitality_reservations"
    __table_args__ = (Index("ix_hospitality_reservations_branch_time", "tenant_id", "branch_id", "starts_at"),)

    branch_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("branches.id", ondelete="CASCADE"), nullable=False)
    table_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("hospitality_tables.id", ondelete="SET NULL"), nullable=True)
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    phone: Mapped[str | None] = mapped_column(String(30), nullable=True)
    guests: Mapped[int] = mapped_column(Integer, nullable=False, default=2)
    starts_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)  # none: waiting list
    duration_minutes: Mapped[int] = mapped_column(Integer, nullable=False, default=90)
    status: Mapped[str] = mapped_column(String(10), nullable=False, default="booked")
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    order_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("hospitality_orders.id", ondelete="SET NULL"), nullable=True)
    created_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
