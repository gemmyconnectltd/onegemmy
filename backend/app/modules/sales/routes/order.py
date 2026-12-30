import uuid
from datetime import date
from decimal import Decimal
from typing import Literal
from urllib.parse import quote

from fastapi import APIRouter, Depends, Query, Response
from pydantic import BaseModel, EmailStr, Field

from app.core.deps import ActiveBranchId, CurrentUser, DbSession, require_permission
from app.core.exceptions import ForbiddenError, ValidationError
from app.core.pagination import PageQuery
from app.core.period import PeriodQuery
from app.core.response import paginated_response, success_response
from app.modules.sales import service
from app.modules.sales.routes.access import order_access
from app.modules.sales.schemas import OrderBulkCreate, OrderCorrection, OrderCreate, OrderUpdate
from app.modules.sales.schemas.order import OrderDecision, SalespersonChange

router = APIRouter(tags=["Sales - Orders"], dependencies=[Depends(order_access)])


def _require_tenant(tenant_id) -> None:
    if tenant_id is None:
        raise ValidationError("This account has no tenant.")


@router.get("/sales/vat-rate")
async def vat_rate(db: DbSession, current_user: CurrentUser):
    """The VAT the business really charges, so the till shows what the server will record (never a hard-coded rate)."""
    _require_tenant(current_user.tenant_id)
    from app.modules.accounting.service.tax import get_effective_vat_rate, is_vat_enabled
    enabled = await is_vat_enabled(db, current_user.tenant_id)
    from app.modules.tenants.models import Tenant
    row = await db.get(Tenant, current_user.tenant_id)
    return success_response(data={
        "enabled": enabled, "rate": float(await get_effective_vat_rate(db, current_user.tenant_id)) if enabled else 0.0,
        "mode": getattr(row, "vat_pricing_mode", None) or "inclusive", "vat_number": getattr(row, "vat_number", None),
    }, message="VAT rate retrieved")


class TaxPreviewLine(BaseModel):
    product_id: uuid.UUID | None = None
    variant_id: uuid.UUID | None = None
    line_total: Decimal = Field(ge=0, max_digits=14, decimal_places=2)


class TaxPreviewIn(BaseModel):
    items: list[TaxPreviewLine] = Field(min_length=1, max_length=200)
    discount: Decimal = Field(default=Decimal(0), ge=0, max_digits=14, decimal_places=2)


async def _may_price_sales(current_user: CurrentUser) -> None:
    """Pricing a cart is for people who sell: permission to create orders or POS sales (owners and administrators always)."""
    if current_user.is_superuser or (current_user.role or "").lower() in ("owner", "admin"):
        return
    if not {"orders:create", "pos:create", "orders:update"} & set(current_user.permissions_names):
        raise ForbiddenError("You don't have access to sales pricing")


@router.post("/sales/tax/preview", dependencies=[Depends(_may_price_sales)])
async def tax_preview(data: TaxPreviewIn, db: DbSession, current_user: CurrentUser):
    """VAT for a cart before it is charged, from the same engine the checkout uses (read-only, nothing is stored).
    The till shows these figures, so it never charges a total the server would not record."""
    _require_tenant(current_user.tenant_id)
    from app.modules.sales.service.order import _price_vat
    _tax, _total, rate, result = await _price_vat(db, current_user.tenant_id, data.items, data.discount)
    return success_response(data={**result.dump(), "rate": rate})


@router.get("/sales/team")
async def sales_team(db: DbSession, current_user: CurrentUser):
    """Active people who can be named as the salesperson on a sale (names only: it needs no access to user administration)."""
    _require_tenant(current_user.tenant_id)
    from sqlalchemy import func, select

    from app.modules.sales.models.order import Order
    own = await service.own_sales_scope(db, current_user)
    # How many sales each person is credited with, so filters can offer only people who actually sold (inactive ones too: their
    # past sales still exist). Two people with the same name are told apart by their email.
    counts = dict((await db.execute(select(Order.salesperson_id, func.count()).where(
        Order.tenant_id == current_user.tenant_id, Order.salesperson_id.isnot(None), Order.archived_at.is_(None)).group_by(Order.salesperson_id))).all())
    # Only the people this business's salesperson rules show this user (set by Pesaa in the admin portal; see sales_team_for).
    rows = [u for u in await service.sales_team_for(db, current_user) if u.is_active or u.id in counts]
    if own is not None:
        rows = [u for u in rows if u.id == own]
    names = [r.full_name for r in rows]
    return success_response(data=[{
        "id": r.id, "name": r.full_name if names.count(r.full_name) == 1 else f"{r.full_name} ({r.email})",
        "sales": counts.get(r.id, 0), "active": r.is_active,
    } for r in rows], message="Sales team retrieved")


@router.get("/sales/team-performance")
async def sales_team_performance(db: DbSession, current_user: CurrentUser, active: ActiveBranchId, from_date: date | None = None,
                                 to_date: date | None = None, branch_id: uuid.UUID | None = None, salesperson_id: uuid.UUID | None = None,
                                 payment_status: str | None = None, all_branches: bool = False):
    """Sales → Team performance: the same figures as Business Reports → Team performance, for people who work in Sales without
    access to Business Reports. Needs orders:read; branch staff see their own branches, and without team access you see yourself."""
    _require_tenant(current_user.tenant_id)
    from app.modules.reporting.routes.performance import report_branch
    from app.modules.reporting.service.salespeople import salespeople_report
    data = await salespeople_report(db, current_user, from_date, to_date, report_branch(branch_id, active, all_branches),
                                    salesperson_id=salesperson_id, payment_status=payment_status)
    return success_response(data=data, message="Team performance retrieved")


@router.get("/sales/orders")
async def list_orders(
    db: DbSession, current_user: CurrentUser, page_params: PageQuery, active_branch_id: ActiveBranchId, period: PeriodQuery,
    status: str | None = Query(None), search: str | None = Query(None),
    payment_status: str | None = Query(None), archived: bool = Query(False), salesperson_id: uuid.UUID | None = Query(None),
    payment_method: str | None = Query(None, max_length=20),
    backdated: bool | None = Query(None, description="Only sales recorded for an earlier day (true), or only the others (false)"),
):
    _require_tenant(current_user.tenant_id)
    own = await service.own_sales_scope(db, current_user)  # limited to their own sales: the ones they recorded or sold
    items = await service.list_orders(db, current_user.tenant_id, status, page_params.offset, page_params.limit, search, payment_status, active_branch_id, period, archived,
                                      salesperson_id, payment_method, own, backdated)
    total = await service.count_orders(db, current_user.tenant_id, status, search, payment_status, active_branch_id, period, archived, salesperson_id, payment_method,
                                       own, backdated)
    return paginated_response(items=[i.model_dump() for i in items], total=total, page=page_params.page, page_size=page_params.page_size, message="Orders retrieved successfully")


@router.get("/sales/orders/summary")
async def orders_summary(db: DbSession, current_user: CurrentUser, active_branch_id: ActiveBranchId, period: PeriodQuery,
                         search: str | None = Query(None), salesperson_id: uuid.UUID | None = Query(None), payment_method: str | None = Query(None, max_length=20),
                         backdated: bool | None = Query(None)):
    """Sales History cards and tab counts for the whole filter (not just the page): sales, collected, outstanding, overdue, average
    (with the previous period of the same length), VAT, and how many sales are in each status. Same branch and own-sales rules as the list."""
    _require_tenant(current_user.tenant_id)
    from app.modules.sales.service.order_summary import order_summary
    own = await service.own_sales_scope(db, current_user)
    data = await order_summary(db, current_user.tenant_id, search=search, branch_id=active_branch_id, period=period if period.active else None,
                               salesperson_id=salesperson_id, payment_method=payment_method, own_user_id=own, backdated=backdated)
    return success_response(data=data, message="Sales summary retrieved")


@router.post("/sales/orders")
async def create_order(data: OrderCreate, db: DbSession, current_user: CurrentUser, active_branch_id: ActiveBranchId):
    _require_tenant(current_user.tenant_id)
    from app.modules.sales.service.customer_lifecycle import require_usable
    await require_usable(db, current_user.tenant_id, data.customer_id)  # new sales only name active customers; history is untouched
    if data.insurance_coverage_id is not None:
        from app.modules.pharmacy.service.access import require_insurance
        await require_insurance(db, current_user.tenant_id, current_user)
    if data.pricing_channel == "pos":  # a till sale needs the POS module for the business and for this person
        from app.modules.tenants import service as tenant_service

        status = await tenant_service.module_status(db, current_user.tenant_id, "pos")
        if status != "enabled":
            raise ForbiddenError("Point of Sale is not available for your business. An administrator can turn it on in Business Settings → Features & Modules.")
        if "pos" in (getattr(current_user, "disabled_modules", None) or []) and not current_user.is_superuser:
            raise ForbiddenError("Point of Sale has been switched off for your account. Ask an administrator of your business.")
    can_approve = current_user.is_superuser or "credit:approve" in current_user.permissions_names
    if data.salesperson_id and data.salesperson_id != current_user.id:
        if not await service.may_choose_salesperson(db, current_user):
            raise ForbiddenError("You can't credit this sale to another salesperson. Ask an owner for the \"Choose the salesperson\" permission.")
        if not await service.may_credit(db, current_user, data.salesperson_id):
            raise ForbiddenError("You can't credit a sale to that person. Choose someone from the salesperson list.")
    if data.ordered_at is not None:
        await service.require_backdating_allowed(db, current_user, data.ordered_at, data.backdate_reason)
    can_sell_credit = current_user.is_superuser or "credit:create" in current_user.permissions_names
    obj = await service.create_order(db, current_user.tenant_id, current_user.id, data, active_branch_id, can_approve_credit=can_approve, can_sell_credit=can_sell_credit,
                                     can_approve_sale=current_user.is_superuser or "orders:approve" in current_user.permissions_names,
                                     can_override_price=current_user.is_superuser or current_user.role in ("owner", "admin")
                                     or "pricing:override" in current_user.permissions_names)
    return success_response(data=obj.model_dump(), message="Order created successfully", status_code=201)


@router.post("/sales/orders/bulk")
async def bulk_create_orders(data: OrderBulkCreate, db: DbSession, current_user: CurrentUser, active_branch_id: ActiveBranchId):
    _require_tenant(current_user.tenant_id)
    result = await service.bulk_create_orders(db, current_user.tenant_id, current_user.id, data, active_branch_id)
    return success_response(data=result.model_dump(), message=f"{result.created} orders imported", status_code=201)


@router.get("/sales/orders/{id}")
async def get_order(id: uuid.UUID, db: DbSession, current_user: CurrentUser):
    _require_tenant(current_user.tenant_id)
    # Any role may open a receipt it found (by scanning or its full number); the own-sales rule only limits browsing the list.
    obj = await service.get_order(db, current_user.tenant_id, id)
    return success_response(data=obj.model_dump(), message="Order retrieved successfully")


@router.patch("/sales/orders/{id}/salesperson", dependencies=[Depends(require_permission("orders:approve"))])
async def change_salesperson(id: uuid.UUID, data: SalespersonChange, db: DbSession, current_user: CurrentUser):
    """Re-credit a sale to another salesperson. Needs approval authority on sales; the reason is audited."""
    _require_tenant(current_user.tenant_id)
    if not await service.may_credit(db, current_user, data.salesperson_id):
        raise ForbiddenError("You can't credit a sale to that person. Choose someone from the salesperson list.")
    obj = await service.change_salesperson(db, current_user.tenant_id, id, data.salesperson_id, data.reason, current_user.id, current_user.full_name)
    return success_response(data=obj.model_dump(), message="Salesperson updated")


@router.get("/sales/orders/{id}/invoice.pdf")
async def download_order_invoice_pdf(id: uuid.UUID, db: DbSession, current_user: CurrentUser):
    _require_tenant(current_user.tenant_id)
    filename, content = await service.generate_order_invoice_pdf(db, current_user.tenant_id, id)
    return Response(
        content=content,
        media_type="application/pdf",
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(filename)}"},
    )


@router.get("/sales/orders/{id}/receipt.pdf")
async def download_order_receipt_pdf(id: uuid.UUID, db: DbSession, current_user: CurrentUser,
                                     paper: Literal["80mm", "58mm", "A4"] = "80mm"):
    """The receipt at the paper it will be printed on: 80 mm / 58 mm thermal rolls, or an A4 sheet."""
    from app.modules.sales.service.receipt_pdf import generate_order_receipt_pdf
    _require_tenant(current_user.tenant_id)
    filename, content = await generate_order_receipt_pdf(db, current_user.tenant_id, id, paper)
    return Response(
        content=content,
        media_type="application/pdf",
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(filename)}"},
    )


class ArchiveReason(BaseModel):
    reason: str = Field(default="", max_length=500)


def _require_owner(user) -> None:
    from app.core.deps import may_delete
    if not may_delete(user):
        raise ForbiddenError("Only business owners and administrators can do this.")


@router.post("/sales/orders/{id}/correct")
async def correct_order(id: uuid.UUID, data: OrderCorrection, db: DbSession, current_user: CurrentUser):
    """Owner/administrator correction of a completed sale: reverses the old books entry and posts a new one. Never edits in place."""
    _require_tenant(current_user.tenant_id)
    _require_owner(current_user)
    obj = await service.correct_order(db, current_user.tenant_id, id, data, current_user.id, current_user.full_name or current_user.email)
    return success_response(data=obj.model_dump(), message="Sale corrected")


class VoidReason(BaseModel):
    reason: str = Field(min_length=3, max_length=500)


@router.post("/sales/orders/{id}/void")
async def void_order(id: uuid.UUID, data: VoidReason, db: DbSession, current_user: CurrentUser):
    """Owner/administrator: cancel a completed sale that should not exist. Reverses its entries and payments and restores stock; deletes nothing."""
    _require_tenant(current_user.tenant_id)
    _require_owner(current_user)
    obj = await service.void_order(db, current_user.tenant_id, id, current_user.id, current_user.full_name or current_user.email, data.reason)
    return success_response(data=obj.model_dump(), message="Sale voided")


@router.post("/sales/orders/{id}/void-request")
async def request_void(id: uuid.UUID, data: VoidReason, db: DbSession, current_user: CurrentUser, active_branch_id: ActiveBranchId):
    """Anyone who can see a sale can ask for it to be voided; an owner or approver decides in Approvals."""
    _require_tenant(current_user.tenant_id)
    from app.modules.approvals import service as approvals
    order = await service.get_order(db, current_user.tenant_id, id)
    request = await approvals.create_request(db, current_user, kind="sale_void", subject_id=id, branch_id=order.branch_id or active_branch_id, reason=data.reason, payload={})
    return success_response(data=approvals.to_dict(request), message="Request sent to an approver", status_code=201)


@router.post("/sales/orders/{id}/archive")
async def archive_order(id: uuid.UUID, data: ArchiveReason, db: DbSession, current_user: CurrentUser):
    _require_tenant(current_user.tenant_id)
    _require_owner(current_user)
    obj = await service.archive_order(db, current_user.tenant_id, id, current_user.id, current_user.full_name or current_user.email, data.reason)
    return success_response(data=obj.model_dump(), message="Sale archived")


@router.post("/sales/orders/{id}/restore")
async def restore_order(id: uuid.UUID, db: DbSession, current_user: CurrentUser):
    _require_tenant(current_user.tenant_id)
    _require_owner(current_user)
    obj = await service.archive_order(db, current_user.tenant_id, id, current_user.id, current_user.full_name or current_user.email, "", restore=True)
    return success_response(data=obj.model_dump(), message="Sale restored")


class InvoiceEmail(BaseModel):
    kind: Literal["invoice", "receipt"] = "invoice"
    paper: Literal["80mm", "58mm", "A4"] = "80mm"  # receipt paper size
    to: EmailStr | None = None
    message: str | None = Field(default=None, max_length=1000)


@router.post("/sales/orders/{id}/invoice/email")
async def email_order_invoice(id: uuid.UUID, data: InvoiceEmail, db: DbSession, current_user: CurrentUser):
    _require_tenant(current_user.tenant_id)
    own = await service.own_sales_scope(db, current_user)
    if own is not None:
        sale = await service.get_order(db, current_user.tenant_id, id)
        if own not in (sale.salesperson_id, sale.created_by):
            raise ForbiddenError("You can only share your own sales")
    from app.modules.sales.service.invoice_share import email_invoice
    return success_response(data=await email_invoice(db, current_user.tenant_id, id, current_user, data.to, data.message, data.kind, data.paper), message="Invoice emailed")


@router.patch("/sales/orders/{id}")
async def update_order(id: uuid.UUID, data: OrderUpdate, db: DbSession, current_user: CurrentUser):
    _require_tenant(current_user.tenant_id)
    if data.ordered_at is not None:
        _require_owner(current_user)
    obj = await service.update_order(
        db, current_user.tenant_id, id, data,
        user_id=current_user.id, user_name=current_user.full_name or current_user.email,
        can_approve_sale=current_user.is_superuser or "orders:approve" in current_user.permissions_names,
    )
    return success_response(data=obj.model_dump(), message="Order updated successfully")


def _deciders(user) -> dict:
    return {"can_approve_sale": user.is_superuser or "orders:approve" in user.permissions_names,
            "can_approve_credit": user.is_superuser or "credit:approve" in user.permissions_names}


@router.post("/sales/orders/{id}/approve")
async def approve_order(id: uuid.UUID, db: DbSession, current_user: CurrentUser, data: OrderDecision | None = None):
    _require_tenant(current_user.tenant_id)
    obj = await service.approve_order(
        db, current_user.tenant_id, id, current_user.id, current_user.full_name or current_user.email, data.note if data else None, **_deciders(current_user),
    )
    return success_response(data=obj.model_dump(), message="Sale approved")


@router.post("/sales/orders/{id}/reject")
async def reject_order(id: uuid.UUID, db: DbSession, current_user: CurrentUser, data: OrderDecision | None = None):
    _require_tenant(current_user.tenant_id)
    obj = await service.reject_order(
        db, current_user.tenant_id, id, current_user.id, current_user.full_name or current_user.email, data.note if data else None, **_deciders(current_user),
    )
    return success_response(data=obj.model_dump(), message="Sale rejected")


@router.delete("/sales/orders/{id}")
async def delete_order(id: uuid.UUID, db: DbSession, current_user: CurrentUser):
    _require_tenant(current_user.tenant_id)
    await service.delete_order(
        db, current_user.tenant_id, id,
        user_id=current_user.id, user_name=current_user.full_name or current_user.email,
    )
    return success_response(message="Order deleted successfully")
