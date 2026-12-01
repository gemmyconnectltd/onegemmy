"""Which kind of money a cash-type ledger account holds: cash in hand, mobile money or bank. One rule, used everywhere.

Cash-type accounts are the asset accounts coded 10xx (the chart of accounts opens Cash 1000, Bank 1010 and Mobile Money 1020,
and "Add cash account" numbers new ones 1000-1009, 1010-1019 and 1020-1029). Each is exactly one kind:

- its own `cash_kind` when set (chosen on the account form, or filled in by migration c3e7a9d1f5b2);
- otherwise the code range and name: a mobile-money name (MoMo, MTN, Airtel, mobile) or 102x is mobile money, 101x or a name
  with "bank" is bank, anything else is cash in hand.

The cash and bank view, the daily report's deposits and the dashboard's money position all read the kind from here, so cash
in the till is never mixed with the bank balance and the figures agree on every page.
"""
from sqlalchemy import case, func, or_, select

from app.core.exceptions import ValidationError

CASH_IN_HAND, MOBILE_MONEY, BANK = "cash_in_hand", "mobile_money", "bank"
KINDS = (CASH_IN_HAND, MOBILE_MONEY, BANK)
LABELS = {CASH_IN_HAND: "Cash in hand", MOBILE_MONEY: "Mobile money", BANK: "Bank"}
MOBILE_WORDS = ("momo", "mtn", "airtel", "mobile")


def is_cash_account(type_: str | None, code: str | None) -> bool:
    return type_ == "Assets" and (code or "").startswith("10")


def guess(code: str, name: str) -> str:
    """The kind an account without its own `cash_kind` is treated as."""
    lowered = (name or "").lower()
    if code.startswith("102") or any(word in lowered for word in MOBILE_WORDS):
        return MOBILE_MONEY
    if code.startswith("101") or "bank" in lowered:
        return BANK
    return CASH_IN_HAND


def kind(type_: str | None, code: str | None, name: str | None, cash_kind: str | None) -> str | None:
    if not is_cash_account(type_, code):
        return None
    return cash_kind if cash_kind in KINDS else guess(code or "", name or "")


def of(account) -> str | None:
    return kind(account.type, account.code, account.name, getattr(account, "cash_kind", None))


def validate(type_: str, code: str, cash_kind: str | None) -> None:
    if cash_kind is not None and not is_cash_account(type_, code):
        raise ValidationError("Only cash, bank and mobile-money accounts (asset accounts coded 10xx) have a cash kind")


def kind_sql(account):
    """The same rule as `kind` as a SQL expression on an Account table (or alias)."""
    name = func.lower(account.name)
    return case(
        (account.cash_kind.in_(KINDS), account.cash_kind),
        (or_(account.code.like("102%"), *(name.like(f"%{w}%") for w in MOBILE_WORDS)), MOBILE_MONEY),
        (or_(account.code.like("101%"), name.like("%bank%")), BANK),
        else_=CASH_IN_HAND,
    )


def accounts_of_kind(account, tenant_id, cash_kind: str):
    """Ids of the tenant's cash-type accounts of one kind, for `IN (...)` filters."""
    return select(account.id).where(account.tenant_id == tenant_id, account.type == "Assets", account.code.like("10%"),
                                    kind_sql(account) == cash_kind)
