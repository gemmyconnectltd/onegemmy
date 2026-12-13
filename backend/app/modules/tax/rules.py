"""Tax codes and their effective-dated rule versions, the business tax profile, and the one-time setup of a business.

- A version is found by date: the approved version of a code whose effective dates cover the transaction date.
- Versions are never edited once approved: a change of rate is a new version from a date. The version before it is closed the
  day before, which never touches a posted calculation (every document keeps the rate and version it was priced with).
- Statutory rules (withholding, PAYE, RSSB, excise, corporate income tax…) need a review reference to be approved, and calculate
  nothing while pending review. VAT keeps working exactly as before: setup carries the business's current VAT rate over as an
  approved version.
"""
from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

from sqlalchemy import and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ConflictError, NotFoundError, ValidationError
from app.modules.tax import engine
from app.modules.tax.models import (
    METHODS,
    STATUTORY_TYPES,
    TAX_TYPES,
    TaxCode,
    TaxJurisdiction,
    TaxLedgerEntry,
    TaxProfile,
    TaxRegistration,
    TaxRuleTemplate,
    TaxRuleVersion,
)

EPOCH = date(2000, 1, 1)
VAT_CODES = (("VAT-S", "VAT standard rate", engine.STANDARD), ("VAT-Z", "VAT zero-rated", engine.ZERO_RATED),
             ("VAT-E", "VAT exempt", engine.EXEMPT), ("VAT-O", "Outside the scope of VAT", engine.OUT_OF_SCOPE))


# ── Setup ──────────────────────────────────────────────────────────────────────────────────────────────────────────────────

async def ensure_setup(db: AsyncSession, tenant_id: uuid.UUID) -> TaxProfile:
    """Idempotent. Creates the profile, the VAT codes with today's rate carried over (so sales price exactly as before), the
    VAT registration from the business's VAT settings, and the jurisdiction's statutory codes as pending review."""
    from app.modules.accounting.models.tax import TaxConfig
    from app.modules.tenants.models import Tenant
    profile = (await db.execute(select(TaxProfile).where(TaxProfile.tenant_id == tenant_id))).scalar_one_or_none()
    if profile is not None:
        return profile
    tenant = await db.get(Tenant, tenant_id)
    if tenant is None:
        raise NotFoundError("Business not found")
    profile = TaxProfile(tenant_id=tenant_id, legal_name=tenant.name, jurisdiction_code=await jurisdiction_for(db, tenant) or "RW", settings={})
    db.add(profile)
    # The VAT rate in use today: the business's old VAT setting, else the 18% the engine has always used.
    config = (await db.execute(select(TaxConfig).where(TaxConfig.tenant_id == tenant_id, TaxConfig.tax_type == "vat"))).scalar_one_or_none()
    rate = Decimal(str(config.rate)) if config is not None else Decimal("18.00")
    since = tenant.vat_registered_from or EPOCH
    for code, name, treatment in VAT_CODES:
        tc = TaxCode(tenant_id=tenant_id, tax_type="vat", code=code, name=name, treatment=treatment, recoverable=treatment == engine.STANDARD or None,
                     applies_to=["sales", "purchases", "expenses"], description=None)
        db.add(tc)
        await db.flush()
        db.add(TaxRuleVersion(tenant_id=tenant_id, tax_code_id=tc.id, version=1, method="percentage",
                              rate=rate if treatment == engine.STANDARD else Decimal(0), effective_from=since, status="approved",
                              approved_at=datetime.now(UTC),
                              review_reference="Carried over from the VAT rate this business already used in Pesaa",
                              notes="Created when Tax Management was set up; sales keep pricing exactly as before."))
    if tenant.vat_enabled and tenant.vat_number:
        db.add(TaxRegistration(tenant_id=tenant_id, tax_type="vat", registration_number=tenant.vat_number, status="active",
                               effective_from=since))
    # Statutory codes from the jurisdiction's templates: pending review, they calculate nothing until approved.
    jurisdiction = (await db.execute(select(TaxJurisdiction).where(TaxJurisdiction.code == profile.jurisdiction_code))).scalar_one_or_none()
    if jurisdiction is not None:
        for t in (await db.execute(select(TaxRuleTemplate).where(TaxRuleTemplate.jurisdiction_id == jurisdiction.id,
                                                                  TaxRuleTemplate.tax_type != "vat"))).scalars():
            await _copy_template(db, tenant_id, t, None)
    await db.flush()
    return profile


async def jurisdiction_for(db: AsyncSession, tenant) -> str | None:
    """The tax country a business points to: its country when set (name or code), else its base currency when only one
    country uses it (KES → Kenya). A shared currency (EUR, XOF, USD…) without a country decides nothing."""
    rows = (await db.execute(select(TaxJurisdiction.code, TaxJurisdiction.name, TaxJurisdiction.currency)
                             .where(TaxJurisdiction.is_active.is_(True)))).all()
    country = (getattr(tenant, "country", None) or "").strip().lower()
    if country:
        for code, name, _ in rows:
            if country in (code.lower(), name.lower()):
                return code
    same = [code for code, _, currency in rows if currency == (tenant.currency or "").upper()]
    return same[0] if len(same) == 1 else None


async def follow_business(db: AsyncSession, tenant, actor_user_id: uuid.UUID | None = None) -> str | None:
    """After the business's base currency or country changes, its tax profile follows when they clearly point to one country:
    that country's templates are offered, and its statutory codes are added pending review (they calculate nothing until
    approved). Codes the business already has are never changed. Returns the new country code, or None when nothing changed."""
    profile = (await db.execute(select(TaxProfile).where(TaxProfile.tenant_id == tenant.id))).scalar_one_or_none()
    if profile is None:
        return None  # set up later, from the business as it is then
    code = await jurisdiction_for(db, tenant)
    if code is None or code == profile.jurisdiction_code:
        return None
    old, profile.jurisdiction_code = profile.jurisdiction_code, code
    jurisdiction = (await db.execute(select(TaxJurisdiction).where(TaxJurisdiction.code == code))).scalar_one()
    for t in (await db.execute(select(TaxRuleTemplate).where(TaxRuleTemplate.jurisdiction_id == jurisdiction.id,
                                                              TaxRuleTemplate.tax_type != "vat", TaxRuleTemplate.status != "retired"))).scalars():
        await _copy_template(db, tenant.id, t, actor_user_id)
    from app.modules.audit.service import record_audit
    await record_audit(db, tenant_id=tenant.id, actor_user_id=actor_user_id, actor_name=None, action="tax.profile.country",
                       entity_type="tax_profile", entity_id=str(profile.id),
                       summary=f"Tax country changed from {old} to {code} with the business's currency/country",
                       changes={"jurisdiction_code": [old, code]})
    await db.flush()
    return code


async def _copy_template(db: AsyncSession, tenant_id: uuid.UUID, t: TaxRuleTemplate, user_id: uuid.UUID | None) -> TaxCode:
    code = (await db.execute(select(TaxCode).where(TaxCode.tenant_id == tenant_id, TaxCode.code == t.code))).scalar_one_or_none()
    if code is None:
        code = TaxCode(tenant_id=tenant_id, tax_type=t.tax_type, code=t.code, name=t.name, treatment=t.treatment, recoverable=t.recoverable,
                       applies_to=_applies(t.tax_type), template_id=t.id, description=t.notes)
        db.add(code)
        await db.flush()
    exists = (await db.execute(select(TaxRuleVersion.id).where(TaxRuleVersion.tax_code_id == code.id,
                                                               TaxRuleVersion.effective_from == t.effective_from))).first()
    if exists is None:
        db.add(TaxRuleVersion(tenant_id=tenant_id, tax_code_id=code.id, version=await _next_version(db, code.id), method=t.method,
                              rate=t.rate, brackets=t.brackets, effective_from=t.effective_from, effective_to=t.effective_to,
                              status="pending_review", review_reference=t.review_reference if t.status == "approved" else None,
                              notes=f"From the {t.code} template{' (' + t.source + ')' if t.source else ''}. Approve after review.",
                              created_by=user_id))
    return code


def _applies(tax_type: str) -> list[str]:
    return {"vat": ["sales", "purchases", "expenses"], "withholding": ["expenses", "purchases"], "paye": ["payroll"],
            "rssb_employee": ["payroll"], "rssb_employer": ["payroll"], "excise": ["sales"]}.get(tax_type, [])


async def apply_template(db: AsyncSession, tenant_id: uuid.UUID, template_id: uuid.UUID, user_id: uuid.UUID) -> TaxCode:
    t = await db.get(TaxRuleTemplate, template_id)
    if t is None:
        raise NotFoundError("Template not found")
    return await _copy_template(db, tenant_id, t, user_id)


# ── Lookups the engine uses ────────────────────────────────────────────────────────────────────────────────────────────────

def _in_force(on: date):
    return and_(TaxRuleVersion.effective_from <= on, or_(TaxRuleVersion.effective_to.is_(None), TaxRuleVersion.effective_to >= on))


async def version_for(db: AsyncSession, tenant_id: uuid.UUID, code: str, on: date) -> TaxRuleVersion | None:
    """The approved version of a code in force on a day (the latest version wins if two overlap)."""
    return (await db.execute(
        select(TaxRuleVersion).join(TaxCode, TaxCode.id == TaxRuleVersion.tax_code_id)
        .where(TaxCode.tenant_id == tenant_id, TaxCode.code == code, TaxCode.is_active.is_(True), TaxRuleVersion.status == "approved", _in_force(on))
        .order_by(TaxRuleVersion.version.desc()).limit(1))).scalar_one_or_none()


async def type_version(db: AsyncSession, tenant_id: uuid.UUID, tax_type: str, on: date) -> tuple[TaxCode, TaxRuleVersion] | None:
    """The approved rule of a tax type in force on a day (PAYE, RSSB…: one active code per type)."""
    row = (await db.execute(
        select(TaxCode, TaxRuleVersion).join(TaxRuleVersion, TaxRuleVersion.tax_code_id == TaxCode.id)
        .where(TaxCode.tenant_id == tenant_id, TaxCode.tax_type == tax_type, TaxCode.is_active.is_(True), TaxRuleVersion.status == "approved", _in_force(on))
        .order_by(TaxRuleVersion.version.desc()).limit(1))).first()
    return (row[0], row[1]) if row else None


async def vat_standard(db: AsyncSession, tenant_id: uuid.UUID, on: date | None = None) -> tuple[Decimal, uuid.UUID] | None:
    """The standard VAT rate in force on a day and the version that sets it; None when the business has no approved VAT rule
    (Tax Management not set up yet: the old VAT setting applies, exactly as before)."""
    v = (await db.execute(
        select(TaxRuleVersion).join(TaxCode, TaxCode.id == TaxRuleVersion.tax_code_id)
        .where(TaxCode.tenant_id == tenant_id, TaxCode.tax_type == "vat", TaxCode.treatment == engine.STANDARD, TaxCode.is_active.is_(True),
               TaxRuleVersion.status == "approved", _in_force(on or datetime.now(UTC).date()))
        .order_by(TaxRuleVersion.version.desc()).limit(1))).scalar_one_or_none()
    return (Decimal(str(v.rate)), v.id) if v is not None and v.rate is not None else None


def as_rule(code: TaxCode, v: TaxRuleVersion) -> engine.Rule:
    return engine.Rule(code=code.code, method=v.method, rate=Decimal(str(v.rate or 0)), brackets=v.brackets, compound=v.compound, version_id=str(v.id))


# ── Codes and versions (Rules & Codes) ────────────────────────────────────────────────────────────────────────────────────

def _check_rule(method: str, rate, brackets) -> None:
    if method not in METHODS:
        raise ValidationError("Choose percentage, progressive bands or a fixed amount")
    if method == "brackets":
        if not brackets:
            raise ValidationError("Add at least one band")
        try:
            engine.progressive(Decimal(100), brackets)
        except (ValueError, TypeError, ArithmeticError) as exc:
            raise ValidationError(f"The bands are not valid: {exc}") from exc
        if brackets[-1].get("upto") is not None:
            raise ValidationError("The last band must have no upper limit")
    elif rate is None or Decimal(str(rate)) < 0 or Decimal(str(rate)) >= 1000:
        raise ValidationError("Enter a rate from 0")


async def _next_version(db: AsyncSession, code_id: uuid.UUID) -> int:
    return int((await db.execute(select(func.coalesce(func.max(TaxRuleVersion.version), 0)).where(TaxRuleVersion.tax_code_id == code_id))).scalar_one()) + 1


async def create_code(db: AsyncSession, tenant_id: uuid.UUID, user_id: uuid.UUID, data) -> TaxCode:
    if data.tax_type not in TAX_TYPES:
        raise ValidationError("Unknown tax type")
    if (await db.execute(select(TaxCode.id).where(TaxCode.tenant_id == tenant_id, TaxCode.code == data.code))).first():
        raise ConflictError(f"Tax code {data.code} already exists")
    if data.tax_type == "vat" and data.treatment not in engine.TREATMENTS:
        raise ValidationError("A VAT code needs a treatment: standard, zero-rated, exempt or out of scope")
    _check_rule(data.method, data.rate, data.brackets)
    code = TaxCode(tenant_id=tenant_id, tax_type=data.tax_type, code=data.code, name=data.name, treatment=data.treatment,
                   recoverable=data.recoverable, applies_to=data.applies_to or _applies(data.tax_type), description=data.description,
                   jurisdiction_code=data.jurisdiction_code or "RW")
    db.add(code)
    await db.flush()
    db.add(TaxRuleVersion(tenant_id=tenant_id, tax_code_id=code.id, version=1, method=data.method, rate=data.rate, brackets=data.brackets,
                          pricing=data.pricing, compound=data.compound, effective_from=data.effective_from, effective_to=data.effective_to,
                          status="pending_review" if data.tax_type in STATUTORY_TYPES else "draft", notes=data.notes, created_by=user_id))
    await db.flush()
    return code


async def update_code(db: AsyncSession, tenant_id: uuid.UUID, code_id: uuid.UUID, data) -> TaxCode:
    code = await _code(db, tenant_id, code_id)
    for field in ("name", "description", "recoverable", "applies_to", "is_active"):
        if field in data.model_fields_set:
            setattr(code, field, getattr(data, field))
    return code


async def _code(db: AsyncSession, tenant_id: uuid.UUID, code_id: uuid.UUID) -> TaxCode:
    code = await db.get(TaxCode, code_id)
    if code is None or code.tenant_id != tenant_id:
        raise NotFoundError("Tax code not found")
    return code


async def _version(db: AsyncSession, tenant_id: uuid.UUID, version_id: uuid.UUID, lock: bool = False) -> TaxRuleVersion:
    q = select(TaxRuleVersion).where(TaxRuleVersion.id == version_id, TaxRuleVersion.tenant_id == tenant_id)
    v = (await db.execute(q.with_for_update() if lock else q)).scalar_one_or_none()
    if v is None:
        raise NotFoundError("Rule version not found")
    return v


async def last_use(db: AsyncSession, version_id: uuid.UUID) -> date | None:
    """The last transaction date a version was used on (ledger entries and priced sale lines)."""
    from app.modules.sales.models.order import Order
    from app.modules.sales.models.order_item import OrderItem
    ledger = (await db.execute(select(func.max(TaxLedgerEntry.transaction_date)).where(TaxLedgerEntry.rule_version_id == version_id))).scalar()
    sold = (await db.execute(select(func.max(func.date(Order.ordered_at))).join(OrderItem, OrderItem.order_id == Order.id)
                             .where(OrderItem.tax_rule_version_id == version_id))).scalar()
    days = [d for d in (ledger, sold) if d is not None]
    return max(days) if days else None


async def add_version(db: AsyncSession, tenant_id: uuid.UUID, user_id: uuid.UUID, code_id: uuid.UUID, data) -> TaxRuleVersion:
    """A new rate from a date. It must start after the last day the version it replaces was used, so no posted calculation
    would have been priced differently."""
    code = await _code(db, tenant_id, code_id)
    _check_rule(data.method, data.rate, data.brackets)
    if data.effective_to and data.effective_to < data.effective_from:
        raise ValidationError("The end date is before the start date")
    v = TaxRuleVersion(tenant_id=tenant_id, tax_code_id=code.id, version=await _next_version(db, code.id), method=data.method, rate=data.rate,
                       brackets=data.brackets, pricing=data.pricing, compound=data.compound, effective_from=data.effective_from,
                       effective_to=data.effective_to, status="pending_review" if code.tax_type in STATUTORY_TYPES else "draft",
                       notes=data.notes, created_by=user_id)
    db.add(v)
    await db.flush()
    return v


async def update_version(db: AsyncSession, tenant_id: uuid.UUID, version_id: uuid.UUID, data) -> TaxRuleVersion:
    v = await _version(db, tenant_id, version_id, lock=True)
    if v.status in ("approved", "retired"):
        raise ConflictError("An approved version is never edited: add a new version from the date the change applies")
    fields = data.model_dump(exclude_unset=True)
    for field, value in fields.items():
        setattr(v, field, value)
    _check_rule(v.method, v.rate, v.brackets)
    return v


async def submit_version(db: AsyncSession, tenant_id: uuid.UUID, version_id: uuid.UUID) -> TaxRuleVersion:
    v = await _version(db, tenant_id, version_id, lock=True)
    if v.status != "draft":
        raise ConflictError("Only a draft can be sent for review")
    v.status = "pending_review"
    return v


async def approve_version(db: AsyncSession, tenant_id: uuid.UUID, version_id: uuid.UUID, user, review_reference: str | None) -> TaxRuleVersion:
    """Approve a version: four eyes (not the person who wrote it, unless it is the owner) and, for statutory taxes, the name of
    whoever reviewed it against the law. The version before it is closed the day before this one starts."""
    v = await _version(db, tenant_id, version_id, lock=True)
    code = await _code(db, tenant_id, v.tax_code_id)
    if v.status not in ("draft", "pending_review"):
        raise ConflictError(f"This version is already {v.status.replace('_', ' ')}")
    if v.created_by and v.created_by == user.id and not user.is_superuser:
        raise ValidationError("Someone other than the person who set up this rule must approve it")
    reference = (review_reference or v.review_reference or "").strip()
    if code.tax_type in STATUTORY_TYPES and len(reference) < 5:
        raise ValidationError("Say who reviewed this rule against the law (name, qualification and date) before approving it")
    previous = (await db.execute(select(TaxRuleVersion).where(
        TaxRuleVersion.tax_code_id == v.tax_code_id, TaxRuleVersion.status == "approved", TaxRuleVersion.id != v.id,
        TaxRuleVersion.effective_from < v.effective_from, or_(TaxRuleVersion.effective_to.is_(None), TaxRuleVersion.effective_to >= v.effective_from))
        .with_for_update())).scalars().all()
    for p in previous:
        used = await last_use(db, p.id)
        if used is not None and used >= v.effective_from:
            raise ValidationError(f"Version {p.version} was already used on {used.isoformat()}: the new rate must start after that day")
        p.effective_to = v.effective_from - timedelta(days=1)
    same_day = (await db.execute(select(TaxRuleVersion.id).where(
        TaxRuleVersion.tax_code_id == v.tax_code_id, TaxRuleVersion.status == "approved", TaxRuleVersion.id != v.id,
        TaxRuleVersion.effective_from >= v.effective_from))).first()
    if same_day is not None:
        raise ValidationError("An approved version already starts on or after this date: retire it first or choose a later start date")
    v.status = "approved"
    v.review_reference = reference or v.review_reference
    v.approved_by = user.id
    v.approved_at = datetime.now(UTC)
    return v


async def retire_version(db: AsyncSession, tenant_id: uuid.UUID, version_id: uuid.UUID, on: date | None) -> TaxRuleVersion:
    """Withdraw a version. A version already used can only be ended (from a day after its last use), never removed."""
    v = await _version(db, tenant_id, version_id, lock=True)
    if v.status == "retired":
        raise ConflictError("Already retired")
    if v.status != "approved":
        v.status = "retired"
        return v
    used = await last_use(db, v.id)
    end = on or datetime.now(UTC).date()
    if used is not None and end < used:
        raise ValidationError(f"This version was used until {used.isoformat()}: end it on or after that day")
    v.effective_to = end
    return v


async def list_codes(db: AsyncSession, tenant_id: uuid.UUID) -> list[dict]:
    today = datetime.now(UTC).date()
    codes = (await db.execute(select(TaxCode).where(TaxCode.tenant_id == tenant_id).order_by(TaxCode.tax_type, TaxCode.code))).scalars().all()
    versions = (await db.execute(select(TaxRuleVersion).where(TaxRuleVersion.tenant_id == tenant_id).order_by(TaxRuleVersion.version))).scalars().all()
    by_code: dict[uuid.UUID, list] = {}
    for v in versions:
        by_code.setdefault(v.tax_code_id, []).append(v)
    out = []
    for c in codes:
        vs = by_code.get(c.id, [])
        current = next((v for v in reversed(vs) if v.status == "approved" and v.effective_from <= today and (v.effective_to is None or v.effective_to >= today)), None)
        out.append({"id": c.id, "tax_type": c.tax_type, "code": c.code, "name": c.name, "treatment": c.treatment, "recoverable": c.recoverable,
                    "applies_to": c.applies_to, "jurisdiction_code": c.jurisdiction_code, "is_active": c.is_active, "description": c.description,
                    "statutory": c.tax_type in STATUTORY_TYPES,
                    "current": version_dict(current) if current else None,
                    "pending": sum(1 for v in vs if v.status in ("draft", "pending_review")),
                    "versions": [version_dict(v) for v in vs]})
    return out


def version_dict(v: TaxRuleVersion) -> dict:
    return {"id": v.id, "version": v.version, "method": v.method, "rate": v.rate, "brackets": v.brackets, "pricing": v.pricing,
            "compound": v.compound, "effective_from": v.effective_from, "effective_to": v.effective_to, "status": v.status,
            "review_reference": v.review_reference, "notes": v.notes, "created_by": v.created_by, "approved_by": v.approved_by,
            "approved_at": v.approved_at}


async def preview(db: AsyncSession, tenant_id: uuid.UUID, amount: Decimal, codes: list[str], on: date, mode: str, quantity: Decimal) -> dict:
    """What the engine would charge, with the versions in force that day. Posts nothing."""
    rules, missing = [], []
    for c in codes:
        code = (await db.execute(select(TaxCode).where(TaxCode.tenant_id == tenant_id, TaxCode.code == c))).scalar_one_or_none()
        v = await version_for(db, tenant_id, c, on) if code else None
        if code is None or v is None:
            missing.append(c)
            continue
        rules.append(as_rule(code, v))
    try:
        result = engine.apply_rules(amount, rules, mode=mode, quantity=quantity)
    except ValueError as exc:
        raise ValidationError(str(exc)) from exc
    return {**result, "date": on.isoformat(), "not_in_force": missing}


# ── Legacy tax records (accounting_tax_*) ─────────────────────────────────────────────────────────────────────────────────

LEGACY_TYPES = {"paye": "paye", "withholding": "withholding", "consumption": "excise", "corporate": "corporate_income", "personal_income": "other"}


async def migrate_legacy(db: AsyncSession, tenant_id: uuid.UUID) -> dict:
    """Idempotent. The old per-type tax settings become codes pending review (they never calculated anything, and nothing is
    approved on their behalf); the old payment records become read-only 'legacy' tax payments (they were never posted to the
    books, so they are not posted now either). The old tables stay as they are, read-only."""
    from app.modules.accounting.models.tax import TaxConfig, TaxPayment
    from app.modules.tax.models import TaxPaymentRecord
    codes = payments = 0
    for cfg in (await db.execute(select(TaxConfig).where(TaxConfig.tenant_id == tenant_id, TaxConfig.tax_type != "vat"))).scalars():
        tax_type = LEGACY_TYPES.get(cfg.tax_type, "other")
        code_name = f"OLD-{cfg.tax_type.upper()}"[:30]
        if (await db.execute(select(TaxCode.id).where(TaxCode.tenant_id == tenant_id, TaxCode.code == code_name))).first():
            continue
        tc = TaxCode(tenant_id=tenant_id, tax_type=tax_type, code=code_name, name=f"{cfg.name} (from the old tax settings)", applies_to=_applies(tax_type),
                     is_active=bool(cfg.is_active), description=cfg.description)
        db.add(tc)
        await db.flush()
        db.add(TaxRuleVersion(tenant_id=tenant_id, tax_code_id=tc.id, version=1, method="fixed" if cfg.rate_type == "fixed" else "percentage",
                              rate=Decimal(str(cfg.rate)), effective_from=cfg.effective_from, effective_to=cfg.effective_to, status="pending_review",
                              notes="Moved from the old tax settings, which never calculated anything. Review before approving."))
        codes += 1
    for old in (await db.execute(select(TaxPayment).where(TaxPayment.tenant_id == tenant_id))).scalars():
        if (await db.execute(select(TaxPaymentRecord.id).where(TaxPaymentRecord.legacy_id == old.id))).first():
            continue
        db.add(TaxPaymentRecord(tenant_id=tenant_id, reference=f"OLD-{old.payment_reference}"[:30], client_reference=f"legacy:{old.id}",
                                tax_type=LEGACY_TYPES.get(old.tax_type, old.tax_type if old.tax_type in TAX_TYPES else "other"),
                                amount=Decimal(str(old.amount)), payment_date=old.payment_date, payment_method=old.payment_method or "bank_transfer",
                                payment_reference=old.payment_reference, status="legacy", legacy_id=old.id,
                                notes="\n".join(x for x in (f"Recorded in the old tax screen for {old.period} ({old.status}); never posted to the books.", old.notes) if x)))
        payments += 1
    await db.flush()
    return {"codes": codes, "payments": payments}
