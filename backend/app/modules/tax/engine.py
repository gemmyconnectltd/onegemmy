"""The one VAT calculator. Pure: no database, exact decimals, half-up to the cent.

Every sales and purchase flow prices its lines (after discounts) and passes them here with each line's VAT treatment.
The result is a per-line snapshot (treatment, rate, taxable base, VAT, gross) that is stored on the document and never
recomputed from product settings later.

Treatments are kept apart on purpose:
- standard     taxable at the business's standard rate (18% in Rwanda)
- zero_rated   a taxable supply at 0%: counted as taxable turnover, no VAT charged
- exempt       not taxable: no VAT, reported as exempt turnover (never as zero-rated)
- out_of_scope outside the VAT system altogether: no VAT, reported separately again
- not_registered  the business was not VAT-registered when it sold: no VAT charged on anything
"""
from __future__ import annotations

from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal

STANDARD, ZERO_RATED, EXEMPT, OUT_OF_SCOPE, NOT_REGISTERED = "standard", "zero_rated", "exempt", "out_of_scope", "not_registered"
TREATMENTS = (STANDARD, ZERO_RATED, EXEMPT, OUT_OF_SCOPE)  # what a product can be classified as
LABELS = {STANDARD: "Standard", ZERO_RATED: "Zero-rated", EXEMPT: "Exempt", OUT_OF_SCOPE: "Out of scope", NOT_REGISTERED: "No VAT (not registered)"}
INCLUSIVE, EXCLUSIVE = "inclusive", "exclusive"

CENT = Decimal("0.01")
ZERO = Decimal(0)


def money(value) -> Decimal:
    return Decimal(str(value)).quantize(CENT, rounding=ROUND_HALF_UP)


@dataclass
class TaxLine:
    ref: str
    amount: Decimal  # what the line sells for after every discount, in the business's pricing mode
    treatment: str | None  # None = product not reviewed yet: priced as standard, exactly as before classification existed
    tax_code: str | None = None


@dataclass
class TaxedLine:
    ref: str
    treatment: str
    tax_code: str | None
    rate: Decimal
    taxable_base: Decimal  # the amount before VAT
    tax: Decimal
    gross: Decimal  # what the customer pays for the line
    rule_version_id: str | None = None  # the approved rule version that set the rate (standard-rated lines)

    def dump(self) -> dict:
        return {"ref": self.ref, "treatment": self.treatment, "tax_code": self.tax_code, "rate": str(self.rate),
                "taxable_base": str(self.taxable_base), "tax": str(self.tax), "gross": str(self.gross), "rule_version_id": self.rule_version_id}


@dataclass
class TaxResult:
    mode: str
    registered: bool
    lines: list[TaxedLine]
    net: Decimal = ZERO  # sum of taxable bases
    tax: Decimal = ZERO
    gross: Decimal = ZERO  # the document total
    breakdown: dict[str, dict[str, Decimal]] = field(default_factory=dict)  # per treatment: base, tax, gross

    def dump(self) -> dict:
        return {"mode": self.mode, "registered": self.registered, "net": str(self.net), "tax": str(self.tax), "gross": str(self.gross),
                "lines": [ln.dump() for ln in self.lines],
                "breakdown": {k: {kk: str(vv) for kk, vv in v.items()} for k, v in self.breakdown.items()}}


def rate_for(treatment: str, standard_rate: Decimal) -> Decimal:
    return Decimal(standard_rate) if treatment == STANDARD else ZERO


def calculate(lines: list[TaxLine], *, registered: bool, standard_rate: Decimal, mode: str = INCLUSIVE,
              rule_version_id: str | None = None) -> TaxResult:
    """Tax each line on its own (so a cart can mix 18%, 0%, exempt and out-of-scope items) and add the lines up.

    Inclusive pricing: the amount already contains VAT; VAT = amount x rate / (100 + rate) and the total does not change.
    Exclusive pricing: VAT = amount x rate / 100 is added on top. VAT is rounded half-up to the cent once per treatment and
    shared over that treatment's lines to the cent; document totals are the sums of the lines, so lines, totals,
    ledger and reports always agree."""
    if mode not in (INCLUSIVE, EXCLUSIVE):
        raise ValueError("Pricing mode must be inclusive or exclusive")
    rate_std = Decimal(str(standard_rate))
    if not rate_std.is_finite() or rate_std < 0 or rate_std >= 100:
        raise ValueError("The standard VAT rate must be between 0 and 100")
    prepared: list[tuple[TaxLine, Decimal, str]] = []
    for ln in lines:
        amount = money(ln.amount)
        if amount < 0:
            raise ValueError("A line amount cannot be negative")
        if ln.treatment is not None and ln.treatment not in TREATMENTS:
            raise ValueError(f"Unknown VAT treatment: {ln.treatment}")
        prepared.append((ln, amount, (ln.treatment or STANDARD) if registered else NOT_REGISTERED))
    # VAT is rounded once per treatment (as a single-rate document always was) and then shared over that
    # treatment's lines to the cent, so an all-standard cart gives exactly the VAT it gave before line-level VAT.
    taxes: dict[int, Decimal] = {}
    for treatment in dict.fromkeys(t for _, _, t in prepared):
        idx = [i for i, (_, _, t) in enumerate(prepared) if t == treatment]
        rate = rate_for(treatment, rate_std)
        group = sum((prepared[i][1] for i in idx), ZERO)
        if not rate:
            group_tax = ZERO
        elif mode == INCLUSIVE:
            group_tax = money(group * rate / (100 + rate))
        else:
            group_tax = money(group * rate / 100)
        for i, share in zip(idx, allocate([prepared[i][1] for i in idx], group_tax) if group_tax else [ZERO] * len(idx), strict=True):
            taxes[i] = share
    out: list[TaxedLine] = []
    for i, (ln, amount, treatment) in enumerate(prepared):
        tax, rate = taxes[i], rate_for(treatment, rate_std)
        base, gross = (amount - tax, amount) if mode == INCLUSIVE else (amount, amount + tax)
        out.append(TaxedLine(ln.ref, treatment, ln.tax_code if registered else None, rate, base, tax, gross,
                             rule_version_id if treatment == STANDARD else None))
    result = TaxResult(mode=mode, registered=registered, lines=out)
    for ln in out:
        result.net += ln.taxable_base
        result.tax += ln.tax
        result.gross += ln.gross
        bucket = result.breakdown.setdefault(ln.treatment, {"base": ZERO, "tax": ZERO, "gross": ZERO})
        bucket["base"] += ln.taxable_base
        bucket["tax"] += ln.tax
        bucket["gross"] += ln.gross
    return result


def allocate(amounts: list[Decimal], total: Decimal) -> list[Decimal]:
    """Spread an order-level discount over the lines in proportion to their value, to the cent, with the rounding
    remainder going to the largest lines first, so the shares always add up to exactly `total`."""
    total = money(total)
    weights = [money(a) for a in amounts]
    whole = sum(weights, ZERO)
    if total <= 0 or whole <= 0:
        return [ZERO for _ in amounts]
    if total > whole:
        raise ValueError("The discount cannot exceed the subtotal")
    raw = [w * total / whole for w in weights]
    shares = [r.quantize(CENT, rounding="ROUND_DOWN") for r in raw]
    left = int((total - sum(shares, ZERO)) / CENT)
    order = sorted(range(len(raw)), key=lambda i: (raw[i] - shares[i], weights[i]), reverse=True)
    for i in order[:left]:
        shares[i] += CENT
    return shares


def reverse(taxable_base: Decimal, tax: Decimal, gross: Decimal, returned_gross: Decimal) -> tuple[Decimal, Decimal]:
    """The VAT to reverse when part of a line comes back: the line's own recorded VAT, in proportion to what is refunded
    (never today's rate). Returns (base, tax) of the refund."""
    gross, returned_gross = money(gross), money(returned_gross)
    if gross <= 0 or returned_gross <= 0:
        return ZERO, ZERO
    share = min(returned_gross / gross, Decimal(1))
    tax_back = money(Decimal(str(tax)) * share)
    return returned_gross - tax_back, tax_back


# ── Other tax types: one rule applied to one base ──────────────────────────────────────────────────────────────────────────
# The same engine prices withholding, PAYE, RSSB, excise and any configured tax from an approved rule version. Pure: the
# caller loads the version effective on the transaction date (rules.py) and stores the result with the version's id.

PERCENTAGE, BRACKETS, FIXED = "percentage", "brackets", "fixed"


@dataclass
class Rule:
    code: str
    method: str = PERCENTAGE
    rate: Decimal = ZERO  # percent, or the fixed amount per unit
    brackets: list[dict] | None = None  # progressive bands: [{"upto": 30000, "rate": 0}, …, {"upto": None, "rate": 30}]
    compound: bool = False  # charged on the base plus the taxes before it
    version_id: str | None = None


@dataclass
class RuleResult:
    code: str
    base: Decimal
    rate: Decimal
    tax: Decimal
    version_id: str | None

    def dump(self) -> dict:
        return {"code": self.code, "base": str(self.base), "rate": str(self.rate), "tax": str(self.tax), "rule_version_id": self.version_id}


def progressive(amount: Decimal, brackets: list[dict]) -> Decimal:
    """Tax on an amount over progressive bands: each band's rate applies only to the part of the amount inside that band.
    Bands are in ascending order; the last band has "upto": None."""
    amount = money(amount)
    if amount <= 0:
        return ZERO
    tax, floor = ZERO, ZERO
    for band in brackets:
        upto = band.get("upto")
        ceiling = Decimal(str(upto)) if upto is not None else None
        if ceiling is not None and ceiling <= floor:
            raise ValueError("Tax bands must be in ascending order")
        top = amount if ceiling is None else min(amount, ceiling)
        if top > floor:
            tax += (top - floor) * Decimal(str(band.get("rate", 0))) / 100
        if ceiling is None or amount <= ceiling:
            break
        floor = ceiling
    return money(tax)


def apply_rule(base: Decimal, rule: Rule, quantity: Decimal = Decimal(1)) -> RuleResult:
    """The tax one rule charges on a base (exclusive: the tax is on top of the base)."""
    base = money(base)
    if rule.method == BRACKETS:
        if not rule.brackets:
            raise ValueError(f"Rule {rule.code} has no bands")
        tax = progressive(base, rule.brackets)
        effective = (tax * 100 / base).quantize(Decimal("0.0001")) if base > 0 else ZERO
        return RuleResult(rule.code, base, effective, tax, rule.version_id)
    if rule.method == FIXED:
        return RuleResult(rule.code, base, Decimal(rule.rate), money(Decimal(rule.rate) * Decimal(quantity)), rule.version_id)
    rate = Decimal(str(rule.rate))
    if not rate.is_finite() or rate < 0 or rate >= 1000:
        raise ValueError(f"Rule {rule.code} has an invalid rate")
    return RuleResult(rule.code, base, rate, money(base * rate / 100), rule.version_id)


def apply_rules(amount: Decimal, rules: list[Rule], *, mode: str = EXCLUSIVE, quantity: Decimal = Decimal(1)) -> dict:
    """Several taxes on one line, in order. Exclusive: each tax is on the amount (compound ones on the amount plus the taxes
    before them). Inclusive (percentage rules only): the amount already contains every tax; the base is found by removing them.
    Used for previews and for taxes other than VAT; VAT on documents always goes through `calculate`."""
    amount = money(amount)
    if mode == INCLUSIVE:
        if any(r.method != PERCENTAGE for r in rules):
            raise ValueError("Inclusive pricing works with percentage rules only")
        # Gross is linear in the base: run the rules on a base of 1 to find the multiplier, then divide.
        multiplier, taxes_so_far = Decimal(1), Decimal(0)
        for r in rules:
            t = Decimal(str(r.rate)) / 100 * (1 + taxes_so_far if r.compound else 1)
            taxes_so_far += t
            multiplier += t
        base = money(amount / multiplier)
    else:
        base = amount
    results: list[RuleResult] = []
    running_total = base
    for r in rules:
        result = apply_rule(running_total if r.compound else base, r, quantity)
        results.append(result)
        running_total += result.tax
    tax = sum((x.tax for x in results), ZERO)
    if mode == INCLUSIVE and results:  # keep gross exactly the amount: the rounding cent goes to the last tax
        results[-1].tax += amount - base - tax
        tax = amount - base
    return {"mode": mode, "base": str(base), "tax": str(tax), "gross": str(base + tax), "taxes": [x.dump() for x in results]}
