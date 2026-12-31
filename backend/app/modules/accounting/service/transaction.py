import uuid
from datetime import UTC, date, datetime
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.branches import branch_allowed
from app.core.currency import ZERO, to_decimal
from app.core.exceptions import ConflictError, NotFoundError, ValidationError
from app.modules.accounting.models.account import Account
from app.modules.accounting.models.transaction import Transaction
from app.modules.accounting.models.transaction_line import TransactionLine
from app.modules.accounting.repository import AccountRepository, TransactionRepository
from app.modules.accounting.schemas import TransactionCreate, TransactionRead, TransactionUpdate
from app.modules.accounting.service.account import DEFAULT_ACCOUNTS
from app.modules.audit.service import record_audit


async def list_transactions(db: AsyncSession, tenant_id: uuid.UUID, type: str | None = None, status: str | None = None, offset: int = 0, limit: int = 50, branch_id: uuid.UUID | None = None) -> list[TransactionRead]:
    items = await TransactionRepository(db).list_for_tenant(tenant_id, type, status, offset, min(limit, 100), branch_id)
    return [TransactionRead.model_validate(i) for i in items]


async def count_transactions(db: AsyncSession, tenant_id: uuid.UUID, type: str | None = None, status: str | None = None, branch_id: uuid.UUID | None = None) -> int:
    return await TransactionRepository(db).count_for_tenant(tenant_id, type, status, branch_id)


async def get_transaction(db: AsyncSession, tenant_id: uuid.UUID, id: uuid.UUID) -> TransactionRead:
    obj = await TransactionRepository(db).get_by_id_for_tenant(tenant_id, id)
    if obj is None:
        raise NotFoundError("Transaction not found")
    return TransactionRead.model_validate(obj)


async def create_transaction(db: AsyncSession, tenant_id: uuid.UUID, user_id: uuid.UUID, data: TransactionCreate) -> TransactionRead:

    from app.modules.accounting.repository.reporting import ReportingRepository
    from app.modules.accounting.service.workspace import allow, resolve_branch
    from app.modules.tenants.models import User
    actor = await db.get(User, user_id)
    if actor is not None:
        if actor.tenant_id != tenant_id:
            raise ValidationError("Journal actor does not belong to this business")
        allow(actor, "journal_entries", "create")
        data.branch_id = await resolve_branch(db, actor, data.branch_id)
    if data.type not in {"manual", "adjustment"} or any((data.order_id, data.return_id, data.purchase_id)):
        raise ValidationError("Source journals are created by their sales/purchase workflows; manual journals cannot attach source documents")
    await ReportingRepository(db).lock_tenant(tenant_id)
    ids = {line.account_id for line in data.lines}
    accounts = await AccountRepository(db).get_many(tenant_id, ids=ids, active=True)
    if len(accounts) != len(ids):
        raise ValidationError("Every journal account must be active and belong to this business")
    if len(data.lines) < 2:
        raise ValidationError("A transaction must have at least 2 lines")
    total_debits = sum(l.amount for l in data.lines if l.type == "debit")
    total_credits = sum(l.amount for l in data.lines if l.type == "credit")
    if round(total_debits, 2) != round(total_credits, 2):
        raise ValidationError(f"Debits ({total_debits}) must equal credits ({total_credits})")

    repo = TransactionRepository(db)
    existing = await repo.by_client_reference(tenant_id, data.client_reference) if data.client_reference else None
    if existing is not None:
        existing_lines = sorted((str(l.account_id), l.type, Decimal(l.amount)) for l in existing.lines)
        new_lines = sorted((str(l.account_id), l.type, l.amount) for l in data.lines)
        if existing_lines != new_lines or existing.transaction_date.isoformat() != data.transaction_date or existing.description != data.description or existing.branch_id != data.branch_id:
            raise ConflictError("Journal reference was already used with different details")
        return TransactionRead.model_validate(existing)
    reference = await repo.next_reference(tenant_id)
    txn = Transaction(
        client_reference=data.client_reference,
        tenant_id=tenant_id,
        currency_code=await _ledger_currency(db, tenant_id),
        reference=reference,
        type=data.type,
        branch_id=data.branch_id,
        status="Draft",
        transaction_date=date.fromisoformat(data.transaction_date),
        description=data.description,
        order_id=data.order_id,
        return_id=data.return_id,
        purchase_id=data.purchase_id,
        created_by=user_id,
    )
    txn = await repo.save(txn)
    for line_data in data.lines:
        line = TransactionLine(
            transaction_id=txn.id,
            account_id=line_data.account_id,
            type=line_data.type,
            amount=line_data.amount,
            description=line_data.description,
        )
        db.add(line)
    await record_audit(
        db,
        tenant_id=tenant_id,
        actor_user_id=user_id,
        action="transaction.create",
        entity_type="transaction",
        entity_id=str(txn.id),
        summary=f"Created {data.type} transaction {reference} ({len(data.lines)} lines)",
        changes={"type": data.type, "reference": reference, "lines": len(data.lines), "transaction_date": data.transaction_date},
    )
    await db.commit()
    obj = await repo.get_by_id_for_tenant(tenant_id, txn.id)
    return TransactionRead.model_validate(obj)


async def update_transaction(db: AsyncSession, tenant_id: uuid.UUID, id: uuid.UUID, data: TransactionUpdate, actor=None) -> TransactionRead:
    repo = TransactionRepository(db)
    obj = await repo.locked(tenant_id, id)
    if obj is None:
        raise NotFoundError("Transaction not found")
    if actor is not None:
        from app.core.exceptions import ForbiddenError
        from app.modules.accounting.service.workspace import allow
        allow(actor, "journal_entries", "update")
        if not branch_allowed(actor, obj.branch_id):
            raise ForbiddenError("Journal is outside the assigned branch")
    if obj.status != "Draft":
        raise ValidationError("Posted journals are immutable; use the authorized reversal workflow")
    for field, value in data.model_dump(exclude_unset=True).items():
        setattr(obj, field, value)
    await repo.save(obj)
    await db.commit()
    obj = await repo.get_by_id_for_tenant(tenant_id, id)
    return TransactionRead.model_validate(obj)


async def post_transaction(db: AsyncSession, tenant_id: uuid.UUID, id: uuid.UUID, user_id: uuid.UUID, user_name: str | None = None) -> TransactionRead:
    from app.modules.accounting.service.workspace import allow
    from app.modules.tenants.models import User
    actor = await db.get(User, user_id)
    if actor is not None:
        allow(actor, "journal_entries", "approve")
    repo = TransactionRepository(db)
    obj = await repo.locked(tenant_id, id)
    if obj is None:
        raise NotFoundError("Transaction not found")
    if actor is not None and not branch_allowed(actor, obj.branch_id):
        from app.core.exceptions import ForbiddenError
        raise ForbiddenError("Journal is outside the assigned branch")
    if obj.status == "Posted":
        return TransactionRead.model_validate(obj)
    if obj.status != "Draft":
        raise ValidationError(f"Cannot post a transaction with status '{obj.status}'")
    if len(obj.lines) < 2 or sum((Decimal(l.amount) for l in obj.lines if l.type == "debit"), Decimal(0)) != sum((Decimal(l.amount) for l in obj.lines if l.type == "credit"), Decimal(0)):
        raise ValidationError("Journal debits and credits must reconcile before posting")
    if any(l.account is None or l.account.tenant_id != tenant_id or not l.account.is_active or Decimal(l.amount) <= 0 or l.type not in {"debit", "credit"} for l in obj.lines):
        raise ValidationError("Journal contains invalid or cross-business account lines")
    if actor is not None and not branch_allowed(actor, obj.branch_id):
        from app.core.exceptions import ForbiddenError
        raise ForbiddenError("Journal is outside the assigned branch")
    await repo.assert_period_open(tenant_id, obj.transaction_date)
    obj.status = "Posted"
    await repo.save(obj)
    await record_audit(
        db,
        tenant_id=tenant_id,
        actor_user_id=user_id,
        actor_name=user_name,
        action="transaction.post",
        entity_type="transaction",
        entity_id=str(obj.id),
        summary=f"Posted transaction {obj.reference}",
        changes={"status": "Posted", "reference": obj.reference},
    )
    await db.commit()
    obj = await repo.get_by_id_for_tenant(tenant_id, id)
    return TransactionRead.model_validate(obj)


async def void_transaction(db: AsyncSession, tenant_id: uuid.UUID, id: uuid.UUID, user_id: uuid.UUID, user_name: str | None = None) -> TransactionRead:
    from app.modules.accounting.service.workspace import allow
    from app.modules.tenants.models import User
    actor = await db.get(User, user_id)
    if actor is not None:
        allow(actor, "journal_entries", "delete")
    repo = TransactionRepository(db)
    obj = await repo.locked(tenant_id, id)
    if obj is None:
        raise NotFoundError("Transaction not found")
    if obj.status == "Void":
        raise ValidationError("Transaction is already void")
    if obj.type not in {"manual", "adjustment"}:
        raise ValidationError("Reverse source journals through their original payment, sales or purchasing workflow")
    if actor is not None and not branch_allowed(actor, obj.branch_id):
        from app.core.exceptions import ForbiddenError
        raise ForbiddenError("Journal is outside the assigned branch")
    obj.status = "Void"
    await repo.save(obj)
    await record_audit(
        db,
        tenant_id=tenant_id,
        actor_user_id=user_id,
        actor_name=user_name,
        action="transaction.void",
        entity_type="transaction",
        entity_id=str(obj.id),
        summary=f"Voided transaction {obj.reference}",
        changes={"status": "Void", "reference": obj.reference},
    )
    await db.commit()
    obj = await repo.get_by_id_for_tenant(tenant_id, id)
    return TransactionRead.model_validate(obj)


# ── Internal helpers called by sales service hooks ──────────────────────────

async def _ledger_currency(db: AsyncSession, tenant_id: uuid.UUID) -> str:
    """The currency every line of a transaction is in: the tenant's base currency (the ledger is
    always kept in it; foreign documents are converted before they are posted)."""
    # Imported here: currency.service imports the sales/procurement models, which would make this
    # module's import circular if done at the top.
    from app.modules.currency.service import get_base_currency

    return await get_base_currency(db, tenant_id)


async def _add_fx_line(
    db: AsyncSession, tenant_id: uuid.UUID, txn_id: uuid.UUID, *, gain: bool, amount: Decimal, reverse: bool = False,
) -> None:
    """One realised foreign-exchange line: a gain is a credit to 4900, a loss a debit to 5950.
    ``reverse=True`` posts the opposite side (used when a payment is reversed)."""
    code = "4900" if gain else "5950"
    account_id = await _get_account_by_code(db, tenant_id, code)
    if account_id is None:
        raise ValidationError("The foreign exchange accounts are missing from the chart of accounts")
    credit = gain != reverse
    db.add(TransactionLine(
        transaction_id=txn_id, account_id=account_id, type="credit" if credit else "debit", amount=amount,
        description=("Foreign exchange gain" if gain else "Foreign exchange loss") + (" (reversed)" if reverse else ""),
    ))


async def _get_account_by_code(db: AsyncSession, tenant_id: uuid.UUID, code: str) -> uuid.UUID | None:
    """Resolves a chart-of-accounts code to its account id, self-healing by
    creating it from DEFAULT_ACCOUNTS if a tenant seeded their chart before
    this code existed (e.g. VAT Payable added later) — so posting logic
    never silently no-ops just because a tenant hasn't re-run the seed."""
    repo = AccountRepository(db)
    acc = await repo.get_by_code(tenant_id, code)
    if acc is not None:
        return acc.id
    default = next((d for d in DEFAULT_ACCOUNTS if d[0] == code), None)
    if default is None:
        return None
    _, name, type_, normal_balance = default
    acc = await repo.save(Account(tenant_id=tenant_id, code=code, name=name, type=type_, normal_balance=normal_balance))
    return acc.id


# The revenue account that completed sales post to. TODO: read it from a configured default-account mapping once one
# exists; until then every sale posts to 4000, so this is the one place that knows it.
SALES_REVENUE_CODE = "4000"


async def sales_revenue_account_id(db: AsyncSession, tenant_id: uuid.UUID) -> uuid.UUID | None:
    """The account sales revenue is posted to, for reports that must separate sales from other income."""
    return await _get_account_by_code(db, tenant_id, SALES_REVENUE_CODE)


async def _posting_account(db: AsyncSession, tenant_id: uuid.UUID, code: str, purpose: str) -> uuid.UUID:
    """The account a system posting must use. A missing or deactivated account stops the whole business
    action with a message that says what to fix, instead of finishing the sale/expense with no journal."""
    account_id = await _get_account_by_code(db, tenant_id, code)
    account = await AccountRepository(db).get_by_id_for_tenant(tenant_id, account_id) if account_id else None
    if account is None or not account.is_active:
        raise ValidationError(f"Account {code} ({purpose}) is missing or inactive. Reactivate it in the Chart of Accounts before posting.")
    return account.id


# Where an item's stock value sits: raw materials and packaging on their own account, everything else (finished goods, resale stock)
# on Inventory, which sales credit at cost.
RAW_ITEM_TYPES = frozenset({"raw_material", "packaging"})


def inventory_account(item_type: str | None) -> tuple[str, str]:
    return ("1210", "Raw Materials & Packaging Inventory") if item_type in RAW_ITEM_TYPES else ("1200", "Inventory")


# Maps an Order.payment_method value to the (code, label) of the asset
# account that actually received the money. "card" settles to the bank
# account, same as a bank transfer — Pesaa doesn't model a separate card
# clearing account. Anything not listed here (including None) is treated as
# unpaid at sale time and goes to Accounts Receivable instead.
_PAYMENT_METHOD_ACCOUNTS: dict[str, tuple[str, str]] = {
    "cash": ("1000", "Cash"),
    "bank": ("1010", "Bank"),
    "card": ("1010", "Bank"),
    "mobile": ("1020", "Mobile Money"),
    "mobile_money": ("1020", "Mobile Money"),
    "mobile money": ("1020", "Mobile Money"),
    "bank transfer": ("1010", "Bank"),
    "bank_transfer": ("1010", "Bank"),
    # The insurer's share of a sale (Insurance module): owed by the insurer until its claim is paid, never cash. Only claims create it.
    "insurance": ("1110", "Insurance Receivable"),
}


async def create_sale_transaction(
    db: AsyncSession,
    tenant_id: uuid.UUID,
    user_id: uuid.UUID,
    order_id: uuid.UUID,
    total: float,
    order_number: str,
    cogs: float = 0.0,
    tax: float = 0.0,
    payment_method: str | None = None,
    amount_paid: float | None = None,
    posting_date: date | None = None,
    branch_id: uuid.UUID | None = None,
    allow_repost: bool = False,
    raw_cogs: float = 0.0,
) -> uuid.UUID:
    """Auto-called when an order is Completed. Returns the posted
    transaction's id (or None if accounts weren't seeded yet) so the
    checkout's first OrderPayment row can keep a stable pointer to the
    accounting entry that actually covers it.

    Debits whichever account(s) the money actually landed in: the
    payment-method account (Cash/Bank/Mobile Money) for however much was
    paid right away, and Accounts Receivable for anything still owed — a
    sale with no payment info at all (payment_method=None, e.g. a manually
    invoiced order) debits AR for the full total, same as before this
    routing existed. `amount_paid` is capped at `total`; any excess is
    change handed back to the customer, not money the business is owed or
    banked twice.

    Credits Revenue for the net (VAT-exclusive) amount and VAT Payable for
    the tax portion — `total` is VAT-inclusive throughout Pesaa, so
    Revenue must never include the tax collected on the business's behalf.
    Also Debit COGS / Credit Inventory for the cost of goods sold, if any. `raw_cogs` is the part of `cogs` that is materials used at
    the sale (products made when sold, e.g. refills): it is credited to Raw Materials (1210), the rest to Inventory (1200).
    """
    # One sale, one journal: a retry (or a second code path) gets the journal that already exists.
    prior = None if allow_repost else await db.scalar(select(Transaction.id).where(
        Transaction.tenant_id == tenant_id, Transaction.order_id == order_id, Transaction.type == "sale", Transaction.status != "Void"))
    if prior is not None:
        return prior

    rev_id = await _posting_account(db, tenant_id, SALES_REVENUE_CODE, "Sales Revenue")
    ar_id = await _posting_account(db, tenant_id, "1100", "Accounts Receivable")

    paid = 0.0
    method_id = None
    method_label = None
    if payment_method and amount_paid:
        code, method_label = _PAYMENT_METHOD_ACCOUNTS.get(payment_method.lower(), ("1000", "Cash"))
        method_id = await _posting_account(db, tenant_id, code, method_label)
        paid = round(min(float(amount_paid), total), 2)
    credit_remaining = round(total - paid, 2)

    net_revenue = round(total - tax, 2)

    repo = TransactionRepository(db)
    reference = await repo.next_reference(tenant_id)
    txn = Transaction(
        tenant_id=tenant_id,
        currency_code=await _ledger_currency(db, tenant_id),
        reference=reference,
        type="sale",
        status="Posted",
        transaction_date=posting_date or datetime.now(UTC).date(),
        branch_id=branch_id,
        description=f"Sale {order_number}",
        order_id=order_id,
        created_by=user_id,
    )
    txn = await repo.save(txn)

    if paid > 0 and method_id is not None:
        db.add(TransactionLine(transaction_id=txn.id, account_id=method_id, type="debit", amount=paid, description=method_label))
    if credit_remaining > 0:
        db.add(TransactionLine(transaction_id=txn.id, account_id=ar_id, type="debit", amount=credit_remaining, description="Accounts Receivable"))

    db.add(TransactionLine(transaction_id=txn.id, account_id=rev_id, type="credit", amount=net_revenue, description="Sales Revenue"))

    if tax > 0:
        from app.modules.tax.accounts import account_id as tax_account
        vat_id = await tax_account(db, tenant_id, "output_vat")  # 2100 VAT Payable unless the business mapped another account
        db.add(TransactionLine(transaction_id=txn.id, account_id=vat_id, type="credit", amount=round(tax, 2), description="VAT Payable"))

    # raw_cogs below 0: an exchange, where the customer's empty container came into Packaging (1210) worth more than the materials taken.
    if cogs > 0 or raw_cogs < 0:
        cogs_id = await _posting_account(db, tenant_id, "5000", "Cost of Goods Sold")
        inv_id = await _posting_account(db, tenant_id, "1200", "Inventory")
        raw = round(min(raw_cogs, max(cogs, 0.0)), 2)
        if round(cogs, 2) != 0:
            db.add(TransactionLine(transaction_id=txn.id, account_id=cogs_id, type="debit" if cogs > 0 else "credit", amount=abs(round(cogs, 2)),
                                   description="Cost of Goods Sold"))
        if round(cogs - raw, 2) > 0:
            db.add(TransactionLine(transaction_id=txn.id, account_id=inv_id,  type="credit", amount=round(cogs - raw, 2), description="Inventory"))
        if raw > 0:
            raw_id = await _posting_account(db, tenant_id, "1210", "Raw Materials & Packaging Inventory")
            db.add(TransactionLine(transaction_id=txn.id, account_id=raw_id, type="credit", amount=raw, description="Materials used at sale"))
        elif raw < 0:
            raw_id = await _posting_account(db, tenant_id, "1210", "Raw Materials & Packaging Inventory")
            db.add(TransactionLine(transaction_id=txn.id, account_id=raw_id, type="debit", amount=-raw, description="Containers received in exchange"))

    return txn.id


async def create_expense_transaction(
    db: AsyncSession,
    tenant_id: uuid.UUID,
    user_id: uuid.UUID,
    expense_id: uuid.UUID,
    amount: float,
    reference: str,
    expense_account_id: uuid.UUID | None,
    payment_method: str = "Cash",
    payment_date: date | None = None,
    branch_id: uuid.UUID | None = None,
    on_credit: bool = False,
    input_vat: Decimal = Decimal(0),
    withholding: Decimal = Decimal(0),
) -> None:
    """Auto-called when expense is Approved. Debit Expense account, Credit Cash (or Accounts Payable when it is paid later).
    Recoverable VAT on the supplier's invoice is debited to Input VAT instead of the expense; withholding tax held back from the
    supplier is credited to Withholding Tax Payable and only the rest is paid (or owed)."""
    code, method_label = _PAYMENT_METHOD_ACCOUNTS.get(payment_method.lower(), ("1000", "Cash"))
    if on_credit:
        code, method_label = "2000", "Accounts Payable"
    cash_id = await _posting_account(db, tenant_id, code, method_label)
    if expense_account_id is None:
        raise ValidationError("Choose the expense account this expense belongs to before posting it")
    exp_id = expense_account_id

    repo = TransactionRepository(db)
    txn_ref = await repo.next_reference(tenant_id)
    txn = Transaction(
        tenant_id=tenant_id,
        currency_code=await _ledger_currency(db, tenant_id),
        reference=txn_ref,
        type="expense",
        status="Posted",
        transaction_date=payment_date or datetime.now(UTC).date(),
        branch_id=branch_id,
        description=f"Expense {reference}",
        created_by=user_id,
        expense_id=expense_id,
    )
    txn = await repo.save(txn)
    total = Decimal(str(amount))
    input_vat, withholding = Decimal(str(input_vat or 0)), Decimal(str(withholding or 0))
    if input_vat < 0 or withholding < 0 or ((input_vat or withholding) and input_vat + withholding >= total):
        raise ValidationError("The expense's tax is more than the expense")
    db.add(TransactionLine(transaction_id=txn.id, account_id=exp_id,  type="debit",  amount=total - input_vat, description="Expense"))
    if input_vat:
        from app.modules.tax.accounts import account_id as tax_account
        db.add(TransactionLine(transaction_id=txn.id, account_id=await tax_account(db, tenant_id, "input_vat"), type="debit", amount=input_vat,
                               description="Input VAT Recoverable"))
    db.add(TransactionLine(transaction_id=txn.id, account_id=cash_id, type="credit", amount=total - withholding, description=method_label))
    if withholding:
        from app.modules.tax.accounts import account_id as tax_account
        db.add(TransactionLine(transaction_id=txn.id, account_id=await tax_account(db, tenant_id, "withholding_payable"), type="credit",
                               amount=withholding, description="Withholding Tax Payable"))


def _signed(code: str, purpose: str, kind: str, amount: Decimal, text: str, text_if_negative: str | None = None) -> list[tuple]:
    """One journal line, on the other side when the amount is below 0 (an exchanged container makes a sale's materials part negative)."""
    if amount < 0:
        return [(code, purpose, "credit" if kind == "debit" else "debit", -amount, text_if_negative or text)]
    return [(code, purpose, kind, amount, text)]


async def post_journal(
    db: AsyncSession, tenant_id: uuid.UUID, user_id: uuid.UUID | None, *, type: str, description: str,
    lines: list[tuple[str, str, str, Decimal | float, str]], posting_date: date | None = None,
    branch_id: uuid.UUID | None = None, order_id: uuid.UUID | None = None, return_id: uuid.UUID | None = None,
    client_reference: str | None = None,
) -> Transaction:
    """The one way operational events (write-offs, returns, stock adjustments, reversals) reach the ledger.
    `lines` are (account code, purpose, "debit"|"credit", amount, description). Refuses an unbalanced journal or
    an unusable account, and returns the journal that already exists for the same `client_reference` (retries)."""
    if client_reference:
        prior = await db.scalar(select(Transaction).where(Transaction.tenant_id == tenant_id, Transaction.client_reference == client_reference))
        if prior is not None:
            return prior
    amounts = [(code, purpose, kind, to_decimal(amount).quantize(Decimal("0.01")), text) for code, purpose, kind, amount, text in lines]
    amounts = [row for row in amounts if row[3] != 0]
    debit = sum((a for _, _, k, a, _ in amounts if k == "debit"), Decimal(0))
    credit = sum((a for _, _, k, a, _ in amounts if k == "credit"), Decimal(0))
    if not amounts or debit != credit or any(a < 0 for *_, a, _ in amounts):
        raise ValidationError(f"The {type} journal does not balance (debits {debit}, credits {credit})")
    resolved = [(await _posting_account(db, tenant_id, code, purpose), kind, amount, text) for code, purpose, kind, amount, text in amounts]
    repo = TransactionRepository(db)
    txn = await repo.save(Transaction(
        tenant_id=tenant_id, currency_code=await _ledger_currency(db, tenant_id), reference=await repo.next_reference(tenant_id),
        type=type, status="Posted", transaction_date=posting_date or datetime.now(UTC).date(), branch_id=branch_id,
        description=description, order_id=order_id, return_id=return_id, created_by=user_id, client_reference=client_reference,
    ))
    for account_id, kind, amount, text in resolved:
        db.add(TransactionLine(transaction_id=txn.id, account_id=account_id, type=kind, amount=amount, description=text))
    return txn


async def reverse_journal(db: AsyncSession, tenant_id: uuid.UUID, user_id: uuid.UUID, original: Transaction, reason: str,
                          posting_date: date | None = None, description: str | None = None, line_label: str | None = None,
                          line_text: str | None = None) -> Transaction:
    """A reversing journal: the same accounts with debits and credits swapped, linked to the original (reversal_of_id and
    reference). The original stays exactly as posted, so the history shows both the mistake and its correction.
    `description` / `line_label` / `line_text` let the caller name what is reversed (e.g. a cash deposit, its bank reference and
    the reason): `line_text` is the whole line description, as the General Ledger shows it."""
    lines = (await db.execute(select(TransactionLine, Account).join(Account, Account.id == TransactionLine.account_id)
                              .where(TransactionLine.transaction_id == original.id))).all()
    if not lines:
        raise ValidationError(f"Journal {original.reference} has no lines to reverse")
    prior = await db.scalar(select(Transaction).where(Transaction.tenant_id == tenant_id, Transaction.client_reference == f"rev:{original.id}"))
    if prior is not None:
        raise ConflictError(f"Journal {original.reference} has already been reversed")
    label = line_label or "Reversal"
    txn = await post_journal(
        db, tenant_id, user_id, type="reversal", description=(description or f"Reversal of {original.reference}: {reason}")[:500],
        posting_date=posting_date, branch_id=original.branch_id, order_id=original.order_id, return_id=original.return_id, client_reference=f"rev:{original.id}",
        lines=[(account.code, account.name, "credit" if line.type == "debit" else "debit", line.amount, line_text or f"{label}: {line.description or account.name}")
               for line, account in lines])
    txn.reversal_of_id = original.id
    return txn


async def create_return_transaction(
    db: AsyncSession,
    tenant_id: uuid.UUID,
    user_id: uuid.UUID,
    return_id: uuid.UUID,
    refund_amount: float,
    return_number: str,
) -> None:
    """Auto-called when a return is Approved. Reverses what the original sale booked, for the returned share
    only: Dr Revenue (net) + Dr VAT Payable / Cr Accounts Receivable for the refund, and, because the goods
    go back on the shelf, Dr Inventory / Cr Cost of Goods Sold at the cost recorded when they were sold."""
    from app.modules.sales.models.order import Order
    from app.modules.sales.models.order_item import OrderItem
    from app.modules.sales.models.return_ import Return
    from app.modules.sales.models.return_item import ReturnItem
    ret = await db.get(Return, return_id)
    order = await db.get(Order, ret.order_id) if ret is not None and ret.order_id else None
    if order is not None and order.tenant_id != tenant_id:
        order = None
    vat_share = Decimal(0)
    if order is not None and order.base_total and Decimal(str(order.base_total)) > 0:
        vat_share = Decimal(str(order.base_tax or 0)) / Decimal(str(order.base_total))
    refund = to_decimal(refund_amount)
    insured = to_decimal(getattr(ret, "insurance_refund_amount", None) or 0)
    vat = (refund * vat_share).quantize(Decimal("0.01"))
    # Returns of lines sold with line-level VAT reverse exactly the VAT those lines carried (an exempt or zero-rated line
    # reverses none). The return's own currency share is kept by working from the ratio of VAT to refund on its lines.
    # The share is taken from the sold lines unrounded, so a foreign-currency return is not skewed by cent rounding.
    snap = (await db.execute(select(ReturnItem.line_refund, ReturnItem.tax_amount, OrderItem.taxable_base, OrderItem.tax_amount)
                             .join(OrderItem, OrderItem.id == ReturnItem.order_item_id).where(ReturnItem.return_id == return_id))).all()
    if snap and all(t is not None and b is not None and own is not None for _, own, b, t in snap):
        doc_refund = sum((Decimal(str(r)) for r, _, _, _ in snap), Decimal(0))
        doc_vat = sum((Decimal(str(t)) * min(Decimal(str(r)) / (Decimal(str(b)) + Decimal(str(t))), Decimal(1))
                       for r, _, b, t in snap if Decimal(str(b)) + Decimal(str(t)) > 0), Decimal(0))
        vat = (refund * doc_vat / doc_refund).quantize(Decimal("0.01")) if doc_refund > 0 else Decimal(0)
    cost = Decimal(0)
    raw = Decimal(0)  # lines made when sold: their materials went back to Raw Materials (1210), not to finished goods
    from app.modules.manufacturing.service.at_sale import made_at_sale_line
    from app.modules.manufacturing.service.sale_options import cost_split
    rows = (await db.execute(select(ReturnItem.quantity, OrderItem.cost_at_sale, OrderItem.id, OrderItem)
                             .join(OrderItem, OrderItem.id == ReturnItem.order_item_id).where(ReturnItem.return_id == return_id))).all()
    for quantity, unit_cost, order_item_id, order_item in rows:
        value = Decimal(str(quantity)) * Decimal(str(unit_cost or 0))
        if order_item.sale_option_id is not None:  # sold with a sale option: the product back to Inventory, its option's materials to 1210
            finished, materials = cost_split(order_item, quantity)
            cost += finished
            raw += materials
        elif await made_at_sale_line(db, tenant_id, order_item_id):
            raw += value
        else:
            cost += value
    # Manufactured goods come back into quarantine, not onto the shelf: their cost (the sold batches' cost) goes to Finished Goods on Hold.
    from app.modules.manufacturing.models.quality import BatchAllocation
    held = (await db.execute(select(func.coalesce(func.sum(BatchAllocation.quantity * BatchAllocation.unit_cost), 0))
                             .join(ReturnItem, ReturnItem.id == BatchAllocation.return_item_id)
                             .where(ReturnItem.return_id == return_id, BatchAllocation.kind == "return"))).scalar_one()
    held = Decimal(str(held)).quantize(Decimal("0.01"))
    if held > 0:
        cost = Decimal(0)
        for quantity, unit_cost, item_id, order_item_id, order_item in (await db.execute(
                select(ReturnItem.quantity, OrderItem.cost_at_sale, ReturnItem.id, OrderItem.id, OrderItem)
                .join(OrderItem, OrderItem.id == ReturnItem.order_item_id).where(ReturnItem.return_id == return_id))).all():
            if order_item.sale_option_id is None and await made_at_sale_line(db, tenant_id, order_item_id):
                continue  # already in `raw`
            if not (await db.execute(select(BatchAllocation.id).where(BatchAllocation.return_item_id == item_id).limit(1))).first():
                cost += cost_split(order_item, quantity)[0] if order_item.sale_option_id is not None \
                    else Decimal(str(quantity)) * Decimal(str(unit_cost or 0))
    if refund == 0 and cost == 0 and held == 0 and raw == 0:
        return  # a return recorded with no items and no refund moves no money and no stock: there is nothing to post
    from app.modules.tax.accounts import account_code as tax_code
    vat_code = await tax_code(db, tenant_id, "output_vat")
    await post_journal(
        db, tenant_id, user_id, type="return", description=f"Return {return_number}", return_id=return_id,
        posting_date=ret.return_date if ret is not None else None, branch_id=order.branch_id if order is not None else None,
        client_reference=f"return:{return_id}",
        lines=[("4000", "Sales Revenue", "debit", refund - vat, "Revenue Reversal"),
               (vat_code, "VAT Payable", "debit", vat, "VAT Reversal"),
               ("1100", "Accounts Receivable", "credit", refund - insured, "Accounts Receivable"),
               ("1110", "Insurance Receivable", "credit", insured, "Insurer's share of the return taken off its claim"),
               ("1200", "Inventory", "debit", cost, "Inventory returned to stock"),
               ("1230", "Finished Goods on Hold (QC)", "debit", held, "Returned goods in quarantine"),
               *_signed("1210", "Raw Materials & Packaging Inventory", "debit", raw.quantize(Decimal("0.01")),
                        "Materials used at sale returned", "Exchanged containers given back"),
               *_signed("5000", "Cost of Goods Sold", "credit", cost + held + raw.quantize(Decimal("0.01")), "Cost of Goods Sold reversed")],
    )
    method = getattr(ret, "refund_method", "credit_note")
    refund -= insured  # the customer gets back only what they paid
    if method in {"cash", "bank", "mobile"} and refund > 0:
        # Paying the customer back: the credit just created on their account is settled from the chosen till or account.
        code, label = {"cash": ("1000", "Cash"), "bank": ("1010", "Bank"), "mobile": ("1020", "Mobile Money")}[method]
        await post_journal(
            db, tenant_id, user_id, type="refund", description=f"Refund {return_number} ({label})", return_id=return_id,
            posting_date=ret.return_date, branch_id=order.branch_id if order is not None else None, client_reference=f"refund:{return_id}",
            lines=[("1100", "Accounts Receivable", "debit", refund, "Customer credit paid out"), (code, label, "credit", refund, f"Refund paid from {label}")])


async def create_write_off_transaction(
    db: AsyncSession, tenant_id: uuid.UUID, user_id: uuid.UUID, kind: str, amount: Decimal, reference: str,
    adjustment_id: uuid.UUID, branch_id: uuid.UUID | None = None, posting_date: date | None = None,
) -> Transaction:
    """A customer debt written off is an expense (Dr Bad Debt Expense / Cr Accounts Receivable); a supplier debt
    written off is income (Dr Accounts Payable / Cr Other Income)."""
    lines = ([("5600", "Bad Debt Expense", "debit", amount, "Bad debt written off"), ("1100", "Accounts Receivable", "credit", amount, "Accounts Receivable")]
             if kind == "receivable" else
             [("2000", "Accounts Payable", "debit", amount, "Accounts Payable"), ("4910", "Other Income", "credit", amount, "Payable written off")])
    return await post_journal(db, tenant_id, user_id, type="write_off", description=f"Write-off {reference}", lines=lines,
                              posting_date=posting_date, branch_id=branch_id, client_reference=f"writeoff:{adjustment_id}")


async def create_stock_adjustment_transaction(
    db: AsyncSession, tenant_id: uuid.UUID, user_id: uuid.UUID, value: Decimal, description: str, client_reference: str,
    branch_id: uuid.UUID | None = None, item_type: str | None = None, opening_balance: bool = False,
) -> Transaction | None:
    """Stock found (value > 0): Dr Inventory / Cr Inventory Adjustment. Stock lost (value < 0): the reverse. The inventory side is the
    item's own account (raw materials and packaging apart); an opening balance is booked against Owner Equity instead of the P&L."""
    if value == 0:
        return None
    gain = value > 0
    amount = abs(value)
    code, label = inventory_account(item_type)
    contra = ("3050", "Opening Balance Equity", "Opening stock balance") if opening_balance else ("5800", "Inventory Adjustment", "Inventory adjustment")
    return await post_journal(
        db, tenant_id, user_id, type="adjustment", description=description, branch_id=branch_id, client_reference=client_reference,
        lines=[(code, label, "debit" if gain else "credit", amount, label),
               (contra[0], contra[1], "credit" if gain else "debit", amount, contra[2])])


async def create_purchase_transaction(
    db: AsyncSession,
    tenant_id: uuid.UUID,
    user_id: uuid.UUID,
    purchase_id: uuid.UUID,
    total: float | Decimal,
    reference: str,
    branch_id: uuid.UUID | None = None,
    expense_allocations: dict[uuid.UUID, Decimal] | None = None,
    input_vat: Decimal = Decimal(0),
    raw_amount: Decimal = Decimal(0),
) -> None:
    """Auto-called when a purchase order is received and its supplier bill is
    raised. Debit Inventory, Credit Accounts Payable — receiving goods creates
    a liability to the supplier, not an assumption that they were paid in
    cash on the spot. See create_supplier_payment_transaction for the
    settlement of that liability."""
    inv_id = await _get_account_by_code(db, tenant_id, "1200")
    ap_id = await _get_account_by_code(db, tenant_id, "2000")
    if Decimal(str(total)) == 0:
        return
    expenses = expense_allocations or {}
    # Recoverable input VAT is an asset (Input VAT Recoverable, 1150), not part of the goods' cost. Without that account
    # it stays in the cost, as before.
    from app.modules.tax.accounts import account_id as tax_account
    vat_id = await tax_account(db, tenant_id, "input_vat") if input_vat and input_vat > 0 else None
    input_vat = Decimal(str(input_vat)) if vat_id else Decimal(0)
    inventory_amount = Decimal(str(total)) - input_vat - sum(expenses.values(), Decimal(0))
    if inventory_amount < 0:
        raise ValidationError("Purchase expense allocation exceeds its value")
    if not ap_id or (inventory_amount > 0 and not inv_id):
        raise ValidationError("Configure Inventory and Accounts Payable accounts before receiving")

    repo = TransactionRepository(db)
    txn_ref = await repo.next_reference(tenant_id)
    txn = Transaction(
        tenant_id=tenant_id,
        currency_code=await _ledger_currency(db, tenant_id),
        reference=txn_ref,
        type="purchase",
        status="Posted",
        transaction_date=datetime.now(UTC).date(),
        description=f"Purchase {reference}",
        purchase_id=purchase_id,
        branch_id=branch_id,
        created_by=user_id,
    )
    txn = await repo.save(txn)
    raw_amount = min(Decimal(str(raw_amount or 0)), inventory_amount)
    if raw_amount > 0:  # raw materials and packaging are kept on their own inventory account
        raw_id = await _posting_account(db, tenant_id, "1210", "Raw Materials & Packaging Inventory")
        db.add(TransactionLine(transaction_id=txn.id, account_id=raw_id, type="debit", amount=raw_amount, description="Raw materials & packaging"))
        inventory_amount -= raw_amount
    if inventory_amount:
        db.add(TransactionLine(transaction_id=txn.id, account_id=inv_id, type="debit", amount=inventory_amount, description="Inventory"))
    if input_vat:
        db.add(TransactionLine(transaction_id=txn.id, account_id=vat_id, type="debit", amount=input_vat, description="Input VAT Recoverable"))
    for account_id, amount in expenses.items():
        if amount:
            db.add(TransactionLine(transaction_id=txn.id, account_id=account_id, type="debit", amount=amount, description="Purchased service"))
    db.add(TransactionLine(transaction_id=txn.id, account_id=ap_id,  type="credit", amount=total, description="Accounts Payable"))


async def create_supplier_payment_transaction(
    db: AsyncSession,
    tenant_id: uuid.UUID,
    user_id: uuid.UUID,
    purchase_id: uuid.UUID | None,
    amount: float | Decimal,
    reference: str,
    payment_method: str | None,
    ap_amount: float | Decimal | None = None,
    payment_date: date | None = None,
    branch_id: uuid.UUID | None = None,
) -> None:
    """Auto-called when a supplier bill payment is recorded. Debit Accounts
    Payable (reduces the liability), Credit whichever asset account the money
    actually came from — resolved the same way a customer payment is.

    All amounts are in the ledger (base) currency. ``amount`` is the cash that left;
    ``ap_amount`` is the payable carrying value it clears (defaults to ``amount``: no FX).
    When a foreign bill is paid at a different rate than it was booked at, the difference is a
    realised FX gain (paid less base than carried) or loss (paid more), posted to 4900 / 5950."""
    ap_id = await _get_account_by_code(db, tenant_id, "2000")
    code, label = _PAYMENT_METHOD_ACCOUNTS.get((payment_method or "").lower(), ("1000", "Cash"))
    method_id = await _get_account_by_code(db, tenant_id, code)
    if not ap_id or not method_id:
        return  # accounts not seeded yet — skip silently

    repo = TransactionRepository(db)
    txn_ref = await repo.next_reference(tenant_id)
    txn = Transaction(
        tenant_id=tenant_id,
        currency_code=await _ledger_currency(db, tenant_id),
        reference=txn_ref,
        type="supplier_payment",
        status="Posted",
        transaction_date=payment_date or datetime.now(UTC).date(),
        description=f"Supplier payment {reference}",
        purchase_id=purchase_id,
        branch_id=branch_id,
        created_by=user_id,
    )
    txn = await repo.save(txn)
    cash = to_decimal(amount)
    carried = cash if ap_amount is None else to_decimal(ap_amount)
    db.add(TransactionLine(transaction_id=txn.id, account_id=ap_id,     type="debit",  amount=carried, description="Accounts Payable"))
    db.add(TransactionLine(transaction_id=txn.id, account_id=method_id, type="credit", amount=cash, description=label))
    diff = cash - carried  # paid more base currency than the liability was carried at → loss
    if diff > ZERO:
        await _add_fx_line(db, tenant_id, txn.id, gain=False, amount=diff)
    elif diff < ZERO:
        await _add_fx_line(db, tenant_id, txn.id, gain=True, amount=-diff)


async def create_customer_payment_transaction(
    db: AsyncSession,
    tenant_id: uuid.UUID,
    user_id: uuid.UUID,
    order_id: uuid.UUID | None,
    amount: float | Decimal,
    reference: str,
    payment_method: str | None,
    ar_amount: float | Decimal | None = None,
    payment_date: date | None = None,
    branch_id: uuid.UUID | None = None,
) -> uuid.UUID | None:
    """Auto-called when a customer payment is recorded against an order's
    outstanding balance (credit sale or partial-payment follow-up). Debit
    whichever asset account the money actually landed in, Credit Accounts
    Receivable (reduces the receivable) — the mirror image of
    create_supplier_payment_transaction on the payable side. Returns the
    posted transaction's id so the payment row can keep a stable pointer to
    it (needed to reverse the entry later).

    All amounts are in the ledger (base) currency. ``amount`` is the cash received;
    ``ar_amount`` is the receivable carrying value it clears (defaults to ``amount``: no FX).
    A foreign invoice paid at a different rate than it was booked at leaves a realised FX gain
    (received more base than carried) or loss, posted to 4900 / 5950 so the entry balances."""
    ar_id = await _get_account_by_code(db, tenant_id, "1100")
    code, label = _PAYMENT_METHOD_ACCOUNTS.get((payment_method or "").lower(), ("1000", "Cash"))
    method_id = await _get_account_by_code(db, tenant_id, code)
    if not ar_id or not method_id:
        return None  # accounts not seeded yet — skip silently

    repo = TransactionRepository(db)
    txn_ref = await repo.next_reference(tenant_id)
    txn = Transaction(
        tenant_id=tenant_id,
        currency_code=await _ledger_currency(db, tenant_id),
        reference=txn_ref,
        type="customer_payment",
        status="Posted",
        transaction_date=payment_date or datetime.now(UTC).date(),
        description=f"Customer payment {reference}",
        order_id=order_id,
        branch_id=branch_id,
        created_by=user_id,
    )
    txn = await repo.save(txn)
    cash = to_decimal(amount)
    carried = cash if ar_amount is None else to_decimal(ar_amount)
    db.add(TransactionLine(transaction_id=txn.id, account_id=method_id, type="debit",  amount=cash, description=label))
    db.add(TransactionLine(transaction_id=txn.id, account_id=ar_id,     type="credit", amount=carried, description="Accounts Receivable"))
    diff = cash - carried  # received more base currency than the receivable was carried at → gain
    if diff > ZERO:
        await _add_fx_line(db, tenant_id, txn.id, gain=True, amount=diff)
    elif diff < ZERO:
        await _add_fx_line(db, tenant_id, txn.id, gain=False, amount=-diff)
    return txn.id


async def create_payment_reversal_transaction(
    db: AsyncSession,
    tenant_id: uuid.UUID,
    user_id: uuid.UUID,
    order_id: uuid.UUID | None,
    amount: float | Decimal,
    reference: str,
    payment_method: str | None,
    ar_amount: float | Decimal | None = None,
) -> uuid.UUID | None:
    """Auto-called when a customer payment is reversed. Posts the exact
    opposite of create_customer_payment_transaction — Debit Accounts
    Receivable (the balance is owed again), Credit the payment-method
    account (the money is no longer counted as collected) — rather than
    deleting the original entry, so the ledger keeps a full, auditable
    history of both the payment and its reversal. The reversal uses the amounts the payment
    was ORIGINALLY posted with (``amount`` cash, ``ar_amount`` carrying value) — never today's
    exchange rate — and unwinds the original realised FX line."""
    ar_id = await _get_account_by_code(db, tenant_id, "1100")
    code, label = _PAYMENT_METHOD_ACCOUNTS.get((payment_method or "").lower(), ("1000", "Cash"))
    method_id = await _get_account_by_code(db, tenant_id, code)
    if not ar_id or not method_id:
        return None

    repo = TransactionRepository(db)
    txn_ref = await repo.next_reference(tenant_id)
    txn = Transaction(
        tenant_id=tenant_id,
        currency_code=await _ledger_currency(db, tenant_id),
        reference=txn_ref,
        type="payment_reversal",
        status="Posted",
        transaction_date=datetime.now(UTC).date(),
        description=f"Reversal of payment {reference}",
        order_id=order_id,
        created_by=user_id,
    )
    txn = await repo.save(txn)
    cash = to_decimal(amount)
    carried = cash if ar_amount is None else to_decimal(ar_amount)
    db.add(TransactionLine(transaction_id=txn.id, account_id=ar_id,     type="debit",  amount=carried, description="Accounts Receivable"))
    db.add(TransactionLine(transaction_id=txn.id, account_id=method_id, type="credit", amount=cash, description=label))
    diff = cash - carried
    if diff > ZERO:
        await _add_fx_line(db, tenant_id, txn.id, gain=True, amount=diff, reverse=True)
    elif diff < ZERO:
        await _add_fx_line(db, tenant_id, txn.id, gain=False, amount=-diff, reverse=True)
    return txn.id


async def backfill_sale_transactions(
    db: AsyncSession,
    tenant_id: uuid.UUID,
    user_id: uuid.UUID,
) -> int:
    """Create Posted sale transactions for every Completed order that has no accounting transaction yet."""
    from sqlalchemy import select as sa_select

    from app.modules.sales.models.order import Order

    ar_id = await _get_account_by_code(db, tenant_id, "1100")
    rev_id = await _get_account_by_code(db, tenant_id, SALES_REVENUE_CODE)
    if not ar_id or not rev_id:
        return 0

    # find completed orders with no linked accounting transaction
    result = await db.execute(
        sa_select(Order).where(
            Order.tenant_id == tenant_id,
            Order.status == "Completed",
            ~Order.id.in_(
                sa_select(Transaction.order_id).where(
                    Transaction.tenant_id == tenant_id,
                    Transaction.order_id.isnot(None),
                )
            ),
        )
    )
    orders = result.scalars().all()

    repo = TransactionRepository(db)
    count = 0
    for order in orders:
        reference = await repo.next_reference(tenant_id)
        txn = Transaction(
            tenant_id=tenant_id,
            currency_code=await _ledger_currency(db, tenant_id),
            reference=reference,
            type="sale",
            status="Posted",
            transaction_date=order.ordered_at.date() if order.ordered_at else datetime.now(UTC).date(),
            description=f"Sale {order.order_number}",
            order_id=order.id,
            created_by=user_id,
        )
        txn = await repo.save(txn)
        order_tax = float(order.tax or 0)
        net_revenue = round(float(order.total) - order_tax, 2)
        db.add(TransactionLine(transaction_id=txn.id, account_id=ar_id,  type="debit",  amount=float(order.total), description="Accounts Receivable"))
        db.add(TransactionLine(transaction_id=txn.id, account_id=rev_id, type="credit", amount=net_revenue, description="Sales Revenue"))
        if order_tax > 0:
            from app.modules.tax.accounts import account_id as tax_account
            vat_id = await tax_account(db, tenant_id, "output_vat")
            if vat_id:
                db.add(TransactionLine(transaction_id=txn.id, account_id=vat_id, type="credit", amount=round(order_tax, 2), description="VAT Payable"))
        count += 1

    await db.commit()
    return count


async def create_supplier_return_transaction(db: AsyncSession, tenant_id: uuid.UUID,
        user_id: uuid.UUID | None, returned, branch_id: uuid.UUID | None, event: str,
        cash_amount: Decimal | None = None, payment_method: str | None = None) -> None:
    """A return creates a supplier claim; bills remain immutable until settlement.

    Cash refunds settle the claim. Replacements/cancellations restore Inventory.
    All postings use the return's carrying value in the business's base currency.
    """
    if returned.base_amount is None or Decimal(returned.base_amount) == 0:
        return
    claim = await _get_account_by_code(db, tenant_id, "1190")
    inventory = await _get_account_by_code(db, tenant_id, "1200")
    amount = Decimal(returned.base_amount)
    if not claim or not inventory:
        raise ValidationError("Configure supplier return and inventory accounts before returning goods")
    repo = TransactionRepository(db)
    txn = await repo.save(Transaction(tenant_id=tenant_id, currency_code=await _ledger_currency(db, tenant_id),
        client_reference=f"ret-{returned.id.hex}-{event}", reference=await repo.next_reference(tenant_id),
        type="supplier_return", status="Posted", transaction_date=datetime.now(UTC).date(),
        description=f"Supplier return {returned.reference}: {event}", purchase_id=returned.purchase_order_id,
        branch_id=branch_id, created_by=user_id))
    # Goods received with recoverable input VAT carry that VAT in 1150, not in Inventory: it moves with them.
    vat = Decimal(str(getattr(returned, "base_input_vat", None) or 0))
    from app.modules.tax.accounts import account_id as tax_account
    vat_id = await tax_account(db, tenant_id, "input_vat") if vat and event != "refund" else None
    if not vat_id:
        vat = Decimal(0)
    if event == "create":
        debit, credit, debit_amount = claim, inventory, amount
    elif event == "refund":
        code, _ = _PAYMENT_METHOD_ACCOUNTS.get((payment_method or "").lower(), ("1000", "Cash"))
        debit = await _get_account_by_code(db, tenant_id, code)
        if not debit or cash_amount is None:
            raise ValidationError("A cash or bank account and refund amount are required")
        credit, debit_amount = claim, cash_amount
    else:
        debit, credit, debit_amount = inventory, claim, amount
    if vat and event == "create":
        db.add(TransactionLine(transaction_id=txn.id, account_id=debit, type="debit", amount=debit_amount, description=returned.reference))
        db.add(TransactionLine(transaction_id=txn.id, account_id=credit, type="credit", amount=amount - vat, description=returned.reference))
        db.add(TransactionLine(transaction_id=txn.id, account_id=vat_id, type="credit", amount=vat, description=f"{returned.reference} input VAT"))
    elif vat:  # goods replaced or the return cancelled: inventory and the input VAT come back
        db.add(TransactionLine(transaction_id=txn.id, account_id=debit, type="debit", amount=debit_amount - vat, description=returned.reference))
        db.add(TransactionLine(transaction_id=txn.id, account_id=vat_id, type="debit", amount=vat, description=f"{returned.reference} input VAT"))
        db.add(TransactionLine(transaction_id=txn.id, account_id=credit, type="credit", amount=amount, description=returned.reference))
    else:
        db.add(TransactionLine(transaction_id=txn.id, account_id=debit, type="debit", amount=debit_amount, description=returned.reference))
        db.add(TransactionLine(transaction_id=txn.id, account_id=credit, type="credit", amount=amount, description=returned.reference))
    if event == "refund" and cash_amount != amount:
        await _add_fx_line(db, tenant_id, txn.id, gain=cash_amount > amount, amount=abs(cash_amount - amount))
