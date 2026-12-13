"""Inventory > Price lists: effective selling prices per branch, bulk edit, CSV export and import (service/prices.py).
Owners and administrators change every price; branch_prices:manage changes a branch's prices (only one's own branches when
limited to some); pricing:update changes the business defaults. Every change is audited (inventory_price_changes)."""
import uuid
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, File, Query, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field

from app.core.deps import CurrentUser, DbSession
from app.core.exceptions import ValidationError
from app.core.pagination import PageQuery
from app.core.response import paginated_response, success_response
from app.modules.inventory.service import prices

router = APIRouter(tags=["Inventory - Price lists"])


class PriceChange(BaseModel):
    product_id: uuid.UUID
    variant_id: uuid.UUID | None = None
    packaging_id: uuid.UUID | None = None
    branch_id: uuid.UUID | None = None
    mode: Literal["retail", "wholesale"] = "retail"
    amount: Decimal | None = Field(default=None, gt=0, allow_inf_nan=False)  # None clears this level's price
    wholesale_min_qty: Decimal | None = Field(default=None, gt=0, allow_inf_nan=False)


class PricesUpdate(BaseModel):
    changes: list[PriceChange] = Field(min_length=1, max_length=2000)


def _tenant(user) -> uuid.UUID:
    if user.tenant_id is None:
        raise ValidationError("This account has no tenant. Log in as a tenant user.")
    return user.tenant_id


@router.get("/inventory/prices")
async def list_prices(db: DbSession, current_user: CurrentUser, page: PageQuery, search: str | None = None,
                      branch_id: uuid.UUID | None = Query(None, description="Effective prices in this branch; blank = the business defaults")):
    data = await prices.price_list(db, _tenant(current_user), current_user, branch_id=branch_id, search=search, offset=page.offset, limit=page.limit)
    return paginated_response(items=data.pop("items"), total=data.pop("total"), page=page.page, page_size=page.page_size,
                              message="Prices retrieved", summary=data)


@router.get("/inventory/products/{product_id}/prices")
async def product_prices(product_id: uuid.UUID, db: DbSession, current_user: CurrentUser):
    """One product's prices: the default and every branch, for the base unit and each package."""
    return success_response(data=await prices.product_grid(db, _tenant(current_user), current_user, product_id))


@router.put("/inventory/prices")
async def save_prices(data: PricesUpdate, db: DbSession, current_user: CurrentUser):
    tenant_id = _tenant(current_user)
    saved = await prices.save_prices(db, tenant_id, current_user, [c.model_dump() for c in data.changes])
    await db.commit()
    return success_response(data={"saved": saved}, message=f"{saved} price{'' if saved == 1 else 's'} saved")


@router.get("/inventory/prices/export")
async def export_prices(db: DbSession, current_user: CurrentUser):
    text = await prices.export_csv(db, _tenant(current_user))
    return Response(content=text, media_type="text/csv; charset=utf-8", headers={"Content-Disposition": 'attachment; filename="prices.csv"'})


@router.post("/inventory/prices/import")
async def import_prices(db: DbSession, current_user: CurrentUser, file: UploadFile = File(...), apply: bool = False):
    """Check (apply=false) or save (apply=true) a price CSV. Nothing is saved unless every line is right."""
    tenant_id = _tenant(current_user)
    raw = await file.read()
    if len(raw) > 5 * 1024 * 1024:
        raise ValidationError("The file is larger than 5 MB")
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ValidationError("Save the file as CSV (UTF-8) and try again") from exc
    result = await prices.import_csv(db, tenant_id, current_user, text, apply=apply)
    if apply and result["saved"]:
        await db.commit()
    return success_response(data=result, message=f"{result['saved']} prices saved" if apply else f"{result['valid']} of {result['lines']} lines ready")
