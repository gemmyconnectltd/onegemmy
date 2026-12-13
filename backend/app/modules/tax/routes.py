"""Tax Management API: /tenants/tax/* (mounted with the accounting module) and /admin/tax/* (Pesaa platform templates).

Every route checks its tax_* permission on the server. Company-wide records (rules, obligations, payments, returns, adjustments,
reconciliation, settings) need a business-wide finance account; branch-limited users only see their branches' ledger lines,
dashboard figures and branch-level reports."""
import uuid
from datetime import UTC, date, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, or_, select

from app.core.branches import has_branch_restriction, visible_branches
from app.core.deps import CurrentUser, DbSession, get_current_active_superuser, require_feature
from app.core.exceptions import ConflictError, ForbiddenError, NotFoundError, ValidationError
from app.core.pagination import PageQuery
from app.core.response import paginated_response, success_response
from app.modules.accounting.service.workspace import allow, encoded
from app.modules.audit.service import record_audit
from app.modules.tax import accounts, ledger, operations, reporting, rules, schemas
from app.modules.tax.models import (
    TAX_TYPE_LABELS,
    TaxAdjustment,
    TaxJurisdiction,
    TaxLedgerEntry,
    TaxPaymentRecord,
    TaxPeriod,
    TaxProfile,
    TaxReconciliation,
    TaxRegistration,
    TaxReturn,
    TaxRuleTemplate,
)

# Its own module: Pesaa sells and switches it per business (Super Admin), and a business administrator can turn it off.
# It sits inside the Accounting router, so Accounting's switch and write guard apply as well.
router = APIRouter(prefix="/tax", tags=["Tax Management"], dependencies=[Depends(require_feature("tax"))])
admin_router = APIRouter(prefix="/admin/tax", tags=["Super Admin - Tax templates"], dependencies=[Depends(get_current_active_superuser)])


def _ok(data=None, message: str = "Success", status_code: int = 200):
    return success_response(data=encoded(data), message=message, status_code=status_code)


def _company(user, resource: str, action: str = "read") -> uuid.UUID:
    tenant_id = allow(user, resource, action)
    if has_branch_restriction(user) and not user.is_superuser:
        raise ForbiddenError("Company tax records need a business-wide finance account")
    return tenant_id


def _branches(user) -> list[uuid.UUID] | None:
    return visible_branches(user, None) if has_branch_restriction(user) else None


async def _setup(db, tenant_id: uuid.UUID) -> None:
    """First use: profile, VAT codes carried over, templates; then bring the ledger up to date (cheap when nothing is new)."""
    await rules.ensure_setup(db, tenant_id)
    await ledger.sync(db, tenant_id)


def _range(start: date | None, end: date | None) -> tuple[date, date]:
    today = datetime.now(UTC).date()
    end = end or today
    start = start or end.replace(day=1)
    if end < start:
        raise ValidationError("The start date must be on or before the end date")
    return start, end


# ── Overview and health ──────────────────────────────────────────────────────────────────────────────────────────────────

@router.get("/overview")
async def overview(db: DbSession, user: CurrentUser, start: date | None = Query(None, alias="from"), end: date | None = Query(None, alias="to")):
    tenant_id = allow(user, "tax_ledger")
    await _setup(db, tenant_id)
    s, e = _range(start, end)
    branches = _branches(user)
    full = branches is None and (user.is_superuser or "tax_returns:read" in user.permissions_names or "tax_payments:read" in user.permissions_names)
    data = await reporting.dashboard(db, tenant_id, s, e, branches, full=full)
    await db.commit()
    return _ok(data)


@router.get("/health")
async def health(db: DbSession, user: CurrentUser):
    tenant_id = _company(user, "tax_settings")
    await _setup(db, tenant_id)
    data = await reporting.health(db, tenant_id)
    await db.commit()
    return _ok(data)


# ── Profile, registrations, settings, account mappings ───────────────────────────────────────────────────────────────────

async def _profile_dict(db, tenant_id: uuid.UUID) -> dict:
    from app.modules.tenants.models.tenant import Tenant
    p = (await db.execute(select(TaxProfile).where(TaxProfile.tenant_id == tenant_id))).scalar_one()
    t = await db.get(Tenant, tenant_id)
    regs = (await db.execute(select(TaxRegistration).where(TaxRegistration.tenant_id == tenant_id).order_by(TaxRegistration.tax_type, TaxRegistration.effective_from))).scalars().all()
    juris = (await db.execute(select(TaxJurisdiction).where(TaxJurisdiction.code == p.jurisdiction_code))).scalar_one_or_none()
    return {"id": p.id, "legal_name": p.legal_name, "tin": p.tin, "jurisdiction_code": p.jurisdiction_code,
            "jurisdiction": {"name": juris.name, "currency": juris.currency, "authority": juris.authority} if juris else None,
            "contact_name": p.contact_name, "contact_email": p.contact_email, "contact_phone": p.contact_phone,
            "settings": {"approvals": {"payments": False, "adjustments": True, **(p.settings or {}).get("approvals", {})},
                         "notify_days_before": (p.settings or {}).get("notify_days_before", 5)},
            "vat": {"registered": bool(t.vat_enabled), "number": t.vat_number, "registered_from": t.vat_registered_from, "pricing_mode": t.vat_pricing_mode},
            "registrations": [{"id": r.id, "tax_type": r.tax_type, "tax_type_label": TAX_TYPE_LABELS.get(r.tax_type, r.tax_type),
                               "registration_number": r.registration_number, "status": r.status, "effective_from": r.effective_from,
                               "effective_to": r.effective_to, "filing_frequency": r.filing_frequency, "filing_due_days": r.filing_due_days,
                               "payment_due_days": r.payment_due_days, "authority": r.authority, "notes": r.notes} for r in regs]}


@router.get("/profile")
async def get_profile(db: DbSession, user: CurrentUser):
    tenant_id = _company(user, "tax_settings")
    await _setup(db, tenant_id)
    data = await _profile_dict(db, tenant_id)
    await db.commit()
    return _ok(data)


@router.patch("/profile")
async def update_profile(data: schemas.ProfileUpdate, db: DbSession, user: CurrentUser):
    tenant_id = _company(user, "tax_settings", "update")
    p = await rules.ensure_setup(db, tenant_id)
    changes = data.model_dump(exclude_unset=True)
    if changes.get("jurisdiction_code"):
        changes["jurisdiction_code"] = changes["jurisdiction_code"].upper()
        if not (await db.execute(select(TaxJurisdiction.id).where(TaxJurisdiction.code == changes["jurisdiction_code"],
                                                                   TaxJurisdiction.is_active.is_(True)))).first():
            raise ValidationError("Unknown jurisdiction")
    for k, v in changes.items():
        if k == "jurisdiction_code" and not v:
            continue
        setattr(p, k, v)
    await record_audit(db, tenant_id=tenant_id, actor_user_id=user.id, actor_name=user.full_name, action="tax.profile.update", entity_type="tax_profile",
                       entity_id=str(p.id), summary="Updated the tax profile", changes={k: str(v) for k, v in changes.items()})
    await db.commit()
    return _ok(await _profile_dict(db, tenant_id), "Tax profile saved")


@router.patch("/settings")
async def update_settings(data: schemas.SettingsUpdate, db: DbSession, user: CurrentUser):
    tenant_id = _company(user, "tax_settings", "update")
    p = await rules.ensure_setup(db, tenant_id)
    settings = dict(p.settings or {})
    if data.approvals is not None:
        settings["approvals"] = data.approvals.model_dump()
    if data.notify_days_before is not None:
        settings["notify_days_before"] = data.notify_days_before
    p.settings = settings
    await record_audit(db, tenant_id=tenant_id, actor_user_id=user.id, actor_name=user.full_name, action="tax.settings.update", entity_type="tax_profile",
                       entity_id=str(p.id), summary="Changed tax settings", changes=settings)
    await db.commit()
    return _ok(await _profile_dict(db, tenant_id), "Settings saved")


@router.post("/registrations")
async def add_registration(data: schemas.RegistrationIn, db: DbSession, user: CurrentUser):
    tenant_id = _company(user, "tax_settings", "update")
    await rules.ensure_setup(db, tenant_id)
    if data.effective_to and data.effective_to < data.effective_from:
        raise ValidationError("The end date is before the start date")
    overlap = (await db.execute(select(TaxRegistration.id).where(TaxRegistration.tenant_id == tenant_id, TaxRegistration.tax_type == data.tax_type,
                                                                 TaxRegistration.status == "active", or_(TaxRegistration.effective_to.is_(None),
                                                                                                         TaxRegistration.effective_to >= data.effective_from)))).first()
    if overlap and data.status == "active":
        raise ConflictError(f"An active {TAX_TYPE_LABELS.get(data.tax_type)} registration already covers that date: end it first")
    reg = TaxRegistration(tenant_id=tenant_id, **data.model_dump())
    db.add(reg)
    await db.flush()
    await record_audit(db, tenant_id=tenant_id, actor_user_id=user.id, actor_name=user.full_name, action="tax.registration.create", entity_type="tax_registration",
                       entity_id=str(reg.id), summary=f"Added {TAX_TYPE_LABELS.get(reg.tax_type)} registration {reg.registration_number or ''}".strip())
    await operations.generate_periods(db, tenant_id)
    await db.commit()
    return _ok(await _profile_dict(db, tenant_id), "Registration added", 201)


@router.patch("/registrations/{reg_id}")
async def update_registration(reg_id: uuid.UUID, data: schemas.RegistrationUpdate, db: DbSession, user: CurrentUser):
    tenant_id = _company(user, "tax_settings", "update")
    reg = await db.get(TaxRegistration, reg_id)
    if reg is None or reg.tenant_id != tenant_id:
        raise NotFoundError("Registration not found")
    changes = data.model_dump(exclude_unset=True)
    for k, v in changes.items():
        setattr(reg, k, v)
    if reg.effective_to and reg.effective_to < reg.effective_from:
        raise ValidationError("The end date is before the start date")
    await record_audit(db, tenant_id=tenant_id, actor_user_id=user.id, actor_name=user.full_name, action="tax.registration.update", entity_type="tax_registration",
                       entity_id=str(reg.id), summary=f"Updated {TAX_TYPE_LABELS.get(reg.tax_type)} registration", changes={k: str(v) for k, v in changes.items()})
    await operations.generate_periods(db, tenant_id)
    await db.commit()
    return _ok(await _profile_dict(db, tenant_id), "Registration saved")


@router.get("/accounts")
async def get_accounts(db: DbSession, user: CurrentUser):
    tenant_id = _company(user, "tax_settings")
    return _ok(await accounts.describe(db, tenant_id))


@router.put("/accounts")
async def set_account(data: schemas.AccountMappingIn, db: DbSession, user: CurrentUser):
    tenant_id = _company(user, "tax_settings", "update")
    await accounts.set_mapping(db, tenant_id, data.purpose, data.account_id)
    await record_audit(db, tenant_id=tenant_id, actor_user_id=user.id, actor_name=user.full_name, action="tax.accounts.map", entity_type="tax_account_mapping",
                       entity_id=data.purpose, summary=f"Mapped {data.purpose} to account {data.account_id or 'default'}")
    await db.commit()
    return _ok(await accounts.describe(db, tenant_id), "Account mapping saved")


# ── Rules and codes ──────────────────────────────────────────────────────────────────────────────────────────────────────

@router.get("/codes")
async def list_codes(db: DbSession, user: CurrentUser):
    tenant_id = allow(user, "tax_rules")
    await _setup(db, tenant_id)
    data = await rules.list_codes(db, tenant_id)
    await db.commit()
    return _ok(data)


async def _audit_rule(db, user, tenant_id, action, entity_id, summary, changes=None):
    await record_audit(db, tenant_id=tenant_id, actor_user_id=user.id, actor_name=user.full_name, action=f"tax.rule.{action}", entity_type="tax_rule",
                       entity_id=str(entity_id), summary=summary, changes=encoded(changes) if changes else None)


@router.post("/codes")
async def create_code(data: schemas.CodeCreate, db: DbSession, user: CurrentUser):
    tenant_id = _company(user, "tax_rules", "create")
    await rules.ensure_setup(db, tenant_id)
    code = await rules.create_code(db, tenant_id, user.id, data)
    await _audit_rule(db, user, tenant_id, "create", code.id, f"Created tax code {code.code}", data.model_dump())
    await db.commit()
    return _ok({"id": code.id}, "Tax code created", 201)


@router.patch("/codes/{code_id}")
async def update_code(code_id: uuid.UUID, data: schemas.CodeUpdate, db: DbSession, user: CurrentUser):
    tenant_id = _company(user, "tax_rules", "update")
    code = await rules.update_code(db, tenant_id, code_id, data)
    await _audit_rule(db, user, tenant_id, "update", code.id, f"Updated tax code {code.code}", data.model_dump(exclude_unset=True))
    await db.commit()
    return _ok({"id": code.id}, "Tax code saved")


@router.post("/codes/{code_id}/versions")
async def add_version(code_id: uuid.UUID, data: schemas.VersionCreate, db: DbSession, user: CurrentUser):
    tenant_id = _company(user, "tax_rules", "create")
    v = await rules.add_version(db, tenant_id, user.id, code_id, data)
    await _audit_rule(db, user, tenant_id, "version", v.id, f"Added version {v.version} from {v.effective_from}", data.model_dump())
    await db.commit()
    await db.refresh(v)
    return _ok(rules.version_dict(v), "Version added", 201)


@router.patch("/versions/{version_id}")
async def update_version(version_id: uuid.UUID, data: schemas.VersionUpdate, db: DbSession, user: CurrentUser):
    tenant_id = _company(user, "tax_rules", "update")
    v = await rules.update_version(db, tenant_id, version_id, data)
    await _audit_rule(db, user, tenant_id, "edit", v.id, f"Edited draft version {v.version}", data.model_dump(exclude_unset=True))
    await db.commit()
    await db.refresh(v)
    return _ok(rules.version_dict(v), "Version saved")


@router.post("/versions/{version_id}/submit")
async def submit_version(version_id: uuid.UUID, db: DbSession, user: CurrentUser):
    tenant_id = _company(user, "tax_rules", "update")
    v = await rules.submit_version(db, tenant_id, version_id)
    await _audit_rule(db, user, tenant_id, "submit", v.id, f"Sent version {v.version} for review")
    await operations._notify(db, tenant_id, "tax.approval", "A tax rule is waiting for review", f"Version {v.version} from {v.effective_from}",
                             f"tax-rule:{v.id}", "/tax/rules", actor=user.id)
    await db.commit()
    await db.refresh(v)
    return _ok(rules.version_dict(v), "Sent for review")


@router.post("/versions/{version_id}/approve")
async def approve_version(version_id: uuid.UUID, data: schemas.VersionApprove, db: DbSession, user: CurrentUser):
    tenant_id = _company(user, "tax_rules", "approve")
    v = await rules.approve_version(db, tenant_id, version_id, user, data.review_reference)
    await _audit_rule(db, user, tenant_id, "approve", v.id, f"Approved version {v.version} from {v.effective_from}", {"review_reference": v.review_reference})
    await db.commit()
    await db.refresh(v)
    return _ok(rules.version_dict(v), "Version approved")


@router.post("/versions/{version_id}/retire")
async def retire_version(version_id: uuid.UUID, data: schemas.VersionRetire, db: DbSession, user: CurrentUser):
    tenant_id = _company(user, "tax_rules", "approve")
    v = await rules.retire_version(db, tenant_id, version_id, data.effective_to)
    await _audit_rule(db, user, tenant_id, "retire", v.id, f"Ended version {v.version}", {"effective_to": v.effective_to})
    await db.commit()
    await db.refresh(v)
    return _ok(rules.version_dict(v), "Version ended")


def _can_preview(user: CurrentUser) -> uuid.UUID:
    """Checked as a dependency so a user without the permission gets 403 before the body is validated."""
    return allow(user, "tax_rules")


@router.post("/preview")
async def preview(data: schemas.PreviewIn, db: DbSession, tenant_id: Annotated[uuid.UUID, Depends(_can_preview)]):
    return _ok(await rules.preview(db, tenant_id, data.amount, [c.upper() for c in data.codes], data.on or datetime.now(UTC).date(), data.mode, data.quantity))


@router.get("/jurisdictions")
async def jurisdictions(db: DbSession, user: CurrentUser):
    """The countries Pesaa keeps tax templates for, to choose the business's own in its tax profile."""
    allow(user, "tax_settings")
    rows = (await db.execute(select(TaxJurisdiction).where(TaxJurisdiction.is_active.is_(True)).order_by(TaxJurisdiction.name))).scalars().all()
    return _ok([{"code": j.code, "name": j.name, "currency": j.currency, "authority": j.authority} for j in rows])


@router.get("/templates")
async def jurisdiction_templates(db: DbSession, user: CurrentUser):
    """The templates Pesaa publishes for the business's jurisdiction (to add a code from one)."""
    tenant_id = allow(user, "tax_rules")
    p = await rules.ensure_setup(db, tenant_id)
    j = (await db.execute(select(TaxJurisdiction).where(TaxJurisdiction.code == p.jurisdiction_code))).scalar_one_or_none()
    items = [] if j is None else (await db.execute(select(TaxRuleTemplate).where(TaxRuleTemplate.jurisdiction_id == j.id, TaxRuleTemplate.status != "retired")
                                                   .order_by(TaxRuleTemplate.tax_type, TaxRuleTemplate.code))).scalars().all()
    await db.commit()
    return _ok([_template_dict(t) for t in items])


@router.post("/templates/{template_id}/apply")
async def apply_template(template_id: uuid.UUID, db: DbSession, user: CurrentUser):
    tenant_id = _company(user, "tax_rules", "create")
    code = await rules.apply_template(db, tenant_id, template_id, user.id)
    await _audit_rule(db, user, tenant_id, "template", code.id, f"Added {code.code} from the Pesaa template (pending review)")
    await db.commit()
    return _ok({"id": code.id}, "Added from the template, pending review", 201)


# ── Ledger ───────────────────────────────────────────────────────────────────────────────────────────────────────────────

@router.get("/ledger")
async def ledger_entries(db: DbSession, user: CurrentUser, page: PageQuery, start: date | None = Query(None, alias="from"), end: date | None = Query(None, alias="to"),
                         tax_type: str | None = None, direction: str | None = None, source: str | None = None, branch_id: uuid.UUID | None = None,
                         search: str | None = Query(None, max_length=100)):
    tenant_id = allow(user, "tax_ledger")
    await _setup(db, tenant_id)
    s, e = _range(start, end)
    branches = _branches(user)
    if branch_id is not None:
        if branches is not None and branch_id not in branches:
            raise ForbiddenError("Not one of your branches")
        branches = [branch_id]
    cond = reporting._ledger_cond(tenant_id, s, e, branches, tax_type)
    if direction in ("output", "input"):
        cond.append(TaxLedgerEntry.direction == direction)
    if source:
        cond.append(TaxLedgerEntry.source_module == source)
    if search:
        like = f"%{search.strip()}%"
        cond.append(or_(TaxLedgerEntry.source_reference.ilike(like), TaxLedgerEntry.journal_reference.ilike(like), TaxLedgerEntry.description.ilike(like),
                        TaxLedgerEntry.tax_code.ilike(like)))
    total = (await db.execute(select(func.count()).select_from(TaxLedgerEntry).where(*cond))).scalar_one()
    sums = (await db.execute(select(TaxLedgerEntry.direction, func.sum(TaxLedgerEntry.tax_amount)).where(*cond).group_by(TaxLedgerEntry.direction))).all()
    rows = (await db.execute(select(TaxLedgerEntry).where(*cond).order_by(TaxLedgerEntry.transaction_date.desc(), TaxLedgerEntry.entry_no.desc())
                             .offset(page.offset).limit(page.limit))).scalars().all()
    await db.commit()
    return _ok({"items": [reporting.entry_dict(r) for r in rows], "total": total, "page": page.page, "page_size": page.page_size,
                "totals": {d: v for d, v in sums}})


@router.get("/ledger/verify")
async def ledger_verify(db: DbSession, user: CurrentUser, start: date | None = Query(None, alias="from"), end: date | None = Query(None, alias="to")):
    tenant_id = _company(user, "tax_ledger")
    await ledger.sync_all(db, tenant_id)
    s, e = _range(start, end)
    data = {"rows": await ledger.verify(db, tenant_id, s, e), "unread": await ledger.unread(db, tenant_id)}
    await db.commit()
    return _ok(data)


# ── Periods (obligations) ────────────────────────────────────────────────────────────────────────────────────────────────

@router.get("/periods")
async def list_periods(db: DbSession, user: CurrentUser, tax_type: str | None = None, status: str | None = None, year: int | None = Query(None, ge=2000, le=2100)):
    tenant_id = _company(user, "tax_returns")
    await _setup(db, tenant_id)
    await operations.generate_periods(db, tenant_id)
    q = select(TaxPeriod).where(TaxPeriod.tenant_id == tenant_id)
    if tax_type:
        q = q.where(TaxPeriod.tax_type == tax_type)
    if year:
        q = q.where(TaxPeriod.start_date >= date(year, 1, 1), TaxPeriod.start_date <= date(year, 12, 31))
    items = [await operations.period_dict(db, p) for p in (await db.execute(q.order_by(TaxPeriod.start_date.desc(), TaxPeriod.tax_type))).scalars().all()]
    if status:
        items = [i for i in items if i["status"] == status or (status == "overdue" and (i["overdue"] or i["filing_overdue"]))]
    await db.commit()
    return _ok(items)


@router.post("/periods")
async def create_period(data: schemas.PeriodCreate, db: DbSession, user: CurrentUser):
    tenant_id = _company(user, "tax_returns", "create")
    p = await operations.create_period(db, tenant_id, user, data)
    await db.commit()
    await db.refresh(p)
    return _ok(await operations.period_dict(db, p), "Period added", 201)


@router.post("/periods/common")
async def create_common_periods(data: schemas.PeriodBulk, db: DbSession, user: CurrentUser):
    tenant_id = _company(user, "tax_returns", "create")
    result = await operations.create_common_periods(db, tenant_id, user, data)
    await db.commit()
    return _ok(result, f"{result['created']} periods added" + (f", {result['skipped']} already there" if result["skipped"] else ""), 201)


@router.patch("/periods/{period_id}")
async def update_period(period_id: uuid.UUID, data: schemas.PeriodUpdate, db: DbSession, user: CurrentUser):
    tenant_id = _company(user, "tax_returns", "update")
    p = await operations.update_period(db, tenant_id, user, period_id, data)
    await db.commit()
    await db.refresh(p)
    return _ok(await operations.period_dict(db, p), "Period saved")


@router.post("/periods/{period_id}/close")
async def close_period(period_id: uuid.UUID, db: DbSession, user: CurrentUser):
    tenant_id = _company(user, "tax_returns", "approve")
    p = await operations.close_period(db, tenant_id, user, period_id)
    await db.commit()
    await db.refresh(p)
    return _ok(await operations.period_dict(db, p), "Period closed")


# ── Payments ─────────────────────────────────────────────────────────────────────────────────────────────────────────────

@router.get("/payments")
async def list_payments(db: DbSession, user: CurrentUser, page: PageQuery, tax_type: str | None = None, status: str | None = None,
                        start: date | None = Query(None, alias="from"), end: date | None = Query(None, alias="to")):
    tenant_id = _company(user, "tax_payments")
    await _setup(db, tenant_id)
    cond = [TaxPaymentRecord.tenant_id == tenant_id]
    if tax_type:
        cond.append(TaxPaymentRecord.tax_type == tax_type)
    if status:
        cond.append(TaxPaymentRecord.status == status)
    if start:
        cond.append(TaxPaymentRecord.payment_date >= start)
    if end:
        cond.append(TaxPaymentRecord.payment_date <= end)
    total = (await db.execute(select(func.count()).select_from(TaxPaymentRecord).where(*cond))).scalar_one()
    rows = (await db.execute(select(TaxPaymentRecord).where(*cond).order_by(TaxPaymentRecord.payment_date.desc(), TaxPaymentRecord.created_at.desc())
                             .offset(page.offset).limit(page.limit))).scalars().all()
    items = [await operations.payment_dict(db, p) for p in rows]
    await db.commit()
    return paginated_response(items=encoded(items), total=total, page=page.page, page_size=page.page_size)


@router.post("/payments")
async def create_payment(data: schemas.PaymentCreate, db: DbSession, user: CurrentUser):
    tenant_id = _company(user, "tax_payments", "create")
    await rules.ensure_setup(db, tenant_id)
    p = await operations.create_payment(db, tenant_id, user, data)
    await ledger.sync(db, tenant_id)
    await db.commit()
    await db.refresh(p)
    return _ok(await operations.payment_dict(db, p), "Payment posted" if p.status == "posted" else "Payment recorded, waiting for approval", 201)


@router.post("/payments/{payment_id}/decision")
async def decide_payment(payment_id: uuid.UUID, data: schemas.Decision, db: DbSession, user: CurrentUser):
    tenant_id = _company(user, "tax_payments", "approve")
    p = await operations.decide_payment(db, tenant_id, user, payment_id, data.approve, data.note)
    await db.commit()
    await db.refresh(p)
    return _ok(await operations.payment_dict(db, p), "Payment approved and posted" if data.approve else "Payment rejected")


@router.post("/payments/{payment_id}/reverse")
async def reverse_payment(payment_id: uuid.UUID, data: schemas.Reason, db: DbSession, user: CurrentUser):
    tenant_id = _company(user, "tax_payments", "reverse")
    p = await operations.reverse_payment(db, tenant_id, user, payment_id, data.reason)
    await ledger.sync(db, tenant_id)
    await db.commit()
    await db.refresh(p)
    return _ok(await operations.payment_dict(db, p), "Payment reversed")


# ── Adjustments ──────────────────────────────────────────────────────────────────────────────────────────────────────────

def _adjustment_dict(a: TaxAdjustment) -> dict:
    return {"id": a.id, "reference": a.reference, "adjustment_type": a.adjustment_type, "tax_type": a.tax_type,
            "tax_type_label": TAX_TYPE_LABELS.get(a.tax_type, a.tax_type), "direction": a.direction, "period_id": a.period_id,
            "adjustment_date": a.adjustment_date, "taxable_amount": a.taxable_amount, "amount": a.amount, "contra_account_id": a.contra_account_id,
            "original_reference": a.original_reference, "branch_id": a.branch_id, "reason": a.reason, "evidence_url": a.evidence_url, "status": a.status,
            "journal_id": a.journal_id, "decision_note": a.decision_note, "created_by": a.created_by, "decided_by": a.decided_by, "decided_at": a.decided_at,
            "created_at": a.created_at}


@router.get("/adjustments")
async def list_adjustments(db: DbSession, user: CurrentUser, status: str | None = None):
    tenant_id = _company(user, "tax_adjustments")
    q = select(TaxAdjustment).where(TaxAdjustment.tenant_id == tenant_id)
    if status:
        q = q.where(TaxAdjustment.status == status)
    rows = (await db.execute(q.order_by(TaxAdjustment.created_at.desc()).limit(500))).scalars().all()
    return _ok([_adjustment_dict(a) for a in rows])


@router.post("/adjustments")
async def create_adjustment(data: schemas.AdjustmentCreate, db: DbSession, user: CurrentUser):
    tenant_id = _company(user, "tax_adjustments", "create")
    await rules.ensure_setup(db, tenant_id)
    a = await operations.create_adjustment(db, tenant_id, user, data)
    await ledger.sync(db, tenant_id)
    await db.commit()
    await db.refresh(a)
    return _ok(_adjustment_dict(a), "Adjustment posted" if a.status == "approved" else "Adjustment sent for approval", 201)


@router.post("/adjustments/{adjustment_id}/decision")
async def decide_adjustment(adjustment_id: uuid.UUID, data: schemas.Decision, db: DbSession, user: CurrentUser):
    tenant_id = _company(user, "tax_adjustments", "approve")
    a = await operations.decide_adjustment(db, tenant_id, user, adjustment_id, data.approve, data.note)
    await ledger.sync(db, tenant_id)
    await db.commit()
    await db.refresh(a)
    return _ok(_adjustment_dict(a), "Adjustment approved and posted" if data.approve else "Adjustment rejected")


# ── Returns ──────────────────────────────────────────────────────────────────────────────────────────────────────────────

RETURN_PERMISSION = {"under_review": "update", "draft": "update", "approved": "approve", "filed": "file", "paid": "file", "closed": "approve"}


@router.get("/returns")
async def list_returns(db: DbSession, user: CurrentUser, status: str | None = None):
    tenant_id = _company(user, "tax_returns")
    q = select(TaxReturn).where(TaxReturn.tenant_id == tenant_id)
    if status:
        q = q.where(TaxReturn.status == status)
    rows = (await db.execute(q.order_by(TaxReturn.created_at.desc()).limit(500))).scalars().all()
    return _ok([await operations.return_dict(db, r, with_lines=False) for r in rows])


@router.get("/returns/{return_id}")
async def get_return(return_id: uuid.UUID, db: DbSession, user: CurrentUser):
    tenant_id = _company(user, "tax_returns")
    r = await db.get(TaxReturn, return_id)
    if r is None or r.tenant_id != tenant_id:
        raise NotFoundError("Return not found")
    await ledger.sync(db, tenant_id)
    data = await operations.return_dict(db, r)
    await db.commit()
    return _ok(data)


@router.post("/periods/{period_id}/return")
async def prepare_return(period_id: uuid.UUID, db: DbSession, user: CurrentUser):
    tenant_id = _company(user, "tax_returns", "create")
    await ledger.sync_all(db, tenant_id)
    r = await operations.prepare_return(db, tenant_id, user, period_id)
    await db.commit()
    await db.refresh(r)
    return _ok(await operations.return_dict(db, r), "Return prepared from the ledger", 201)


@router.post("/returns/{return_id}/move")
async def move_return(return_id: uuid.UUID, data: schemas.ReturnMove, db: DbSession, user: CurrentUser):
    tenant_id = _company(user, "tax_returns", RETURN_PERMISSION[data.to])
    await ledger.sync_all(db, tenant_id)
    r = await operations.move_return(db, tenant_id, user, return_id, data.to, data)
    await db.commit()
    await db.refresh(r)
    return _ok(await operations.return_dict(db, r), f"Return {data.to.replace('_', ' ')}")


# ── Reconciliation ───────────────────────────────────────────────────────────────────────────────────────────────────────

@router.get("/reconciliations")
async def list_reconciliations(db: DbSession, user: CurrentUser):
    tenant_id = _company(user, "tax_reconciliation")
    rows = (await db.execute(select(TaxReconciliation).where(TaxReconciliation.tenant_id == tenant_id).order_by(TaxReconciliation.created_at.desc()).limit(100))).scalars().all()
    return _ok([reporting.reconciliation_dict(r) for r in rows])


@router.post("/reconciliations")
async def run_reconciliation(data: schemas.ReconcileIn, db: DbSession, user: CurrentUser):
    tenant_id = _company(user, "tax_reconciliation", "create")
    await rules.ensure_setup(db, tenant_id)
    run = await reporting.run_reconciliation(db, tenant_id, user, data.start, data.end)
    await db.commit()
    await db.refresh(run)
    return _ok(reporting.reconciliation_dict(run), "Reconciliation complete", 201)


@router.post("/reconciliations/{run_id}/resolve")
async def resolve_finding(run_id: uuid.UUID, data: schemas.ResolveIn, db: DbSession, user: CurrentUser):
    tenant_id = _company(user, "tax_reconciliation", "update")
    run = await reporting.resolve_finding(db, tenant_id, user, run_id, data.key, data.note)
    await db.commit()
    await db.refresh(run)
    return _ok(reporting.reconciliation_dict(run), "Difference resolved")


# ── Reports ──────────────────────────────────────────────────────────────────────────────────────────────────────────────

@router.get("/reports")
async def report_list(user: CurrentUser):
    allow(user, "tax_ledger")
    return _ok([{"key": k, "title": v} for k, v in reporting.REPORTS.items()])


@router.get("/reports/{kind}")
async def report(kind: str, db: DbSession, user: CurrentUser, start: date | None = Query(None, alias="from"), end: date | None = Query(None, alias="to")):
    tenant_id = allow(user, "tax_ledger")
    await _setup(db, tenant_id)
    s, e = _range(start, end)
    data = await reporting.report(db, tenant_id, kind, s, e, _branches(user))
    await db.commit()
    return _ok(data)


# ── Super Admin: jurisdictions and rule templates (no tenant data) ───────────────────────────────────────────────────────

def _template_dict(t: TaxRuleTemplate) -> dict:
    return {"id": t.id, "jurisdiction_id": t.jurisdiction_id, "tax_type": t.tax_type, "tax_type_label": TAX_TYPE_LABELS.get(t.tax_type, t.tax_type),
            "code": t.code, "name": t.name, "treatment": t.treatment, "method": t.method, "rate": t.rate, "brackets": t.brackets,
            "recoverable": t.recoverable, "effective_from": t.effective_from, "effective_to": t.effective_to, "status": t.status,
            "review_reference": t.review_reference, "source": t.source, "notes": t.notes, "updated_at": t.updated_at}


@admin_router.get("/jurisdictions")
async def admin_jurisdictions(db: DbSession):
    rows = (await db.execute(select(TaxJurisdiction).order_by(TaxJurisdiction.name))).scalars().all()
    counts = dict((await db.execute(select(TaxRuleTemplate.jurisdiction_id, func.count()).group_by(TaxRuleTemplate.jurisdiction_id))).all())
    pending = dict((await db.execute(select(TaxRuleTemplate.jurisdiction_id, func.count()).where(TaxRuleTemplate.status == "pending_review")
                                     .group_by(TaxRuleTemplate.jurisdiction_id))).all())
    businesses = await _businesses_by_country(db, rows)
    out = [{"id": j.id, "code": j.code, "name": j.name, "currency": j.currency, "authority": j.authority, "is_active": j.is_active,
            "notes": j.notes, "templates": counts.get(j.id, 0), "pending": pending.get(j.id, 0), "businesses": businesses.get(j.code, 0)} for j in rows]
    # Countries businesses use first (most first), then the rest by name: what to review first is at the top.
    return _ok(sorted(out, key=lambda r: (-r["businesses"], r["name"])))


async def _businesses_by_country(db, jurisdictions) -> dict[str, int]:
    """Live: each active business's tax country, its tax profile when it has one, else what its currency and country point to
    (the same rule Tax Management uses when it is set up or the currency changes)."""
    from collections import Counter

    from app.modules.tenants.models.tenant import Tenant
    tenants = (await db.execute(select(Tenant.id, Tenant.currency, Tenant.country, TaxProfile.jurisdiction_code)
                                .outerjoin(TaxProfile, TaxProfile.tenant_id == Tenant.id)
                                .where(Tenant.archived_at.is_(None)))).all()
    active = [j for j in jurisdictions if j.is_active]
    by_name = {j.name.lower(): j.code for j in active} | {j.code.lower(): j.code for j in active}
    by_currency = Counter(j.currency for j in active)
    single = {j.currency: j.code for j in active if by_currency[j.currency] == 1}
    tally: Counter[str] = Counter()
    for _, currency, country, code in tenants:
        code = code or by_name.get((country or "").strip().lower()) or single.get((currency or "").upper()) or "RW"
        tally[code] += 1
    return dict(tally)


@admin_router.post("/jurisdictions")
async def admin_create_jurisdiction(data: schemas.JurisdictionIn, db: DbSession, user=Depends(get_current_active_superuser)):
    if (await db.execute(select(TaxJurisdiction.id).where(TaxJurisdiction.code == data.code.upper()))).first():
        raise ConflictError("That jurisdiction already exists")
    j = TaxJurisdiction(**{**data.model_dump(), "code": data.code.upper(), "currency": data.currency.upper()})
    db.add(j)
    await db.flush()
    await record_audit(db, tenant_id=None, actor_user_id=user.id, actor_name=user.full_name, action="tax.jurisdiction.create", entity_type="tax_jurisdiction",
                       entity_id=str(j.id), summary=f"Added tax jurisdiction {j.code}")
    await db.commit()
    return _ok({"id": j.id}, "Jurisdiction added", 201)


@admin_router.patch("/jurisdictions/{jurisdiction_id}")
async def admin_update_jurisdiction(jurisdiction_id: uuid.UUID, data: schemas.JurisdictionIn, db: DbSession, user=Depends(get_current_active_superuser)):
    j = await db.get(TaxJurisdiction, jurisdiction_id)
    if j is None:
        raise NotFoundError("Jurisdiction not found")
    for k, v in data.model_dump().items():
        if k != "code":
            setattr(j, k, v.upper() if k == "currency" else v)
    await record_audit(db, tenant_id=None, actor_user_id=user.id, actor_name=user.full_name, action="tax.jurisdiction.update", entity_type="tax_jurisdiction",
                       entity_id=str(j.id), summary=f"Updated tax jurisdiction {j.code}")
    await db.commit()
    return _ok({"id": j.id}, "Jurisdiction saved")


@admin_router.get("/templates")
async def admin_templates(db: DbSession, jurisdiction_id: uuid.UUID | None = None):
    q = select(TaxRuleTemplate)
    if jurisdiction_id:
        q = q.where(TaxRuleTemplate.jurisdiction_id == jurisdiction_id)
    rows = (await db.execute(q.order_by(TaxRuleTemplate.tax_type, TaxRuleTemplate.code, TaxRuleTemplate.effective_from))).scalars().all()
    return _ok([_template_dict(t) for t in rows])


def _check_template(data: schemas.TemplateIn) -> None:
    rules._check_rule(data.method, data.rate, data.brackets)
    if data.effective_to and data.effective_to < data.effective_from:
        raise ValidationError("The end date is before the start date")
    if data.status == "approved" and len(data.review_reference or "") < 5:
        raise ValidationError("Say who reviewed this template against the law before marking it reviewed")


@admin_router.post("/templates")
async def admin_create_template(data: schemas.TemplateIn, db: DbSession, user=Depends(get_current_active_superuser)):
    _check_template(data)
    if await db.get(TaxJurisdiction, data.jurisdiction_id) is None:
        raise NotFoundError("Jurisdiction not found")
    t = TaxRuleTemplate(**{**data.model_dump(), "code": data.code.upper()})
    db.add(t)
    await db.flush()
    await record_audit(db, tenant_id=None, actor_user_id=user.id, actor_name=user.full_name, action="tax.template.create", entity_type="tax_rule_template",
                       entity_id=str(t.id), summary=f"Added tax template {t.code} from {t.effective_from}", changes=encoded(data.model_dump()))
    await db.commit()
    await db.refresh(t)
    return _ok(_template_dict(t), "Template added", 201)


@admin_router.patch("/templates/{template_id}")
async def admin_update_template(template_id: uuid.UUID, data: schemas.TemplateIn, db: DbSession, user=Depends(get_current_active_superuser)):
    """Templates only seed new copies: a business's own codes and approved versions are never changed from here."""
    t = await db.get(TaxRuleTemplate, template_id)
    if t is None:
        raise NotFoundError("Template not found")
    _check_template(data)
    for k, v in data.model_dump().items():
        setattr(t, k, v.upper() if k == "code" else v)
    await record_audit(db, tenant_id=None, actor_user_id=user.id, actor_name=user.full_name, action="tax.template.update", entity_type="tax_rule_template",
                       entity_id=str(t.id), summary=f"Updated tax template {t.code}", changes=encoded(data.model_dump()))
    await db.commit()
    await db.refresh(t)
    return _ok(_template_dict(t), "Template saved")
