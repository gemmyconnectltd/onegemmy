import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import Boolean, Date, DateTime, Index, Numeric, String, Text, false, true
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.core.models import TimestampMixin, UUIDPKMixin


class Tenant(UUIDPKMixin, TimestampMixin, Base):
    __tablename__ = "tenants"

    name: Mapped[str] = mapped_column(String(255), nullable=False)
    slug: Mapped[str] = mapped_column(String(100), unique=True, index=True, nullable=False)
    # PESAA Business Identification Code, PSA-YYYYMMDD-XXXX: issued once by the server when the business is first saved
    # (tenants/business_code.py), never edited (a database trigger refuses any change) and never reused. A label for people:
    # the internal id stays the key for every relationship, permission and tenant boundary.
    business_code: Mapped[str] = mapped_column(String(20), unique=True, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # Who suspended / reactivated the business, when, and why (platform admins only; kept as the last action).
    suspended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    suspended_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    suspension_reason: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    reactivated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    reactivated_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)

    logo_url: Mapped[str | None] = mapped_column(String(500))
    brand_color: Mapped[str | None] = mapped_column(String(7))
    website: Mapped[str | None] = mapped_column(String(255))
    phone: Mapped[str | None] = mapped_column(String(50))
    email: Mapped[str | None] = mapped_column(String(255))  # the business's own contact email, printed on receipts and invoices
    tin: Mapped[str | None] = mapped_column(String(50))  # taxpayer identification number, printed on receipts and invoices
    address: Mapped[str | None] = mapped_column(String(500))
    # Bank details and standing notes printed at the foot of every quotation (the business's own wording); copied onto each new quotation.
    quotation_terms: Mapped[str | None] = mapped_column(Text)
    city: Mapped[str | None] = mapped_column(String(100))
    country: Mapped[str | None] = mapped_column(String(100))

    # Migration preserves legacy access; newly created ORM tenants join the managed cohort.
    billing_required: Mapped[bool] = mapped_column(Boolean, default=True, server_default=false())

    subscription_plan: Mapped[str] = mapped_column(String(50), default="free")
    subscription_status: Mapped[str] = mapped_column(String(50), default="active")

    # Collected on the register form's "Business information" step
    # (see frontend /register step 2). All optional — a superadmin filling
    # in TenantCreate directly won't have these, and older tenants predate
    # them entirely.
    business_type: Mapped[str | None] = mapped_column(String(50))  # sole | partnership | llc | franchise | unregistered
    industry: Mapped[str | None] = mapped_column(String(100))
    # The kind of business within its industry (e.g. "pharmacy-retail"): see BUSINESS_KINDS in tenants/onboarding.py.
    business_kind: Mapped[str | None] = mapped_column(String(80))
    business_category: Mapped[str | None] = mapped_column(String(100))
    employee_count: Mapped[str | None] = mapped_column(String(20))  # a range label, e.g. "2-5", not a single number
    business_location: Mapped[str | None] = mapped_column(String(255))
    heard_about: Mapped[str | None] = mapped_column(String(100))
    referral_code: Mapped[str | None] = mapped_column(String(50))
    # Anonymous id of the website visitor who registered this business (first-touch attribution). Not personal data.
    attribution_visitor_id: Mapped[str | None] = mapped_column(String(64), index=True)
    # How the business wants Pesaa to reach it first: "email" (the owner's login email), "phone" (a call to the
    # business phone above) or "whatsapp" (a WhatsApp message to that same number). Chosen at registration and
    # editable in Settings; shown to staff who review a signup or answer support so they use the channel asked for.
    preferred_contact: Mapped[str] = mapped_column(String(10), nullable=False, default="email", server_default="email")

    # Marketing opt-out: set when the business uses the unsubscribe link or replies STOP. Every outreach send skips an
    # opted-out business; support replies to a conversation the business started are not marketing and are unaffected.
    marketing_opt_out: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=false())
    marketing_opt_out_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    # ISO 4217 code. Locked from the tenant's own side (see /api/v1/tenants
    # update_tenant) — only a platform superadmin can change it, since the
    # app doesn't convert historical amounts recorded under the old currency.
    currency: Mapped[str] = mapped_column(String(3), default="RWF")

    # VAT on/off for the whole tenant. When disabled, sales are recorded with
    # tax = 0 everywhere (receipts, reports, accounting postings). Toggleable
    # by the tenant's own admin and by a platform superadmin.
    vat_enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    # VAT registration details. vat_enabled above is the registration status itself.
    vat_number: Mapped[str | None] = mapped_column(String(50), nullable=True)
    vat_registered_from: Mapped[date | None] = mapped_column(Date, nullable=True)
    # Whether selling prices already include VAT (the default, and every price before this setting existed) or have it added.
    vat_pricing_mode: Mapped[str] = mapped_column(String(10), default="inclusive", server_default="inclusive")
    # Most NEW credit (unpaid balance) one customer may be granted in a single day, in the base currency.
    # Null = no limit (the behaviour before this existed). Set by someone holding credit:approve (GM/CEO).
    credit_daily_limit: Mapped[Decimal | None] = mapped_column(Numeric(14, 2), nullable=True)
    # The most one client may owe in total (base currency) before a new debt needs approval; None = no limit.
    debt_limit_per_client: Mapped[Decimal | None] = mapped_column(Numeric(14, 2), nullable=True, default=200000, server_default="200000")
    # Which kinds of request need approval: {"debt_over_limit": true, "price_change": true, "stock_adjustment": true, "stock_transfer": true}. A missing key means on.
    approval_rules: Mapped[dict] = mapped_column(JSONB, default=dict, server_default="{}")
    # Discounts & promotions: one switch per feature (all off until the business turns them on) and who may give how much by hand. See modules/discounts/settings.py.
    discount_settings: Mapped[dict] = mapped_column(JSONB, default=dict, server_default="{}")

    timezone: Mapped[str] = mapped_column(String(64), default="UTC", server_default="UTC")

    # Whether this tenant operates multiple branches. Controls branch-related
    # UI visibility on the tenant's own dashboard.
    multi_branch: Mapped[bool] = mapped_column(Boolean, default=False)
    # Pesaa switches this on for a business that sells at different prices per branch or hides products in some
    # branches (inventory_product_branch_settings). Off for everyone else, who never see those screens.
    branch_pricing: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=false())
    # Whether the business's owner may switch branch prices on and off themselves (Business Settings). Pesaa can turn this
    # off; the platform switch above always works.
    branch_pricing_self_service: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default=true())
    # Pesaa switches this on for a business that also sells at wholesale (wholesale prices, the POS Retail/Wholesale switch,
    # wholesale customers and the sales split by channel). Off by default: everyone else never sees wholesale anywhere.
    wholesale: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=false())
    # Pesaa switches this on for a manufacturing business that sells one product in several ways (a Refill in the customer's own
    # container, or with a New container), each at its own price and taking its own packaging. Off by default: everyone else
    # never sees sale options. Switching it off keeps the options and past sales; it only stops new option sales.
    sale_options: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=false())
    # Pesaa switches this on, in the admin portal, for a business that asks for it: its POS may credit a sale to another salesperson
    # (the picker on the till). Off for every other business; who may use it is the permission pos:assign_salesperson (owners always).
    pos_salesperson_picker: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=false())
    # How the picker works for this business, set by Pesaa in the admin portal (schemas.tenant.SalespersonRules): who may choose the
    # salesperson, who appears in the list and which levels may be credited. Empty = the defaults.
    pos_salesperson_rules: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict, server_default="{}")

    # Per-tenant feature overrides, e.g. {"hr": false, "pos": true}.
    # Effective value = catalog default merged with these overrides.
    features: Mapped[dict] = mapped_column(JSONB, default=dict)
    # Segregation of duties: {"rules": {action: bool}, "owner_self_approve": bool, "branches": {branch_id: {action: bool}}}.
    # A missing rule takes its default (see core.sod). Changing it is audit-logged.
    sod_policy: Mapped[dict] = mapped_column(JSONB, default=dict, server_default="{}")
    # The business's own on/off choices for modules its plan includes, e.g. {"hr": false}. Owned by the tenant administrator;
    # absent = on. It can only switch an entitled module off or back on, never grant one the plan does not include.
    module_activation: Mapped[dict] = mapped_column(JSONB, default=dict, server_default="{}")
    # Usage quotas, e.g. {"max_users": 10, "max_branches": 3}. None/absent = unlimited.
    limits: Mapped[dict] = mapped_column(JSONB, default=dict)

    @property
    def online_shop(self) -> bool:
        """Pesaa Shop (the public online shop) is open. Switched on by Pesaa only; kept in features, so no column of its own."""
        return bool((self.features or {}).get("online_shop"))

    @online_shop.setter
    def online_shop(self, value: bool) -> None:
        self.features = {**(self.features or {}), "online_shop": bool(value)}

    # passive_deletes=True: let the DB's ON DELETE CASCADE (see the tenant_id
    # FK on each child model) actually delete these rows when a tenant is
    # deleted. Without it, SQLAlchemy manages the relationship itself and
    # first UPDATEs tenant_id to NULL on every loaded child — silently
    # orphaning them instead of removing them, since tenant_id is nullable.
    __table_args__ = (
        # Super-admin analytics: signups per period, newest-first lists.
        Index("ix_tenants_created_at", "created_at"),
        # Global dashboard filters.
        Index("ix_tenants_country", "country"),
        Index("ix_tenants_industry", "industry"),
        Index("ix_tenants_business_type", "business_type"),
    )

    # Never loaded with the tenant: the tenant row is read on every authenticated request (user.tenant), and loading these
    # pulled in every user, role (with all its permissions), branch and department of the business each time.
    users = relationship("User", back_populates="tenant", lazy="select", passive_deletes=True)
    roles = relationship("Role", back_populates="tenant", lazy="select", passive_deletes=True)
    branches = relationship("Branch", back_populates="tenant", lazy="select", passive_deletes=True)
    departments = relationship("Department", back_populates="tenant", lazy="select", passive_deletes=True)


# Every new business gets its Business Identification Code when it is first saved (one listener, one service).
from app.modules.tenants import business_code as _business_code  # noqa: F401
