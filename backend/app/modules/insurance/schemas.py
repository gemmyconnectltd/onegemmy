import re
import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, ClassVar, Literal

from pydantic import AfterValidator, BaseModel, Field, StringConstraints, model_validator

Text = Annotated[str, StringConstraints(strip_whitespace=True)]


def _email(value: str | None) -> str | None:
    if not value:
        return None
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", value):
        raise ValueError("Enter a valid email address, like claims@insurer.com")
    return value


Email = Annotated[Text | None, AfterValidator(_email)]
Percent = Annotated[Decimal, Field(ge=0, le=100, decimal_places=4)]
Maximum = Annotated[Decimal, Field(ge=0, max_digits=14, decimal_places=2)]
InsuranceType = Literal["public", "private", "employer", "community", "other"]


class _Patch(BaseModel):
    """A partial change: a field left out is untouched; a required one can't be emptied."""
    REQUIRED: ClassVar[tuple[str, ...]] = ()

    @model_validator(mode="after")
    def required_stay_filled(self):
        for name in self.REQUIRED:
            if name in self.model_fields_set and getattr(self, name) is None:
                raise ValueError(f"{name.replace('_', ' ').capitalize()} can't be empty")
        return self


class ProviderIn(BaseModel):
    name: Text = Field(..., min_length=2, max_length=150)
    code: Text | None = Field(None, max_length=30)
    coverage_percent: float = Field(100, ge=0, le=100, allow_inf_nan=False)
    payment_terms_days: int = Field(30, ge=0, le=365)
    phone: Text | None = Field(None, max_length=50)
    email: Email = Field(None, max_length=150)
    contact_name: Text | None = Field(None, max_length=150)
    maximum_amount: Maximum | None = None
    notes: Text | None = Field(None, max_length=2000)
    is_active: bool = True


class CommonProvidersIn(BaseModel):
    codes: list[Annotated[str, Field(min_length=2, max_length=30)]] = Field(..., min_length=1, max_length=30)


class ProviderPatch(_Patch):
    REQUIRED = ("name", "coverage_percent", "payment_terms_days", "is_active")

    name: Text | None = Field(None, min_length=2, max_length=150)
    code: Text | None = Field(None, max_length=30)
    coverage_percent: float | None = Field(None, ge=0, le=100, allow_inf_nan=False)
    payment_terms_days: int | None = Field(None, ge=0, le=365)
    phone: Text | None = Field(None, max_length=50)
    email: Email = Field(None, max_length=150)
    contact_name: Text | None = Field(None, max_length=150)
    maximum_amount: Maximum | None = None
    notes: Text | None = Field(None, max_length=2000)
    is_active: bool | None = None


Relationship = Literal["self", "spouse", "child", "parent", "other"]


class CardDetails(BaseModel):
    """An insurance card, without saying whose it is (a customer created together with their card)."""
    provider_id: uuid.UUID
    plan_id: uuid.UUID | None = None  # only for insurers with plans
    member_number: Text = Field(..., min_length=1, max_length=80)
    insurance_type: InsuranceType | None = None
    holder_name: Text | None = Field(None, max_length=150)
    relationship_to_holder: Relationship = "self"
    coverage_percent: float | None = Field(None, ge=0, le=100, allow_inf_nan=False)
    valid_from: date | None = None
    expires_on: date | None = None
    notes: Text | None = Field(None, max_length=2000)


class CardIn(CardDetails):
    customer_id: uuid.UUID
    is_active: bool = True
    is_primary: bool = False


class CardPatch(_Patch):
    REQUIRED = ("provider_id", "member_number", "relationship_to_holder", "is_active", "is_primary")

    provider_id: uuid.UUID | None = None
    plan_id: uuid.UUID | None = None
    member_number: Text | None = Field(None, min_length=1, max_length=80)
    insurance_type: InsuranceType | None = None
    holder_name: Text | None = Field(None, max_length=150)
    relationship_to_holder: Relationship | None = None
    coverage_percent: float | None = Field(None, ge=0, le=100, allow_inf_nan=False)
    valid_from: date | None = None
    expires_on: date | None = None
    notes: Text | None = Field(None, max_length=2000)
    is_active: bool | None = None
    is_primary: bool | None = None


class PlanIn(BaseModel):
    provider_id: uuid.UUID
    name: Text = Field(..., min_length=2, max_length=150)
    code: Text | None = Field(None, max_length=50)
    coverage_percent: Percent
    maximum_amount: Maximum | None = None
    valid_from: date | None = None
    valid_until: date | None = None
    notes: Text | None = Field(None, max_length=2000)
    is_active: bool = True


class PlanPatch(_Patch):
    """A plan stays with its insurer: its cards and rules belong there too."""
    REQUIRED = ("name", "coverage_percent", "is_active")

    name: Text | None = Field(None, min_length=2, max_length=150)
    code: Text | None = Field(None, max_length=50)
    coverage_percent: Percent | None = None
    maximum_amount: Maximum | None = None
    valid_from: date | None = None
    valid_until: date | None = None
    notes: Text | None = Field(None, max_length=2000)
    is_active: bool | None = None


class RuleIn(BaseModel):
    provider_id: uuid.UUID
    plan_id: uuid.UUID | None = None  # empty: every card of the insurer
    product_id: uuid.UUID | None = None
    category_id: uuid.UUID | None = None  # neither: everything
    coverage_percent: Percent
    maximum_amount: Maximum | None = None
    valid_from: date | None = None
    valid_until: date | None = None
    notes: Text | None = Field(None, max_length=2000)
    is_active: bool = True


class RulePatch(_Patch):
    REQUIRED = ("provider_id", "coverage_percent", "is_active")

    provider_id: uuid.UUID | None = None
    plan_id: uuid.UUID | None = None
    product_id: uuid.UUID | None = None
    category_id: uuid.UUID | None = None
    coverage_percent: Percent | None = None
    maximum_amount: Maximum | None = None
    valid_from: date | None = None
    valid_until: date | None = None
    notes: Text | None = Field(None, max_length=2000)
    is_active: bool | None = None


class PreviewItem(BaseModel):
    product_id: uuid.UUID | None = None
    variant_id: uuid.UUID | None = None
    product_name: str = Field("", max_length=255)
    line_total: Decimal = Field(..., ge=0, max_digits=14, decimal_places=2)  # after every discount, as the till shows it

    # What the tax engine reads on a sale line.
    @property
    def quantity(self) -> float:
        return 1

    @property
    def unit_price(self) -> float:
        return float(self.line_total)

    @property
    def discount(self) -> float:
        return 0


class PreviewIn(BaseModel):
    card_id: uuid.UUID
    customer_id: uuid.UUID
    items: list[PreviewItem] = Field(..., min_length=1, max_length=500)
    discount: float = Field(0, ge=0, allow_inf_nan=False)
    sold_at: datetime | None = None


class SubmitIn(BaseModel):
    claim_ids: list[uuid.UUID] = Field(..., min_length=1, max_length=500)
    insurer_reference: Text | None = Field(None, max_length=100)


class DecisionIn(BaseModel):
    approved_amount: float = Field(..., ge=0, allow_inf_nan=False)
    reason: Text | None = Field(None, max_length=1000)
    insurer_reference: Text | None = Field(None, max_length=100)
    patient_due_date: date | None = None  # when the patient pays the part refused (two weeks from today when left out)


class ClaimNotes(BaseModel):
    notes: Text | None = Field(None, max_length=2000)


class ReverseIn(BaseModel):
    reason: Text = Field(..., min_length=3, max_length=500)


class RemittanceLineIn(BaseModel):
    claim_id: uuid.UUID
    amount: float = Field(..., gt=0, allow_inf_nan=False)


class RemittanceIn(BaseModel):
    provider_id: uuid.UUID
    amount: float = Field(..., gt=0, allow_inf_nan=False)
    payment_method: Literal["bank", "mobile", "cash"] = "bank"
    payment_reference: Text | None = Field(None, max_length=100)
    paid_on: date | None = None
    notes: Text | None = Field(None, max_length=2000)
    lines: list[RemittanceLineIn] = Field(..., min_length=1, max_length=500)
