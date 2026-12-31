import uuid
from typing import Literal

from pydantic import BaseModel, EmailStr, Field

from app.shared.schemas import TrimmedModel


class RegisterRequest(TrimmedModel):
    # The business is named in onboarding (Business details), so signup needs only the person. Without a name the
    # business is called "<first name>'s business" until then.
    tenant_name: str | None = None
    tenant_slug: str | None = None
    email: EmailStr
    full_name: str
    password: str

    # Business information: asked in onboarding now; still accepted here so older clients keep working.
    country: str | None = None
    # Derived from the selected country on the frontend (only for countries
    # whose real currency this platform actually supports end-to-end) and
    # sent alongside it — never trust just `country` to imply a currency
    # server-side, since the mapping is a frontend product decision, not a
    # fact. Falls back to Tenant's own default (RWF) when absent/unsupported.
    currency: str | None = None
    # Collected on step 1, but this is the business's own contact number
    # (there's no separate "owner phone" column) — maps straight to
    # Tenant.phone, the same field Settings edits later.
    phone: str | None = None
    business_type: str | None = None
    industry: str | None = None
    business_category: str | None = None
    employee_count: str | None = None
    business_location: str | None = None
    heard_about: str | None = None
    referral_code: str | None = None
    # Anonymous id from the marketing website (see /public/visits); ignored unless it looks like one.
    visitor_id: str | None = Field(default=None, max_length=64)
    # How the business wants to be contacted first. Validated here (a public endpoint never stores free text).
    preferred_contact: Literal["email", "phone", "whatsapp", "all"] = "email"
    main_branch_name: str | None = None


class LoginRequest(TrimmedModel):
    tenant_slug: str | None = None
    email: EmailStr
    password: str


class RefreshRequest(BaseModel):
    refresh_token: str


class TokenUserInfo(BaseModel):
    id: uuid.UUID
    email: EmailStr
    full_name: str
    role: str
    role_id: uuid.UUID | None
    is_superuser: bool
    tenant_id: uuid.UUID | None = None
    tenant_name: str | None = None
    tenant_slug: str | None = None
    # None means "no single assigned branch" — in practice this is how an
    # Admin/Owner gets implicit access to every branch, same as a null
    # tenant_id means "no tenant" for a platform superuser.
    branch_ids: list[uuid.UUID] | None = None
    branch_id: uuid.UUID | None = None
    branch_name: str | None = None
    disabled_modules: list[str] = []
    must_change_password: bool = False
    permissions: list[str]


class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    user: TokenUserInfo


class RegisterResponse(BaseModel):
    """Self-service signups are active at once and signed in (see auth.service.register); the owner then
    chooses a plan in onboarding. pending_approval stays for older clients and is always False."""

    pending_approval: bool = False
    tenant_slug: str
    business_code: str | None = None  # the PESAA Business Identification Code issued at sign-up
    access_token: str | None = None
    refresh_token: str | None = None
    token_type: str = "bearer"
    user: TokenUserInfo | None = None


class ForgotPasswordRequest(TrimmedModel):
    email: EmailStr


class ResetPasswordRequest(BaseModel):
    token: str
    new_password: str
