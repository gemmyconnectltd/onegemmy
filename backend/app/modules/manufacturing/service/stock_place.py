"""Where a work order takes its materials from and puts its output: the warehouse of the order's own branch.

The same rule as a sale (`branch_stock.selling_warehouse`): a branch uses its own warehouse, else a shared one, never another branch's. It
is decided by the order, not by whoever happens to press the button: completing a Kigali order while looking at "All branches" still
takes Kigali's materials. A business without warehouses gets None and keeps its single stock figure.

Checking here, before anything is taken, is what keeps a warehouse from going negative: the stock ledger would otherwise record a
shortfall as a visible negative balance rather than refuse it.
"""
import uuid
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ValidationError
from app.modules.inventory.service.branch_stock import NoBranchWarehouse, selling_warehouse
from app.modules.inventory.service.stock_ledger import reachable_balances
from app.modules.manufacturing.models.production_order import ProductionOrder
from app.modules.manufacturing.models.quality import MaterialReservation

ZERO = Decimal(0)


def _d(value) -> Decimal:
    return Decimal(str(value if value is not None else 0))


def _n(value) -> str:
    return f"{float(value or 0):g}"


async def order_warehouse(db: AsyncSession, tenant_id: uuid.UUID, branch_id: uuid.UUID | None) -> uuid.UUID | None:
    """The warehouse a work order of this branch uses; None for a business without warehouses."""
    try:
        return await selling_warehouse(db, tenant_id, branch_id)
    except NoBranchWarehouse as exc:
        raise ValidationError("This work order's branch has no warehouse, so there is nowhere to take its materials from. Add a warehouse "
                              "for the branch under Inventory › Warehouses.") from exc


async def reserved_in_branch(db: AsyncSession, tenant_id: uuid.UUID, branch_id: uuid.UUID | None, product_ids: set[uuid.UUID],
                             exclude_order: uuid.UUID | None) -> dict[uuid.UUID, Decimal]:
    """Materials held by other approved work orders of the same branch (they take from the same warehouse)."""
    if not product_ids:
        return {}
    stmt = (select(MaterialReservation.product_id, func.sum(MaterialReservation.quantity))
            .join(ProductionOrder, ProductionOrder.id == MaterialReservation.production_order_id)
            .where(MaterialReservation.tenant_id == tenant_id, MaterialReservation.status == "active", MaterialReservation.product_id.in_(product_ids),
                   ProductionOrder.branch_id.is_(None) if branch_id is None else ProductionOrder.branch_id == branch_id))
    if exclude_order is not None:
        stmt = stmt.where(MaterialReservation.production_order_id != exclude_order)
    return {pid: _d(q) for pid, q in (await db.execute(stmt.group_by(MaterialReservation.product_id))).all()}


async def warehouse_shortages(db: AsyncSession, tenant_id: uuid.UUID, warehouse_id: uuid.UUID | None, needed: dict[uuid.UUID, Decimal],
                              names: dict[uuid.UUID, str], *, held: dict[uuid.UUID, Decimal] | None = None) -> list[str]:
    """One line per material the warehouse can't supply ("Sugar: 3 in Kigali warehouse, 5 needed"); empty when everything is there.
    `held` is what other orders already hold from that stock."""
    if warehouse_id is None or not needed:
        return []
    have = await reachable_balances(db, tenant_id, warehouse_id, set(needed))
    held = held or {}
    short = []
    for product_id, quantity in needed.items():
        free = have.get(product_id, ZERO) - held.get(product_id, ZERO)
        if free < quantity:
            short.append(f"{names.get(product_id, 'A material')}: {_n(max(free, ZERO))} in this branch's warehouse, {_n(quantity)} needed")
    return short


async def warehouse_for(db: AsyncSession, tenant_id: uuid.UUID, order: ProductionOrder) -> uuid.UUID | None:
    """The warehouse this work order uses: the one chosen for it (a warehouse of its branch), else its branch's own warehouse."""
    if order.production_warehouse_id is not None:
        return order.production_warehouse_id
    return await order_warehouse(db, tenant_id, order.branch_id)


async def check_production_warehouse(db: AsyncSession, tenant_id: uuid.UUID, branch_id: uuid.UUID | None, warehouse_id: uuid.UUID | None) -> None:
    """A work order may use a warehouse of its own branch or a shared one, never another branch's stock."""
    if warehouse_id is None:
        return
    from app.modules.inventory.models.warehouse import Warehouse
    wh = await db.get(Warehouse, warehouse_id)
    if wh is None or wh.tenant_id != tenant_id or not wh.is_active:
        raise ValidationError("Choose an active warehouse of this business")
    if wh.branch_id is not None and branch_id is not None and wh.branch_id != branch_id:
        raise ValidationError(f"{wh.name} belongs to another branch; a work order uses its own branch's stock")
