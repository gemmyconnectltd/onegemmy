"""What a recipe needs, in base units, for any quantity: the one calculation work orders, cost estimates and MRP all use.

For each component line of an approved BOM:
    per unit         = quantity × package size (2 bags × 25 kg = 50 kg; 1 when no package) ÷ the recipe's output quantity
    expected wastage = per unit × wastage % (planned on top, and not counted as a variance)
Alternatives aren't loaded (they are used instead of their group's main component when chosen). A BOM made before these fields existed
(output 1, no package, no wastage) gives exactly the quantities it always gave.

Multi-level: a component that has its own approved BOM is a sub-assembly. `explode` follows it down to purchased materials (with a cycle
guard), which is what MRP and the cost estimate use; a work order itself consumes the sub-assembly from stock, made on its own work order.
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ValidationError
from app.modules.inventory.models.packaging import ProductPackaging
from app.modules.inventory.models.product import Product
from app.modules.manufacturing.models.bom import BillOfMaterial, BillOfMaterialItem

ZERO = Decimal(0)
MAX_LEVELS = 10
Q4 = Decimal("0.0001")


def _d(value) -> Decimal:
    return Decimal(str(value if value is not None else 0))


def _q(value: Decimal) -> Decimal:
    return value.quantize(Q4, rounding=ROUND_HALF_UP)


@dataclass
class Line:
    """One component of a recipe, per finished unit, in the component's base unit."""
    item: BillOfMaterialItem
    product_id: uuid.UUID | None
    name: str | None
    per_unit: Decimal
    wastage_per_unit: Decimal
    is_optional: bool
    unit: str | None


@dataclass
class Need:
    product_id: uuid.UUID
    name: str
    quantity: Decimal = ZERO
    wastage: Decimal = ZERO
    level: int = 1
    via: list[str] = field(default_factory=list)


async def lines(db: AsyncSession, bom: BillOfMaterial) -> list[Line]:
    rows = (await db.execute(select(BillOfMaterialItem).where(BillOfMaterialItem.bom_id == bom.id))).unique().scalars().all()
    package_ids = {r.packaging_id for r in rows if r.packaging_id}
    packages = {p.id: p for p in (await db.execute(select(ProductPackaging).where(ProductPackaging.id.in_(package_ids)))).unique().scalars().all()} if package_ids else {}
    out = _d(bom.output_quantity) or Decimal(1)
    result = []
    for r in rows:
        if r.is_alternative:
            continue
        size = _d(packages[r.packaging_id].units_per_package) if r.packaging_id in packages else Decimal(1)
        per_unit = _d(r.quantity_required) * size / out
        wastage = per_unit * _d(r.wastage_percent) / 100 if r.wastage_percent else ZERO
        result.append(Line(item=r, product_id=r.component_product_id, name=r.component_product_name, per_unit=per_unit,
                           wastage_per_unit=wastage, is_optional=bool(r.is_optional), unit=r.unit_of_measure))
    return result


async def approved_for(db: AsyncSession, tenant_id: uuid.UUID, product_id: uuid.UUID) -> BillOfMaterial | None:
    """The approved recipe that makes a product (a sub-assembly has one)."""
    return (await db.execute(select(BillOfMaterial).where(BillOfMaterial.tenant_id == tenant_id, BillOfMaterial.product_id == product_id,
                                                          BillOfMaterial.status == "Approved").order_by(BillOfMaterial.version.desc()).limit(1))
            ).unique().scalar_one_or_none()


async def explode(db: AsyncSession, tenant_id: uuid.UUID, bom: BillOfMaterial, quantity: Decimal, *, include_optional: bool = True,
                  stop_at_stock: dict[uuid.UUID, Decimal] | None = None) -> list[Need]:
    """Every purchased material (leaf) needed for `quantity` of the recipe's product, sub-assemblies followed down. With `stop_at_stock`,
    sub-assembly stock on hand is used before exploding the rest (MRP); without it the full structure is exploded (cost estimate)."""
    needs: dict[uuid.UUID, Need] = {}
    available = dict(stop_at_stock or {})

    async def walk(recipe: BillOfMaterial, qty: Decimal, level: int, path: list[uuid.UUID], names: list[str]) -> None:
        if level > MAX_LEVELS:
            raise ValidationError("This recipe has more than 10 levels of sub-assemblies; check it for a loop")
        for line in await lines(db, recipe):
            if line.product_id is None or (line.is_optional and not include_optional):
                continue
            if line.product_id in path:
                raise ValidationError(f"'{line.name}' is made from itself (through {' → '.join(names)}): fix the recipes before using them")
            need = _q((line.per_unit + line.wastage_per_unit) * qty)
            sub = await approved_for(db, tenant_id, line.product_id)
            if sub is not None:
                if stop_at_stock is not None:
                    use = min(available.get(line.product_id, ZERO), need)
                    available[line.product_id] = available.get(line.product_id, ZERO) - use
                    need -= use
                if need > 0:
                    await walk(sub, need, level + 1, [*path, line.product_id], [*names, line.name or ""])
                continue
            entry = needs.setdefault(line.product_id, Need(product_id=line.product_id, name=line.name or "", level=level, via=list(names)))
            entry.quantity += need
            entry.wastage += _q(line.wastage_per_unit * qty)
    if bom.product_id is None:
        raise ValidationError("Link the recipe to a product first")
    await walk(bom, _d(quantity), 1, [bom.product_id], [bom.name])
    return sorted(needs.values(), key=lambda n: (n.level, n.name))


async def cost_estimate(db: AsyncSession, tenant_id: uuid.UUID, bom: BillOfMaterial, quantity: Decimal = Decimal(1)) -> dict:
    """The material cost of `quantity` units, rolled up through sub-assemblies, at each material's current cost (or the BOM line's unit
    cost when the material has none)."""
    needs = await explode(db, tenant_id, bom, quantity)
    costs = {p.id: _d(p.cost) for p in (await db.execute(select(Product).where(Product.id.in_({n.product_id for n in needs})))).unique().scalars().all()}
    fallback = {r.component_product_id: _d(r.unit_cost) for r in (await db.execute(select(BillOfMaterialItem).where(
        BillOfMaterialItem.component_product_id.in_({n.product_id for n in needs})))).unique().scalars().all() if r.unit_cost}
    rows, total = [], ZERO
    for n in needs:
        unit = costs.get(n.product_id) or fallback.get(n.product_id, ZERO)
        amount = (unit * n.quantity).quantize(Decimal("0.01"))
        total += amount
        rows.append({"product_id": n.product_id, "name": n.name, "quantity": n.quantity, "wastage": n.wastage, "unit_cost": unit, "cost": amount,
                     "level": n.level, "via": n.via, "missing_cost": unit == 0})
    q = _d(quantity) or Decimal(1)
    expected_good = q * _d(bom.yield_percent) / 100 if bom.yield_percent else q
    return {"bom_id": bom.id, "quantity": q, "material_cost": total, "unit_cost": (total / q).quantize(Q4),
            "expected_good": expected_good, "cost_per_good_unit": (total / expected_good).quantize(Q4) if expected_good else None,
            "lines": rows}
