"""Tax Management: VAT unchanged, rule versions and approval, the tax ledger against the general ledger, expenses, payroll,
obligations, payments, adjustments, returns, reconciliation, permissions and the read-only legacy screen."""
import uuid
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import func, select

from app.main import app
from app.modules.accounting.models.account import Account
from app.modules.accounting.models.transaction import Transaction
from app.modules.accounting.models.transaction_line import TransactionLine
from app.modules.tax import engine, ledger, rules
from app.modules.tax.models import TaxLedgerEntry, TaxPeriod, TaxRuleVersion
from tests.test_pos_checkout_access import _client, _till

API = "/api/v1/tenants"
TODAY = datetime.now(UTC).date()


def _sale(product, qty=10, price=1180):
    return {"status": "Completed", "client_order_id": uuid.uuid4().hex, "payment_method": "cash", "amount_paid": qty * price,
            "items": [{"product_id": str(product.id), "product_name": "Thing", "unit_price": price, "quantity": qty}]}


async def _balance(db, tenant_id, code):
    rows = (await db.execute(select(TransactionLine.type, func.sum(TransactionLine.amount)).join(Account, Account.id == TransactionLine.account_id)
                             .join(Transaction, Transaction.id == TransactionLine.transaction_id)
                             .where(Account.tenant_id == tenant_id, Account.code == code, Transaction.status == "Posted").group_by(TransactionLine.type))).all()
    d = dict(rows)
    return Decimal(str(d.get("credit") or 0)) - Decimal(str(d.get("debit") or 0))


# ── Engine ───────────────────────────────────────────────────────────────────────────────────────────────────────────────

def test_progressive_bands_tax_only_the_part_inside_each_band():
    bands = [{"upto": "60000", "rate": "0"}, {"upto": "100000", "rate": "10"}, {"upto": "200000", "rate": "20"}, {"upto": None, "rate": "30"}]
    assert engine.progressive(Decimal(50000), bands) == Decimal("0.00")
    assert engine.progressive(Decimal(250000), bands) == Decimal("39000.00")  # 4000 + 20000 + 15000


def test_inclusive_and_compound_rules():
    vat = engine.Rule(code="V", method="percentage", rate=Decimal(18))
    inc = engine.apply_rules(Decimal(1180), [vat], mode="inclusive")
    assert Decimal(str(inc["base"])) == Decimal("1000.00") and Decimal(str(inc["tax"])) == Decimal("180.00")
    excise = engine.Rule(code="E", method="percentage", rate=Decimal(10))
    both = engine.apply_rules(Decimal(1000), [excise, engine.Rule(code="V", method="percentage", rate=Decimal(18), compound=True)], mode="exclusive")
    assert Decimal(str(both["tax"])) == Decimal("298.00")  # 100 excise + 18% of 1100


# ── VAT stays exactly as before, and the ledger equals the general ledger ───────────────────────────────────────────────

@pytest.mark.db
async def test_sales_vat_is_unchanged_and_the_ledger_matches_the_general_ledger(db, monkeypatch):
    tenant, branch, product, _, owner = await _till(db, monkeypatch)
    try:
        async with _client(owner, tenant, branch) as c:
            before = await c.post(f"{API}/sales/orders", json=_sale(product))  # before Tax Management was opened
            assert Decimal(str(before.json()["data"]["tax"])) == Decimal("1800.00")
            assert (await c.get(f"{API}/tax/codes")).status_code == 200
            made = await c.post(f"{API}/sales/orders", json=_sale(product))
            assert made.status_code == 201, made.text
            assert Decimal(str(made.json()["data"]["tax"])) == Decimal("1800.00")  # 18% inclusive, as before Tax Management
            overview = await c.get(f"{API}/tax/overview")
            assert overview.status_code == 200, overview.text
        from app.modules.sales.models.order_item import OrderItem
        item = (await db.execute(select(OrderItem).where(OrderItem.order_id == uuid.UUID(made.json()["data"]["id"])))).scalar_one()
        assert item.tax_rule_version_id is not None  # priced with the carried-over approved VAT version
        entries = (await db.execute(select(TaxLedgerEntry).where(TaxLedgerEntry.tenant_id == tenant.id))).scalars().all()
        assert sum(e.tax_amount for e in entries) == Decimal("3600.00") == await _balance(db, tenant.id, "2100")
        assert all(Decimal(r["difference"]) == 0 for r in await ledger.verify(db, tenant.id))
        # reading again writes nothing twice
        assert await ledger.sync_all(db, tenant.id) == 0
    finally:
        app.dependency_overrides.clear()


# ── Rules ────────────────────────────────────────────────────────────────────────────────────────────────────────────────

@pytest.mark.db
async def test_statutory_rules_need_review_and_approved_versions_are_never_edited(db, monkeypatch):
    tenant, branch, _, _, owner = await _till(db, monkeypatch)
    try:
        async with _client(owner, tenant, branch) as c:
            made = await c.post(f"{API}/tax/codes", json={"tax_type": "withholding", "code": "wht-x", "name": "WHT test", "rate": "15",
                                                          "effective_from": "2026-01-01"})
            assert made.status_code == 201, made.text
            codes = (await c.get(f"{API}/tax/codes")).json()["data"]
            code = next(x for x in codes if x["code"] == "WHT-X")
            v = code["versions"][0]
            assert v["status"] == "pending_review" and code["current"] is None
            refused = await c.post(f"{API}/tax/versions/{v['id']}/approve", json={})
            assert refused.status_code == 422 and "reviewed" in refused.text
            ok = await c.post(f"{API}/tax/versions/{v['id']}/approve", json={"review_reference": "J. Doe CPA, 2026-01-05"})
            assert ok.status_code == 200, ok.text
            edit = await c.patch(f"{API}/tax/versions/{v['id']}", json={"rate": "10"})
            assert edit.status_code == 409
            nxt = await c.post(f"{API}/tax/codes/{code['id']}/versions", json={"rate": "12", "effective_from": "2026-07-01"})
            assert nxt.status_code == 201
            await c.post(f"{API}/tax/versions/{nxt.json()['data']['id']}/approve", json={"review_reference": "J. Doe CPA, 2026-06-20"})
        first = await db.get(TaxRuleVersion, uuid.UUID(v["id"]))
        assert first.effective_to == date(2026, 6, 30)  # closed the day before the new rate
        assert (await rules.version_for(db, tenant.id, "WHT-X", date(2026, 3, 1))).rate == Decimal(15)
        assert (await rules.version_for(db, tenant.id, "WHT-X", date(2026, 8, 1))).rate == Decimal(12)
    finally:
        app.dependency_overrides.clear()


# ── Expenses and payroll ─────────────────────────────────────────────────────────────────────────────────────────────────

@pytest.mark.db
async def test_expense_vat_is_claimed_and_pending_withholding_is_refused(db, monkeypatch):
    tenant, branch, _, _, owner = await _till(db, monkeypatch)
    try:
        async with _client(owner, tenant, branch) as c:
            await c.get(f"{API}/tax/codes")  # setup
            refused = await c.post(f"{API}/accounting/expenses", json={"title": "Consulting", "amount": "1180", "expense_date": TODAY.isoformat(),
                                                                       "withholding_code": "WHT-NONE"})
            assert refused.status_code in (404, 422)
            made = await c.post(f"{API}/accounting/expenses", json={"title": "Stationery", "amount": "1180", "expense_date": TODAY.isoformat(),
                                                                    "tax_code": "VAT-S", "supplier_invoice_number": "INV-1"})
            assert made.status_code in (200, 201), made.text
            exp = made.json()["data"]
            assert Decimal(str(exp["tax_amount"])) == Decimal("180.00") and exp["vat_recoverable"] is True
            approved = await c.post(f"{API}/accounting/expenses/{exp['id']}/approve")
            assert approved.status_code == 200, approved.text
        assert await _balance(db, tenant.id, "1150") == Decimal("-180.00")  # input VAT debited
        await ledger.sync_all(db, tenant.id)
        rows = (await db.execute(select(TaxLedgerEntry).where(TaxLedgerEntry.tenant_id == tenant.id, TaxLedgerEntry.direction == "input"))).scalars().all()
        assert sum(r.tax_amount for r in rows) == Decimal("180.00")
        assert all(Decimal(r["difference"]) == 0 for r in await ledger.verify(db, tenant.id))
    finally:
        app.dependency_overrides.clear()


@pytest.mark.db
async def test_payroll_adds_no_paye_until_a_reviewed_rule_is_approved(db, monkeypatch):
    from types import SimpleNamespace

    from app.modules.tax.integration import price_payroll
    tenant, *_ = await _till(db, monkeypatch)
    await rules.ensure_setup(db, tenant.id)
    entry = SimpleNamespace(gross_pay=Decimal(300000), base_salary=Decimal(300000), bonus=Decimal(0), allowances=Decimal(0), other_deductions=Decimal(1000),
                            deductions=Decimal(1000), net_pay=Decimal(299000), period=TODAY.strftime("%Y-%m"), paye=Decimal(0),
                            rssb_employee=Decimal(0), rssb_employer=Decimal(0), paye_code=None, paye_rule_version_id=None,
                            rssb_rule_version_ids=None, statutory_status=None)
    await price_payroll(db, tenant.id, entry)
    assert entry.statutory_status == "not_configured" and entry.paye == 0 and entry.net_pay == Decimal(299000)


# ── Obligations, payments, returns, adjustments, reconciliation ─────────────────────────────────────────────────────────

@pytest.mark.db
async def test_full_vat_cycle_payment_return_close(db, monkeypatch):
    tenant, branch, product, _, owner = await _till(db, monkeypatch)
    bank = (await db.execute(select(Account).where(Account.tenant_id == tenant.id, Account.code == "1010"))).scalar_one()
    last_month_end = TODAY.replace(day=1) - timedelta(days=1)
    start = last_month_end.replace(day=1)
    try:
        async with _client(owner, tenant, branch) as c:
            sale = _sale(product)
            sale["ordered_at"] = datetime(start.year, start.month, 10, 12, tzinfo=UTC).isoformat()
            assert (await c.post(f"{API}/sales/orders", json=sale)).status_code == 201
            reg = await c.post(f"{API}/tax/registrations", json={"tax_type": "vat", "registration_number": "100200300", "effective_from": "2020-01-01",
                                                                 "filing_frequency": "monthly", "filing_due_days": 15, "payment_due_days": 15})
            assert reg.status_code == 201, reg.text
            periods = (await c.get(f"{API}/tax/periods", params={"tax_type": "vat"})).json()["data"]
            period = next(p for p in periods if p["start_date"] == start.isoformat())
            assert Decimal(period["amount_due"]) == Decimal("1800.00") and period["status"] == "open"
            # cannot close: no return, money owed
            assert (await c.post(f"{API}/tax/periods/{period['id']}/close")).status_code == 422
            ret = await c.post(f"{API}/tax/periods/{period['id']}/return")
            assert ret.status_code == 201, ret.text
            rid = ret.json()["data"]["id"]
            lines = {line["box"]: Decimal(line["amount"]) for line in ret.json()["data"]["lines"]}
            assert lines["output_vat"] == Decimal("1800.00") and lines["net"] == Decimal("1800.00")
            for step in ("under_review", "approved"):
                moved = await c.post(f"{API}/tax/returns/{rid}/move", json={"to": step})
                assert moved.status_code == 200, moved.text
            assert (await c.post(f"{API}/tax/returns/{rid}/move", json={"to": "filed"})).status_code == 422  # needs the authority's reference
            assert (await c.post(f"{API}/tax/returns/{rid}/move", json={"to": "filed", "submission_reference": "RRA-12345"})).status_code == 200
            assert (await c.post(f"{API}/tax/returns/{rid}/move", json={"to": "paid"})).status_code == 422  # nothing paid yet
            # partial payment, then the rest; the same client reference never posts twice
            ref = uuid.uuid4().hex
            body = {"client_reference": ref, "tax_type": "vat", "amount": "1000", "payment_date": TODAY.isoformat(), "payment_method": "bank_transfer",
                    "account_id": str(bank.id), "allocations": [{"period_id": period["id"], "amount": "1000"}]}
            first = await c.post(f"{API}/tax/payments", json=body)
            assert first.status_code == 201 and first.json()["data"]["status"] == "posted", first.text
            again = await c.post(f"{API}/tax/payments", json=body)
            assert again.json()["data"]["id"] == first.json()["data"]["id"]
            p = next(x for x in (await c.get(f"{API}/tax/periods")).json()["data"] if x["id"] == period["id"])
            assert p["status"] == "partially_paid" and Decimal(p["outstanding"]) == Decimal("800.00")
            rest = await c.post(f"{API}/tax/payments", json={**body, "client_reference": uuid.uuid4().hex, "amount": "800",
                                                             "allocations": [{"period_id": period["id"], "amount": "800"}]})
            assert rest.status_code == 201
            assert (await c.post(f"{API}/tax/returns/{rid}/move", json={"to": "paid"})).status_code == 200
            closed = await c.post(f"{API}/tax/periods/{period['id']}/close")
            assert closed.status_code == 200 and closed.json()["data"]["status"] == "closed", closed.text
            # a reversal puts the liability back and keeps both journals
            rev = await c.post(f"{API}/tax/payments/{rest.json()['data']['id']}/reverse", json={"reason": "Bank rejected the transfer"})
            assert rev.status_code == 200 and rev.json()["data"]["status"] == "reversed"
        assert await _balance(db, tenant.id, "2100") == Decimal("800.00")  # 1800 owed − 1000 paid
        assert all(Decimal(r["difference"]) == 0 for r in await ledger.verify(db, tenant.id))  # payments are not tax events
    finally:
        app.dependency_overrides.clear()


@pytest.mark.db
async def test_adjustment_needs_a_second_person_and_posts_its_own_journal(db, monkeypatch):
    from app.modules.tenants.models.user import User
    tenant, branch, _, _, owner = await _till(db, monkeypatch)
    clerk = User(tenant_id=tenant.id, full_name="Clerk", email=f"{uuid.uuid4().hex}@example.test", hashed_password="x", is_active=True,
                 is_superuser=False, role="accountant")
    db.add(clerk)
    await db.flush()
    from app.modules.tenants.models.user import User as U
    perms = property(lambda self: {"tax_adjustments:read", "tax_adjustments:create", "tax_ledger:read"})
    monkeypatch.setattr(U, "permissions_names", perms, raising=False)
    monkeypatch.setattr(U, "role_permissions_names", perms, raising=False)
    expense_acc = (await db.execute(select(Account).where(Account.tenant_id == tenant.id, Account.code == "5650"))).scalar_one_or_none()
    try:
        async with _client(owner, tenant, branch) as c:
            await c.get(f"{API}/tax/codes")
            accounts = (await c.get(f"{API}/tax/accounts")).json()["data"]
            assert any(a["purpose"] == "output_vat" for a in accounts)
        contra = expense_acc or (await db.execute(select(Account).where(Account.tenant_id == tenant.id, Account.code == "1000"))).scalar_one()
        async with _client(clerk, tenant, branch) as c:
            made = await c.post(f"{API}/tax/adjustments", json={"adjustment_type": "correction", "tax_type": "vat", "direction": "output",
                                                                "adjustment_date": TODAY.isoformat(), "amount": "50", "contra_account_id": str(contra.id),
                                                                "reason": "VAT under-declared on invoice 42"})
            assert made.status_code == 201 and made.json()["data"]["status"] == "pending", made.text
            aid = made.json()["data"]["id"]
            assert (await c.post(f"{API}/tax/adjustments/{aid}/decision", json={"approve": True})).status_code == 403
        async with _client(owner, tenant, branch) as c:
            ok = await c.post(f"{API}/tax/adjustments/{aid}/decision", json={"approve": True})
            assert ok.status_code == 200 and ok.json()["data"]["status"] == "approved", ok.text
            run = await c.post(f"{API}/tax/reconciliations", json={"start": TODAY.replace(day=1).isoformat(), "end": TODAY.isoformat()})
            assert run.status_code == 201 and run.json()["data"]["summary"]["critical"] == 0, run.text
        entries = (await db.execute(select(TaxLedgerEntry).where(TaxLedgerEntry.tenant_id == tenant.id, TaxLedgerEntry.event_type == "adjustment"))).scalars().all()
        assert [e.tax_amount for e in entries] == [Decimal("50.00")]
        assert await _balance(db, tenant.id, "2100") == Decimal("50.00")
    finally:
        app.dependency_overrides.clear()


@pytest.mark.db
async def test_postings_respect_the_accounting_period_lock(db, monkeypatch):
    from app.modules.accounting.models.workspace import AccountingPreference
    tenant, branch, _, _, owner = await _till(db, monkeypatch)
    db.add(AccountingPreference(tenant_id=tenant.id, locked_through=TODAY - timedelta(days=1)))
    await db.flush()
    bank = (await db.execute(select(Account).where(Account.tenant_id == tenant.id, Account.code == "1010"))).scalar_one()
    try:
        async with _client(owner, tenant, branch) as c:
            refused = await c.post(f"{API}/tax/payments", json={"client_reference": uuid.uuid4().hex, "tax_type": "vat", "amount": "10",
                                                                "payment_date": (TODAY - timedelta(days=3)).isoformat(), "payment_method": "bank_transfer",
                                                                "account_id": str(bank.id)})
            assert refused.status_code in (409, 422) and "closed" in refused.text.lower()
    finally:
        app.dependency_overrides.clear()


# ── Access ───────────────────────────────────────────────────────────────────────────────────────────────────────────────

@pytest.mark.db
async def test_permissions_and_branch_limits_are_enforced_by_the_server(db, monkeypatch):
    tenant, branch, _, cashier, _owner = await _till(db, monkeypatch)
    try:
        async with _client(cashier, tenant, branch) as c:
            assert (await c.get(f"{API}/tax/overview")).status_code == 403
            assert (await c.get(f"{API}/tax/periods")).status_code == 403
        from app.modules.tenants.models.user import User
        monkeypatch.setattr(User, "permissions_names", property(lambda self: {"tax_ledger:read", "tax_returns:read"}), raising=False)
        async with _client(cashier, tenant, branch) as c:
            assert (await c.get(f"{API}/tax/ledger")).status_code == 200  # own branch lines
            assert (await c.get(f"{API}/tax/periods")).status_code == 403  # company obligations need a business-wide account
    finally:
        app.dependency_overrides.clear()


@pytest.mark.db
async def test_the_old_tax_screen_is_read_only(db, monkeypatch):
    tenant, branch, _, _, owner = await _till(db, monkeypatch)
    try:
        async with _client(owner, tenant, branch) as c:
            gone = await c.post(f"{API}/accounting/tax/payments", json={"payment_reference": "X", "tax_type": "vat", "period": "2026-01", "amount": 1,
                                                                        "payment_date": "2026-01-01", "payment_method": "cash"})
            assert gone.status_code == 410
            assert (await c.get(f"{API}/accounting/tax/payments")).status_code == 200
    finally:
        app.dependency_overrides.clear()


@pytest.mark.db
async def test_setup_is_idempotent_and_obligations_are_not_duplicated(db, monkeypatch):
    from app.modules.tax import operations
    tenant, *_ = await _till(db, monkeypatch)
    await rules.ensure_setup(db, tenant.id)
    await rules.ensure_setup(db, tenant.id)
    from app.modules.tax.models import TaxCode, TaxRegistration
    assert (await db.execute(select(func.count()).select_from(TaxCode).where(TaxCode.tenant_id == tenant.id, TaxCode.tax_type == "vat"))).scalar_one() == 4
    db.add(TaxRegistration(tenant_id=tenant.id, tax_type="vat", status="active", effective_from=date(2026, 1, 1), filing_frequency="quarterly"))
    await db.flush()
    n = await operations.generate_periods(db, tenant.id)
    assert n >= 1 and await operations.generate_periods(db, tenant.id) == 0
    assert (await db.execute(select(func.count()).select_from(TaxPeriod).where(TaxPeriod.tenant_id == tenant.id))).scalar_one() == n


@pytest.mark.db
async def test_common_periods_fill_a_year_once_and_take_due_days_from_the_registration(db, monkeypatch):
    tenant, branch, _, cashier, owner = await _till(db, monkeypatch)
    try:
        async with _client(owner, tenant, branch) as c:
            reg = await c.post(f"{API}/tax/registrations", json={"tax_type": "paye", "effective_from": "2030-01-01", "filing_due_days": 15})
            assert reg.status_code == 201, reg.text
            body = {"tax_types": ["paye", "rssb_employee", "rssb_employer"], "frequency": "monthly", "year": 2031}
            first = await c.post(f"{API}/tax/periods/common", json=body)
            assert first.status_code == 201, first.text
            assert first.json()["data"] == {"created": 36, "skipped": 0}
            assert (await c.post(f"{API}/tax/periods/common", json=body)).json()["data"] == {"created": 0, "skipped": 36}  # idempotent
            # A quarter over months already there is skipped, not doubled.
            quarterly = await c.post(f"{API}/tax/periods/common", json={"tax_types": ["paye"], "frequency": "quarterly", "year": 2031})
            assert quarterly.json()["data"] == {"created": 0, "skipped": 4}
            periods = (await c.get(f"{API}/tax/periods", params={"tax_type": "paye", "year": 2031})).json()["data"]
            jan = next(p for p in periods if p["start_date"] == "2031-01-01")
            assert jan["filing_due"] == "2031-02-15" and jan["payment_due"] is None  # from the registration; nothing invented
            rssb = (await c.get(f"{API}/tax/periods", params={"tax_type": "rssb_employee", "year": 2031})).json()["data"]
            assert all(p["filing_due"] is None for p in rssb)
        async with _client(cashier, tenant, branch) as c:
            assert (await c.post(f"{API}/tax/periods/common", json=body)).status_code == 403
    finally:
        app.dependency_overrides.clear()


@pytest.mark.db
async def test_switched_off_tax_management_stays_readable_but_takes_no_changes(db, monkeypatch):
    tenant, branch, _, _, owner = await _till(db, monkeypatch)
    tenant.module_activation = {**(tenant.module_activation or {}), "tax": False}
    await db.flush()
    try:
        async with _client(owner, tenant, branch) as c:
            assert (await c.get(f"{API}/tax/periods")).status_code == 200  # history is never locked away
            refused = await c.post(f"{API}/tax/periods/common", json={"tax_types": ["vat"], "frequency": "monthly", "year": 2032})
            assert refused.status_code == 403
            tenant.module_activation = {**tenant.module_activation, "tax": True}
            await db.flush()
            assert (await c.post(f"{API}/tax/periods/common", json={"tax_types": ["vat"], "frequency": "monthly", "year": 2032})).status_code == 201
    finally:
        app.dependency_overrides.clear()


@pytest.mark.db
async def test_tax_country_follows_the_business_currency_and_country(db, monkeypatch):
    """Dynamic: a new base currency used by one country moves the tax country and adds its statutory codes pending review;
    a shared currency decides nothing until the business's country says which; codes already there are kept."""
    from app.modules.tax.models import TaxCode, TaxJurisdiction, TaxProfile, TaxRuleTemplate
    from app.modules.tenants.schemas.tenant import TenantUpdate
    from app.modules.tenants.service.tenant import update_tenant
    tenant, *_ = await _till(db, monkeypatch)
    one = TaxJurisdiction(code="ZQ", name="Testland", currency="ZQQ", authority="Testland Revenue")
    a = TaxJurisdiction(code="ZA1", name="Shareland A", currency="ZQR")
    b = TaxJurisdiction(code="ZB1", name="Shareland B", currency="ZQR")
    db.add_all([one, a, b])
    await db.flush()
    db.add(TaxRuleTemplate(jurisdiction_id=one.id, tax_type="withholding", code="ZQ-WHT", name="Testland withholding", method="percentage",
                           rate=Decimal("12"), effective_from=date(2020, 1, 1), status="pending_review"))
    await db.flush()
    profile = await rules.ensure_setup(db, tenant.id)
    before = (await db.execute(select(func.count()).select_from(TaxCode).where(TaxCode.tenant_id == tenant.id))).scalar_one()

    tenant.currency = "ZQQ"  # what change_base_currency stores
    assert await rules.follow_business(db, tenant) == "ZQ"
    assert profile.jurisdiction_code == "ZQ"
    added = (await db.execute(select(TaxCode).where(TaxCode.tenant_id == tenant.id, TaxCode.code == "ZQ-WHT"))).scalar_one()
    versions = (await db.execute(select(TaxRuleVersion).where(TaxRuleVersion.tax_code_id == added.id))).scalars().all()
    assert [v.status for v in versions] == ["pending_review"]  # calculates nothing until approved
    assert (await db.execute(select(func.count()).select_from(TaxCode).where(TaxCode.tenant_id == tenant.id))).scalar_one() == before + 1
    assert await rules.follow_business(db, tenant) is None  # idempotent

    tenant.currency = "ZQR"  # shared by two countries: no guess
    assert await rules.follow_business(db, tenant) is None and profile.jurisdiction_code == "ZQ"
    await db.commit()

    # The business's country decides (through the same update the dashboard and Super Admin use).
    await update_tenant(db, tenant.id, TenantUpdate(country="Shareland B"))
    refreshed = (await db.execute(select(TaxProfile).where(TaxProfile.tenant_id == tenant.id).execution_options(populate_existing=True))).scalar_one()
    assert refreshed.jurisdiction_code == "ZB1"
