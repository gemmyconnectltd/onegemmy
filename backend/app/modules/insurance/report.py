"""The general report an insurer asks for: one row per medicine sold to its members, with the batch it came from (Excel).

The columns, their names and their order are the ones pharmacies already send. PRICE and TOTAL are the insurer's share, not the shelf
price; PERCENTAGE is the patient's share, and MONTANT_CLIENT what the patient pays on the whole invoice (repeated on each of its rows)."""
import asyncio
import io
import uuid
from datetime import UTC, date
from decimal import Decimal
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import noload

from app.core.cost_visibility import can_see_costs
from app.core.exceptions import ValidationError
from app.core.filenames import document_filename, period_label
from app.modules.insurance.models import InsuranceClaim, InsuranceClaimItem
from app.modules.insurance.service import _claims_query, business_today, money
from app.modules.inventory.models.batch import InventoryBatch
from app.modules.inventory.models.product import Product
from app.modules.manufacturing.models.quality import BatchAllocation
from app.modules.sales.models.order import Order
from app.modules.sales.models.order_item import OrderItem
from app.modules.tenants.models.tenant import Tenant
from app.modules.tenants.models.user import User

HEADERS = ("ID_INVOICE", "DATE", "CODE", "NAME_PRODUCT", "NUM_LOT", "QUANTITE", "PRICE", "PRICE_REVIENT", "TOTAL", "TVA", "EMPLOYE", "NUM_AFFILIATION",
           "NUMERO_QUITANCE", "NOM_CLIENT", "PRENOM_CLIENT", "PERCENTAGE", "HEURE", "SOCIETE", "MONTANT_CLIENT")
WIDTHS = (18, 12, 14, 44, 14, 10, 12, 14, 14, 10, 24, 18, 22, 22, 24, 12, 10, 16, 16)
MOST_CLAIMS = 20000


def split_batches(quantity: Decimal, total: Decimal, taken: list[tuple[str, Decimal]]) -> list[tuple[str, Decimal, Decimal]]:
    """One (batch, quantity, insurer's part) per batch the line was sold from, then what had no batch. Always adds up to the line."""
    rows, left = [], quantity
    for number, took in taken:
        part = min(took, left)
        if part > 0:
            rows.append((number, part))
            left -= part
    if left > 0:
        rows.append(("", left))
    out, given = [], Decimal(0)
    for i, (number, part) in enumerate(rows):
        amount = total - given if i == len(rows) - 1 else money(total * part / quantity)
        given += amount
        out.append((number, part, amount))
    return out


async def general_report(db: AsyncSession, user, *, status=None, provider_id=None, q=None, overdue=False, branch_ids=None,
                         date_from: date | None = None, date_to: date | None = None) -> tuple[str, bytes]:
    """The claims the screen shows, as the insurer's report. Cancelled claims are left out: their sale was undone."""
    tenant_id: uuid.UUID = user.tenant_id
    today = await business_today(db, tenant_id)
    query = _claims_query(tenant_id, status, provider_id, q, today if overdue else None, branch_ids, date_from, date_to)
    if status != "Cancelled":
        query = query.where(InsuranceClaim.status != "Cancelled")
    if (await db.execute(select(func.count()).select_from(query.subquery()))).scalar_one() > MOST_CLAIMS:
        raise ValidationError(f"This report has more than {MOST_CLAIMS:,} claims. Choose a shorter period.")
    claims = (await db.execute(query.add_columns(Order.ordered_at, func.coalesce(Order.salesperson_id, Order.created_by))
                               .options(noload(InsuranceClaim.items)).order_by(Order.ordered_at, Order.order_number))).unique().all()
    wanted = query.with_only_columns(InsuranceClaim.id).subquery()
    lines: dict[uuid.UUID, list] = {}
    for row in (await db.execute(
            select(InsuranceClaimItem.claim_id, InsuranceClaimItem.order_item_id, InsuranceClaimItem.product_name, InsuranceClaimItem.quantity,
                   InsuranceClaimItem.coverage_percent, InsuranceClaimItem.insurer_amount, func.coalesce(OrderItem.sku, Product.sku).label("sku"), OrderItem.cost_at_sale, OrderItem.tax_amount,
                   OrderItem.quantity.label("sold"))
            .outerjoin(OrderItem, OrderItem.id == InsuranceClaimItem.order_item_id).outerjoin(Product, Product.id == OrderItem.product_id)
            .where(InsuranceClaimItem.claim_id.in_(select(wanted.c.id))).order_by(InsuranceClaimItem.product_name, InsuranceClaimItem.id))).all():
        lines.setdefault(row.claim_id, []).append(row)
    batches: dict[uuid.UUID, list[tuple[str, Decimal]]] = {}
    for item_id, number, took in (await db.execute(
            select(BatchAllocation.order_item_id, InventoryBatch.batch_number, BatchAllocation.quantity - BatchAllocation.reversed_qty)
            .join(InventoryBatch, InventoryBatch.id == BatchAllocation.batch_id)
            .where(BatchAllocation.tenant_id == tenant_id, BatchAllocation.kind == "sale",
                   BatchAllocation.order_item_id.in_(select(InsuranceClaimItem.order_item_id).where(InsuranceClaimItem.claim_id.in_(select(wanted.c.id)))))
            .order_by(BatchAllocation.created_at, InventoryBatch.expiry_date))).all():
        batches.setdefault(item_id, []).append((number, Decimal(took)))
    sellers = dict((await db.execute(select(User.id, User.full_name).where(User.id.in_({c[-1] for c in claims if c[-1]})))).all()) if claims else {}
    tenant = await db.get(Tenant, tenant_id)
    zone, costs, rows = ZoneInfo(tenant.timezone or "UTC"), can_see_costs(user), []
    for claim, customer, number, ordered_at, seller in claims:
        surname, _, given = (customer or "").strip().partition(" ")
        clock = ordered_at.replace(tzinfo=ordered_at.tzinfo or UTC).astimezone(zone).time().replace(microsecond=0)
        head, tail = [number, claim.claim_date], [sellers.get(seller, ""), claim.member_number, "", surname, given.strip()]
        company, patient = claim.provider.code or claim.provider.name, float(claim.copay_amount)
        if claim.id not in lines:  # a claim from before its lines were kept: its total is still owed
            rows.append([*head, "", "", "", None, None, None, float(claim.claimed_amount), None, *tail, 100 - float(claim.coverage_percent), clock, company, patient])
        for x in lines.get(claim.id, []):
            if x.quantity <= 0 or x.insurer_amount <= 0:  # returned, or not covered by the insurer
                continue
            for lot, qty, amount in split_batches(x.quantity, x.insurer_amount, batches.get(x.order_item_id, [])):
                vat = money(x.tax_amount * qty / x.sold) if x.tax_amount and x.sold else 0
                rows.append([*head, x.sku or "", x.product_name, lot, float(qty), round(float(amount / qty), 4),
                             float(x.cost_at_sale) if costs and x.cost_at_sale is not None else None, float(amount), float(vat), *tail,
                             round(100 - float(x.coverage_percent), 2), clock, company, patient])
    content = await asyncio.to_thread(_workbook, rows)
    return document_filename(tenant.name, "General Report", "xlsx", period=period_label(date_from, date_to)), content


def _workbook(rows: list[list]) -> bytes:
    from openpyxl import Workbook
    from openpyxl.cell import WriteOnlyCell
    from openpyxl.styles import Font
    from openpyxl.utils import get_column_letter
    book = Workbook(write_only=True)
    sheet = book.create_sheet("General report")
    sheet.freeze_panes = "A2"
    for i, width in enumerate(WIDTHS, 1):
        sheet.column_dimensions[get_column_letter(i)].width = width

    def cell(value, column: int = -1):
        made = WriteOnlyCell(sheet, value=value)
        if isinstance(value, str):
            made.data_type = "s"  # a name or number starting with "=" is text, never a formula
        elif column == 1:
            made.number_format = "dd/mm/yyyy"
        elif column == 16:
            made.number_format = "hh:mm:ss"
        return made

    top = [cell(h) for h in HEADERS]
    for made in top:
        made.font = Font(bold=True)
    sheet.append(top)
    for row in rows:
        sheet.append([cell(value, i) for i, value in enumerate(row)])
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()
