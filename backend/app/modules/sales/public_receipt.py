"""A receipt anyone holding it can open: the QR code on a printed receipt links here, so the customer can download their
receipt without an account. The link is signed for that one order (HMAC with the app secret), so order ids can't be
guessed or swapped; nothing else about the business is exposed."""
import hashlib
import hmac
import uuid
from typing import Literal
from urllib.parse import quote

from fastapi import APIRouter, Depends, Response
from sqlalchemy import select

from app.core.config import settings
from app.core.deps import DbSession
from app.core.exceptions import NotFoundError
from app.core.rate_limit import rate_limit

router = APIRouter(prefix="/public", tags=["Public receipts"])


def receipt_token(tenant_id: uuid.UUID, order_id: uuid.UUID) -> str:
    """The signature that opens this order's receipt (short enough for a small QR code)."""
    msg = f"receipt:{tenant_id}:{order_id}".encode()
    return hmac.new(settings.SECRET_KEY.encode(), msg, hashlib.sha256).hexdigest()[:24]


@router.get("/receipts/{order_id}.pdf", dependencies=[Depends(rate_limit("public-receipt", 30, 60))])
async def public_receipt_pdf(order_id: uuid.UUID, t: str, db: DbSession, paper: Literal["80mm", "58mm", "A4"] = "A4"):
    from app.modules.sales.models.order import Order
    from app.modules.sales.service.receipt_pdf import generate_order_receipt_pdf
    tenant_id = (await db.execute(select(Order.tenant_id).where(Order.id == order_id))).scalar_one_or_none()
    if tenant_id is None or not hmac.compare_digest(t, receipt_token(tenant_id, order_id)):
        raise NotFoundError("Receipt not found")
    filename, content = await generate_order_receipt_pdf(db, tenant_id, order_id, paper)
    return Response(content=content, media_type="application/pdf",
                    headers={"Content-Disposition": f"inline; filename*=UTF-8''{quote(filename)}", "Cache-Control": "private, no-store"})
