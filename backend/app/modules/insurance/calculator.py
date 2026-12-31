"""How a sale is split between the insurer and the patient. Pure arithmetic: no database, no side effects.

For each line the most specific rule in force decides the percentage: a rule for the product, else for its category, else for
everything, else the cover's own percentage (the card's, else its plan's, else the insurer's). At the same level a rule for the
card's plan beats a rule for all of the insurer's plans. The percentage applies to what the customer would pay for the line (after
discounts, VAT included). A rule's maximum limits its line; the cover's maximum limits the whole sale and is shared over the lines in
proportion."""
from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

ZERO = Decimal(0)


@dataclass(frozen=True)
class Cover:
    """What a card covers when no rule says otherwise."""
    coverage_percent: Decimal
    maximum_amount: Decimal | None = None  # the most the insurer pays for one sale


@dataclass(frozen=True)
class SaleLine:
    product_id: uuid.UUID | None
    category_id: uuid.UUID | None
    name: str
    quantity: Decimal
    gross: Decimal  # what the customer pays for the line without insurance


@dataclass
class SplitLine:
    line: SaleLine
    percent: Decimal
    insurer: Decimal
    basis: str  # product | category | all_products | cover
    capped: bool = False

    @property
    def patient(self) -> Decimal:
        return self.line.gross - self.insurer


@dataclass
class Split:
    lines: list[SplitLine] = field(default_factory=list)
    sale_capped: bool = False

    @property
    def gross(self) -> Decimal:
        return sum((x.line.gross for x in self.lines), ZERO)

    @property
    def eligible(self) -> Decimal:
        return sum((x.line.gross for x in self.lines if x.percent > 0), ZERO)

    @property
    def insurer(self) -> Decimal:
        return sum((x.insurer for x in self.lines), ZERO)

    @property
    def patient(self) -> Decimal:
        return self.gross - self.insurer


def in_force(record, on: date) -> bool:
    return bool(record.is_active) and (record.valid_from is None or record.valid_from <= on) and (record.valid_until is None or on <= record.valid_until)


def rule_for(rules, line: SaleLine, on: date):
    """The rule that decides a line, with the reason, or (None, "cover") for the cover's own percentage."""
    live = sorted((r for r in rules if in_force(r, on)), key=lambda r: r.plan_id is None)  # the plan's own rules first
    for basis, match in (
        ("product", lambda r: line.product_id is not None and r.product_id == line.product_id),
        ("category", lambda r: r.product_id is None and line.category_id is not None and r.category_id == line.category_id),
        ("all_products", lambda r: r.product_id is None and r.category_id is None),
    ):
        found = next((r for r in live if match(r)), None)
        if found is not None:
            return found, basis
    return None, "cover"


def split_sale(cover, rules, lines: list[SaleLine], on: date, places: int) -> Split:
    unit = Decimal(1).scaleb(-places)

    def money(value: Decimal) -> Decimal:
        return value.quantize(unit, rounding=ROUND_HALF_UP)

    out = Split()
    for line in lines:
        rule, basis = rule_for(rules, line, on)
        percent = Decimal(rule.coverage_percent if rule is not None else cover.coverage_percent)
        insurer = min(money(line.gross * percent / 100), line.gross)
        capped = rule is not None and rule.maximum_amount is not None and insurer > rule.maximum_amount
        if capped:
            insurer = Decimal(rule.maximum_amount)
        out.lines.append(SplitLine(line=line, percent=percent, insurer=insurer, basis=basis, capped=capped))

    cap, wanted = cover.maximum_amount, out.insurer
    if cap is not None and wanted > cap:
        out.sale_capped = True
        cap = Decimal(cap)
        running = given = ZERO
        for x in out.lines:  # cumulative rounding, so the parts add up to the cap exactly
            running += x.insurer
            upto = cap if running == wanted else money(cap * running / wanted)
            x.insurer, given = upto - given, upto
            x.capped = True
    return out
