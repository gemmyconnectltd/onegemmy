import re
import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, ClassVar, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, model_validator

_EMAIL = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s.]+")


def _email(value: str | None) -> str | None:
    value = (value or "").strip() or None
    if value is not None and not _EMAIL.fullmatch(value):
        raise ValueError("Enter a valid email address, like claims@insurer.com")
    return value


Email = Annotated[str | None, Field(max_length=255), AfterValidator(_email)]


class _Patch(BaseModel):
    """A partial update: a field that must always have a value can be left out, but never emptied."""
    REQUIRED: ClassVar[tuple[str, ...]] = ()

    @model_validator(mode="after")
    def required_fields_stay_filled(self):
        for name in self.REQUIRED:
            if name in self.model_fields_set and getattr(self, name) in (None, ""):
                raise ValueError(f"{name.replace('_', ' ').capitalize()} can't be empty")
        return self


Percent = Annotated[Decimal, Field(ge=0, le=100)]
InsuranceClaimStatus = Literal[
    "draft",
    "submitted",
    "approved",
    "partially_approved",
    "rejected",
    "paid",
    "cancelled",
]


class InsuranceProviderCreate(BaseModel):
    name: str = Field(min_length=2, max_length=255)
    code: str = Field(min_length=1, max_length=50)
    contact_name: str | None = Field(default=None, max_length=255)
    phone: str | None = Field(default=None, max_length=50)
    email: Email = None
    notes: str | None = Field(default=None, max_length=2000)
    is_active: bool = True


class InsuranceProviderUpdate(_Patch):
    REQUIRED = ("name", "code", "is_active")

    name: str | None = Field(default=None, min_length=2, max_length=255)
    code: str | None = Field(default=None, min_length=1, max_length=50)
    contact_name: str | None = Field(default=None, max_length=255)
    phone: str | None = Field(default=None, max_length=50)
    email: Email = None
    notes: str | None = Field(default=None, max_length=2000)
    is_active: bool | None = None


class InsuranceProviderRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    tenant_id: uuid.UUID
    name: str
    code: str
    contact_name: str | None
    phone: str | None
    email: str | None
    notes: str | None
    is_active: bool
    plan_count: int = 0
    created_at: datetime | None = None
    updated_at: datetime | None = None


class InsurancePlanCreate(BaseModel):
    provider_id: uuid.UUID
    name: str = Field(min_length=2, max_length=255)
    code: str = Field(min_length=1, max_length=50)
    default_insurer_percent: Percent
    maximum_insurer_amount: Decimal | None = Field(default=None, ge=0, max_digits=14, decimal_places=2)
    valid_from: date | None = None
    valid_until: date | None = None
    notes: str | None = Field(default=None, max_length=2000)
    is_active: bool = True

    @model_validator(mode="after")
    def dates_are_ordered(self):
        if self.valid_from and self.valid_until and self.valid_until < self.valid_from:
            raise ValueError("The end date must be on or after the start date")
        return self


class InsurancePlanUpdate(_Patch):
    REQUIRED = ("provider_id", "name", "code", "default_insurer_percent", "is_active")

    provider_id: uuid.UUID | None = None
    name: str | None = Field(default=None, min_length=2, max_length=255)
    code: str | None = Field(default=None, min_length=1, max_length=50)
    default_insurer_percent: Percent | None = None
    maximum_insurer_amount: Decimal | None = Field(default=None, ge=0, max_digits=14, decimal_places=2)
    valid_from: date | None = None
    valid_until: date | None = None
    notes: str | None = Field(default=None, max_length=2000)
    is_active: bool | None = None

    @model_validator(mode="after")
    def dates_are_ordered(self):
        if self.valid_from and self.valid_until and self.valid_until < self.valid_from:
            raise ValueError("The end date must be on or after the start date")
        return self


class InsurancePlanRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    tenant_id: uuid.UUID
    provider_id: uuid.UUID
    provider_name: str
    name: str
    code: str
    default_insurer_percent: Decimal
    maximum_insurer_amount: Decimal | None
    valid_from: date | None
    valid_until: date | None
    notes: str | None
    is_active: bool
    member_count: int = 0
    rule_count: int = 0
    created_at: datetime | None = None
    updated_at: datetime | None = None


class InsurancePatientCoverageCreate(BaseModel):
    customer_id: uuid.UUID
    plan_id: uuid.UUID
    member_number: str = Field(min_length=1, max_length=100)
    insurance_type: str | None = Field(default=None, max_length=50)
    policy_number: str | None = Field(default=None, max_length=100)
    relationship_to_member: str = Field(default="self", min_length=2, max_length=30)
    valid_from: date | None = None
    valid_until: date | None = None
    notes: str | None = Field(default=None, max_length=2000)
    is_primary: bool = True
    is_active: bool = True

    @model_validator(mode="after")
    def dates_are_ordered(self):
        if self.valid_from and self.valid_until and self.valid_until < self.valid_from:
            raise ValueError("The end date must be on or after the start date")
        return self


class InsurancePatientCoverageUpdate(_Patch):
    REQUIRED = ("plan_id", "member_number", "relationship_to_member", "is_primary", "is_active")

    plan_id: uuid.UUID | None = None
    member_number: str | None = Field(default=None, min_length=1, max_length=100)
    insurance_type: str | None = Field(default=None, max_length=50)
    policy_number: str | None = Field(default=None, max_length=100)
    relationship_to_member: str | None = Field(default=None, min_length=2, max_length=30)
    valid_from: date | None = None
    valid_until: date | None = None
    notes: str | None = Field(default=None, max_length=2000)
    is_primary: bool | None = None
    is_active: bool | None = None

    @model_validator(mode="after")
    def dates_are_ordered(self):
        if self.valid_from and self.valid_until and self.valid_until < self.valid_from:
            raise ValueError("The end date must be on or after the start date")
        return self


class InsurancePatientCoverageRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    tenant_id: uuid.UUID
    customer_id: uuid.UUID
    customer_name: str
    plan_id: uuid.UUID
    plan_name: str
    provider_name: str
    member_number: str
    insurance_type: str | None = None
    policy_number: str | None
    relationship_to_member: str
    valid_from: date | None
    valid_until: date | None
    notes: str | None
    is_primary: bool
    is_active: bool
    # Why it can't be used for a sale today (inactive, expired, plan or provider off); None when it can.
    unusable_reason: str | None = None
    default_insurer_percent: Decimal
    created_at: datetime | None = None
    updated_at: datetime | None = None


class InsuranceCoverageRuleCreate(BaseModel):
    plan_id: uuid.UUID
    product_id: uuid.UUID | None = None
    category_id: uuid.UUID | None = None
    insurer_percent: Percent
    maximum_insurer_amount: Decimal | None = Field(default=None, ge=0, max_digits=14, decimal_places=2)
    valid_from: date | None = None
    valid_until: date | None = None
    notes: str | None = Field(default=None, max_length=2000)
    is_active: bool = True

    @model_validator(mode="after")
    def valid_scope_and_dates(self):
        if self.product_id and self.category_id:
            raise ValueError("Choose a product or a category, not both")
        if self.valid_from and self.valid_until and self.valid_until < self.valid_from:
            raise ValueError("The end date must be on or after the start date")
        return self


class InsuranceCoverageRuleUpdate(_Patch):
    REQUIRED = ("plan_id", "insurer_percent", "is_active")

    plan_id: uuid.UUID | None = None
    product_id: uuid.UUID | None = None
    category_id: uuid.UUID | None = None
    insurer_percent: Percent | None = None
    maximum_insurer_amount: Decimal | None = Field(default=None, ge=0, max_digits=14, decimal_places=2)
    valid_from: date | None = None
    valid_until: date | None = None
    notes: str | None = Field(default=None, max_length=2000)
    is_active: bool | None = None

    @model_validator(mode="after")
    def valid_dates(self):
        if self.valid_from and self.valid_until and self.valid_until < self.valid_from:
            raise ValueError("The end date must be on or after the start date")
        return self


class InsuranceCoverageRuleRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    tenant_id: uuid.UUID
    plan_id: uuid.UUID
    plan_name: str
    provider_name: str
    product_id: uuid.UUID | None
    product_name: str | None
    category_id: uuid.UUID | None
    category_name: str | None
    scope: str
    insurer_percent: Decimal
    maximum_insurer_amount: Decimal | None
    valid_from: date | None
    valid_until: date | None
    notes: str | None
    is_active: bool
    created_at: datetime | None = None
    updated_at: datetime | None = None


class InsuranceClaimItemRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    product_name_snapshot: str
    quantity: Decimal
    unit_price: Decimal
    eligible_amount: Decimal
    insurer_percent: Decimal
    insurer_amount: Decimal
    patient_amount: Decimal
    status: str
    rejection_reason: str | None


class InsuranceClaimRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    tenant_id: uuid.UUID
    order_id: uuid.UUID
    order_number: str
    patient_coverage_id: uuid.UUID
    customer_id: uuid.UUID
    patient_name: str
    member_number: str
    plan_name: str
    provider_name: str
    sold_at: datetime | None
    claim_number: str
    status: str
    gross_amount: Decimal
    eligible_amount: Decimal
    insurer_amount: Decimal
    patient_amount: Decimal
    # What the insurer covers now: the approved amount once it answered, 0 when rejected or cancelled.
    share: Decimal
    approved_amount: Decimal | None
    returned_amount: Decimal
    paid_amount: Decimal | None
    paid_on: date | None
    payment_method: str | None
    payment_reference: str | None
    actions: list[str] = Field(default_factory=list)  # what can be done with it next
    rejection_reason: str | None
    submitted_at: datetime | None
    approved_at: datetime | None
    notes: str | None
    items: list[InsuranceClaimItemRead] = Field(default_factory=list)
    created_at: datetime | None = None
    updated_at: datetime | None = None


class InsuranceClaimUpdate(BaseModel):
    notes: str | None = Field(default=None, max_length=2000)


class ClaimDecision(BaseModel):
    """The insurer's answer (or the business withdrawing the claim). What it does not cover is owed by the customer."""
    decision: Literal["approved", "partially_approved", "rejected", "cancelled"]
    approved_amount: Decimal | None = Field(default=None, gt=0, max_digits=14, decimal_places=2)
    reason: str | None = Field(default=None, max_length=2000)
    patient_due_date: date | None = None  # when the customer pays the refused part; two weeks when left out


class ClaimPayment(BaseModel):
    amount: Decimal = Field(gt=0, max_digits=14, decimal_places=2)
    paid_on: date
    method: Literal["bank", "mobile", "cash"] = "bank"
    reference: str | None = Field(default=None, max_length=100)


class ClaimPaymentReverse(BaseModel):
    reason: str = Field(min_length=3, max_length=500)


class InsurancePreviewLine(BaseModel):
    product_id: uuid.UUID | None = None
    variant_id: uuid.UUID | None = None
    product_name: str = Field(default="", max_length=255)
    line_total: Decimal = Field(ge=0, max_digits=14, decimal_places=2)


class InsurancePreviewIn(BaseModel):
    """A cart to split between the insurer and the patient. Line totals are what the sale would record (after line discounts)."""
    coverage_id: uuid.UUID
    customer_id: uuid.UUID
    items: list[InsurancePreviewLine] = Field(min_length=1, max_length=200)
    discount: Decimal = Field(default=Decimal(0), ge=0, max_digits=14, decimal_places=2)
    sold_at: datetime | None = None


class InsurancePreviewLineRead(BaseModel):
    product_name: str
    total: Decimal
    percent: Decimal
    insurer_amount: Decimal
    patient_amount: Decimal
    basis: str  # product | category | all_products | plan
    capped: bool


class InsurancePreviewRead(BaseModel):
    total: Decimal
    insurer_amount: Decimal
    patient_amount: Decimal
    plan_capped: bool
    lines: list[InsurancePreviewLineRead]


class ProviderBalance(BaseModel):
    provider_id: uuid.UUID
    provider_name: str
    claim_count: int
    amount: Decimal


class InsuranceOverviewRead(BaseModel):
    provider_count: int
    active_provider_count: int
    plan_count: int
    active_plan_count: int
    patient_coverage_count: int
    active_patient_coverage_count: int
    rule_count: int
    active_rule_count: int
    claim_count: int
    pending_claim_count: int
    # Money, in the business's currency: not sent yet, waiting for an answer, accepted but unpaid, received.
    to_submit_count: int
    to_submit_amount: Decimal
    awaiting_count: int
    awaiting_amount: Decimal
    to_collect_count: int
    to_collect_amount: Decimal
    paid_count: int
    paid_amount: Decimal
    owed_by_provider: list[ProviderBalance] = Field(default_factory=list)
