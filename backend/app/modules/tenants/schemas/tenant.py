import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, StringConstraints, field_validator

from app.shared.schemas import TrimmedModel

PreferredContact = Literal["email", "phone", "whatsapp", "all"]
HexColor = Annotated[str, StringConstraints(pattern=r"^#[0-9a-fA-F]{6}$")]


class TimezoneModel(TrimmedModel):
    @field_validator("timezone", check_fields=False)
    @classmethod
    def valid_timezone(cls, value: str | None) -> str | None:
        from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
        if value is None:
            return None
        try:
            ZoneInfo(value)
        except (ZoneInfoNotFoundError, ValueError):
            raise ValueError("Choose an IANA timezone, for example Africa/Kigali") from None
        return value


# Levels in a business, top first (sales.service.order.seniority): 0 owner, 1 administrator / general manager, 2 branch manager,
# 3 other managers, 4 supervisor, 5 everyone else.
SALESPERSON_LEVELS = (0, 1, 2, 3, 4, 5)


class SalespersonRules(BaseModel):
    """How the POS salesperson picker works for one business. Set by Pesaa in the admin portal; the server enforces it.
    - who_picks: who may credit a sale to someone else: "owner" only, "managers" (the owner, administrators and every manager
      level), or "permission" (the owner plus anyone given "Choose the salesperson", pos:assign_salesperson).
    - listed: whom they see: "everyone", "owner_and_below" (the owner plus people at their level or below) or "below" (their own
      level and below only). The owner always sees everyone.
    - creditable_levels: only people at these levels may be credited with a sale. Whoever rings up the sale always may."""
    model_config = ConfigDict(extra="forbid")

    who_picks: Literal["owner", "managers", "permission"] = "permission"
    listed: Literal["everyone", "owner_and_below", "below"] = "owner_and_below"
    creditable_levels: list[Annotated[int, Field(ge=0, le=5)]] = Field(default_factory=lambda: list(SALESPERSON_LEVELS))

    @field_validator("creditable_levels")
    @classmethod
    def _unique_sorted(cls, value: list[int]) -> list[int]:
        return sorted(set(value))


class TenantCreate(TimezoneModel):
    name: str = Field(min_length=1, max_length=255)
    slug: str | None = Field(default=None, max_length=100)
    logo_url: str | None = None
    brand_color: HexColor | None = None
    website: str | None = Field(default=None, max_length=255)
    phone: str | None = Field(default=None, max_length=50)
    email: EmailStr | None = None
    tin: str | None = Field(default=None, max_length=50)
    address: str | None = Field(default=None, max_length=500)
    city: str | None = Field(default=None, max_length=100)
    country: str | None = Field(default=None, max_length=100)
    timezone: str | None = None
    currency: str | None = None
    vat_enabled: bool | None = None
    multi_branch: bool | None = None
    business_type: str | None = None
    industry: str | None = None
    business_kind: str | None = None
    business_category: str | None = None
    employee_count: str | None = None
    business_location: str | None = None
    heard_about: str | None = None
    referral_code: str | None = None
    preferred_contact: PreferredContact | None = None


class TenantUpdate(TimezoneModel):
    name: str | None = Field(default=None, min_length=1, max_length=255)
    slug: str | None = Field(default=None, max_length=100)
    is_active: bool | None = None
    logo_url: str | None = None
    brand_color: HexColor | None = None
    website: str | None = Field(default=None, max_length=255)
    phone: str | None = Field(default=None, max_length=50)
    email: EmailStr | None = None
    tin: str | None = Field(default=None, max_length=50)
    address: str | None = Field(default=None, max_length=500)
    quotation_terms: str | None = Field(default=None, max_length=3000)
    city: str | None = Field(default=None, max_length=100)
    country: str | None = Field(default=None, max_length=100)
    subscription_plan: str | None = None
    subscription_status: str | None = None
    # Superadmin-only in practice: the tenant self-service update route
    # rejects this field, see app/modules/tenants/routes/tenant.py.
    timezone: str | None = None
    currency: str | None = None
    vat_enabled: bool | None = None
    # VAT registration and pricing policy: owners, administrators or tax:update (enforced in the route).
    vat_number: str | None = Field(default=None, max_length=50)
    vat_registered_from: date | None = None
    vat_pricing_mode: Literal["inclusive", "exclusive"] | None = None
    multi_branch: bool | None = None
    # Platform administration only (the business's own PATCH refuses it): branch prices and hiding products per branch.
    branch_pricing: bool | None = None
    branch_pricing_self_service: bool | None = None  # platform administration only
    wholesale: bool | None = None  # platform administration only: selling at wholesale
    sale_options: bool | None = None  # platform administration only: manufacturing sale options (Refill / New container)
    online_shop: bool | None = None  # platform administration only: Pesaa Shop, the business's public online shop
    pos_salesperson_picker: bool | None = None  # platform administration only: choosing the salesperson at the POS
    pos_salesperson_rules: SalespersonRules | None = None  # platform administration only: how the picker works
    # Needs credit:approve (GM/CEO) — enforced in the route.
    credit_daily_limit: Decimal | None = Field(default=None, ge=0)
    # Approval rules are the owner's call: enforced in the route (tenants:update plus approvals:approve).
    debt_limit_per_client: Decimal | None = Field(default=None, ge=0)
    approval_rules: dict[str, bool] | None = None
    business_type: str | None = None
    industry: str | None = None
    business_kind: str | None = None
    business_category: str | None = None
    employee_count: str | None = None
    business_location: str | None = None
    heard_about: str | None = None
    referral_code: str | None = None
    preferred_contact: PreferredContact | None = None


class TenantRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    slug: str
    # PESAA Business Identification Code (PSA-YYYYMMDD-XXXX): read-only, issued by the server, never in an update schema.
    business_code: str | None = None
    is_active: bool
    archived_at: datetime | None = None
    suspended_at: datetime | None = None
    suspension_reason: str | None = None
    reactivated_at: datetime | None = None
    logo_url: str | None
    brand_color: str | None
    website: str | None
    phone: str | None
    email: str | None = None
    tin: str | None = None
    address: str | None
    quotation_terms: str | None = None
    city: str | None
    country: str | None
    subscription_plan: str
    subscription_status: str
    timezone: str = "UTC"
    currency: str
    vat_enabled: bool = True
    vat_number: str | None = None
    vat_registered_from: date | None = None
    vat_pricing_mode: str = "inclusive"
    multi_branch: bool = False
    branch_pricing: bool = False
    branch_pricing_self_service: bool = True
    wholesale: bool = False
    sale_options: bool = False
    online_shop: bool = False
    pos_salesperson_picker: bool = False
    pos_salesperson_rules: SalespersonRules = Field(default_factory=SalespersonRules)
    credit_daily_limit: Decimal | None = None
    debt_limit_per_client: Decimal | None = None
    approval_rules: dict[str, bool] = {}
    business_type: str | None = None
    industry: str | None = None
    business_kind: str | None = None
    business_category: str | None = None
    employee_count: str | None = None
    business_location: str | None = None
    heard_about: str | None = None
    referral_code: str | None = None
    preferred_contact: PreferredContact | None = None
    features: dict[str, bool] | None = None
    limits: dict[str, int | None] | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None

    @field_validator("features", mode="before")
    @classmethod
    def _switches_only(cls, value):
        """features also holds settings objects (e.g. manufacturing_settings); only the on/off switches are shown here."""
        return {k: v for k, v in value.items() if isinstance(v, bool)} if isinstance(value, dict) else value


class TenantFeatureSummary(BaseModel):
    """Effective entitlements exposed to a tenant's own clients (no admin detail)."""

    model_config = ConfigDict(from_attributes=True)

    features: dict[str, bool]
    limits: dict[str, int | None]
