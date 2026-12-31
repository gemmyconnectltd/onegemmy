"""Receipt as a PDF at the chosen paper: 80 mm or 58 mm till rolls, or A4, for Download and Share from the till.

Plain black text on white: no background fills, no rules or table lines, so it reads like a thermal receipt and prints
cleanly anywhere. The business's own identity on top (logo when it has one, name, contacts, TIN/VAT number); the page is
exactly as long as the receipt. Figures come from the saved sale, never recalculated.
"""
from __future__ import annotations

import asyncio
import io
import uuid
from datetime import UTC
from decimal import Decimal
from xml.sax.saxutils import escape
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from reportlab.graphics.barcode.qr import QrCodeWidget
from reportlab.graphics.shapes import Drawing
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import Image, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.brand_pdf import (
    POWERED_BY_MARKUP,
    business_contact_lines,
    business_name,
    logo_flowable,
)
from app.core.currency import format_money

PAPERS = {"80mm": 80 * mm, "58mm": 58 * mm, "A4": A4[0]}
A4_COLUMN = 120 * mm  # on A4 the receipt keeps a readable column, centred, instead of stretching across the sheet
METHODS = {"cash": "Cash", "mobile": "Mobile Money", "mobile_money": "Mobile Money", "momo": "Mobile Money", "card": "Card", "bank": "Bank Transfer",
           "bank_transfer": "Bank Transfer", "credit": "Credit", "cheque": "Cheque", "insurance": "Insurance"}


def _method(value: str | None) -> str:
    """A payment method as people write it: "mobile_money" → "Mobile Money"."""
    if not value:
        return "—"
    return METHODS.get(value.lower(), value.replace("_", " ").title())
BLACK = colors.black


def _styles(width: float) -> dict[str, ParagraphStyle]:
    size = 7.2 if width < 70 * mm else 8.2 if width < 100 * mm else 10
    from app.modules.sales.service import (
        invoice_pdf as fonts,  # Geist, the platform font, like every other document
    )
    fonts._register_fonts()
    regular, bold = fonts.FONT, fonts.FONT_BOLD
    base = ParagraphStyle("r", fontName=regular, fontSize=size, leading=size * 1.32, textColor=BLACK)
    return {
        "body": base,
        "center": ParagraphStyle("c", parent=base, alignment=TA_CENTER),
        "thanks": ParagraphStyle("th", parent=base, fontName=bold, fontSize=size + 1, leading=(size + 1) * 1.35, alignment=TA_CENTER),
        # Black only, like the rest of a till receipt, and smaller than the receipt text.
        "powered": ParagraphStyle("p", parent=base, fontSize=size - 1.2, leading=(size - 1.2) * 1.3, alignment=TA_CENTER),
        "biz": ParagraphStyle("b", parent=base, fontName=bold, fontSize=size + 3, leading=(size + 3) * 1.25, alignment=TA_CENTER),
        "title": ParagraphStyle("t", parent=base, fontName=bold, fontSize=size + 1.5, alignment=TA_CENTER, spaceBefore=4),
        "bold": ParagraphStyle("bo", parent=base, fontName=bold),
        "right": ParagraphStyle("rt", parent=base, alignment=TA_RIGHT),
        "rightbold": ParagraphStyle("rb", parent=base, fontName=bold, alignment=TA_RIGHT),
        "total": ParagraphStyle("to", parent=base, fontName=bold, fontSize=size + 2.5, leading=(size + 2.5) * 1.3),
        "totalright": ParagraphStyle("tr", parent=base, fontName=bold, fontSize=size + 2.5, leading=(size + 2.5) * 1.3, alignment=TA_RIGHT),
        "left": ParagraphStyle("l", parent=base, alignment=TA_LEFT),
    }


def receipt_qr_target(tenant, order) -> tuple[str, str] | None:
    """What the receipt's QR code opens: a signed link where the customer downloads this receipt as a PDF (no account needed),
    never the business website. Same rule as the receipt on screen."""
    if getattr(order, "id", None) is None:
        return None
    from app.core.config import settings
    from app.modules.sales.public_receipt import receipt_token
    token = receipt_token(order.tenant_id, order.id)
    return f"{settings.API_PUBLIC_URL.rstrip('/')}/api/v1/public/receipts/{order.id}.pdf?t={token}", "Scan to download this receipt"


def _qr(url: str, size: float) -> Drawing:
    widget = QrCodeWidget(url, barLevel="M")
    x0, y0, x1, y1 = widget.getBounds()
    drawing = Drawing(size, size, transform=[size / (x1 - x0), 0, 0, size / (y1 - y0), 0, 0])
    drawing.add(widget)
    drawing.hAlign = "CENTER"
    return drawing


def _rows(pairs, st, width, strong=False, split=0.55) -> Table:
    data = [[Paragraph(escape(k), st["bold" if strong else "body"]), Paragraph(escape(v), st["rightbold" if strong else "right"])] for k, v in pairs]
    t = Table(data, colWidths=[width * split, width * (1 - split)])
    t.setStyle(TableStyle([("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                           ("TOPPADDING", (0, 0), (-1, -1), 0.6), ("BOTTOMPADDING", (0, 0), (-1, -1), 0.6), ("VALIGN", (0, 0), (-1, -1), "TOP")]))
    return t


def build_receipt(order, tenant, paper: str = "80mm", cashier: str | None = None, branch: str | None = None) -> bytes:
    page_w = PAPERS.get(paper, PAPERS["80mm"])
    sheet = paper == "A4"
    margin = (page_w - A4_COLUMN) / 2 if sheet else 4 * mm
    top = 18 * mm if sheet else margin
    width = page_w - 2 * margin - 12  # the page frame keeps 6 pt padding on each side
    st = _styles(page_w)
    currency = order.currency_code or getattr(tenant, "currency", None) or "RWF"
    money = lambda v: format_money(Decimal(str(v or 0)), currency)
    flow: list = []

    if getattr(tenant, "logo_url", None):
        logo = logo_flowable(tenant, 50 if sheet else min(34, width / mm), 22 if sheet else 14)
        if isinstance(logo, Image):  # the uploaded logo only; the coloured monogram fallback isn't printed on receipts
            logo.hAlign = "CENTER"
            flow += [logo, Spacer(1, 1.5 * mm)]
    flow.append(Paragraph(escape(business_name(tenant)), st["biz"]))
    flow += [Paragraph(escape(line), st["center"]) for line in business_contact_lines(tenant)]
    from app.core.text import title_case

    flow += [Spacer(1, 2 * mm), Paragraph("SALES RECEIPT", st["title"]), Spacer(1, 1.5 * mm)]

    when = ""
    if order.ordered_at:
        try:
            zone = ZoneInfo(getattr(tenant, "timezone", None) or "UTC")
        except (ZoneInfoNotFoundError, ValueError):
            zone = ZoneInfo("UTC")
        at = order.ordered_at if order.ordered_at.tzinfo else order.ordered_at.replace(tzinfo=UTC)
        when = at.astimezone(zone).strftime("%d %b %Y, %H:%M")  # the business's local time, as on the till
    meta = [("Receipt No.", order.order_number), ("Date & Time", when)]
    if branch:
        meta.append(("Branch", branch))  # the branch the sale (and its prices) belong to
    meta.append(("Customer", order.customer.name if order.customer else "Walk-in customer"))
    if order.customer and getattr(order.customer, "tin", None):
        meta.append(("Customer TIN", order.customer.tin))
    if cashier:
        meta.append(("Cashier", cashier))
    flow += [_rows(meta, st, width, strong=True, split=0.38), Spacer(1, 2.5 * mm)]

    # The products: # | Product Description | Qty | Unit Price | Total. Names in Title Case for print; the stored name is unchanged.
    plain = lambda v: format_money(Decimal(str(v or 0)), currency).replace(currency, "").strip()
    cell = lambda text, style: Paragraph(escape(text), st[style])
    narrow = paper == "58mm"
    rows = [[cell("#", "bold"), cell("Product Description", "bold"), cell("Qty", "rightbold"), cell("Unit Price", "rightbold"), cell("Total", "rightbold")]]
    for number, item in enumerate(order.items, start=1):
        name = title_case(item.product_name)
        if item.variant_attributes:
            name += " (" + ", ".join(title_case(str(v)) for v in item.variant_attributes.values() if v) + ")"
        if item.discount:
            name += f" · discount -{plain(item.discount)}"
        from app.modules.sales.service.invoice_pdf import sold_as
        qty_text, price = sold_as(item)  # a package line: "1 Bundle (30)" at the bundle's price
        line = Decimal(str(item.line_total)) if item.line_total is not None else \
            Decimal(str(item.unit_price)) * Decimal(str(item.quantity)) - Decimal(str(item.discount or 0))
        numbers = [cell(qty_text, "right"), cell(plain(price), "right"), cell(plain(line), "rightbold")]
        if narrow:  # 58mm: the name gets the full width on its own line, the figures go on the line below it
            rows += [[cell(str(number), "body"), cell(name, "bold"), "", "", ""], ["", "", *numbers]]
        else:
            rows.append([cell(str(number), "body"), cell(name, "bold"), *numbers])
    items = Table(rows, colWidths=[width * 0.07, width * 0.38, width * 0.12, width * 0.2, width * 0.23], repeatRows=1)
    style = [("LEFTPADDING", (0, 0), (-1, -1), 1), ("RIGHTPADDING", (0, 0), (-1, -1), 1), ("TOPPADDING", (0, 0), (-1, -1), 1.2),
             ("BOTTOMPADDING", (0, 0), (-1, -1), 1.2), ("VALIGN", (0, 0), (-1, -1), "TOP"), ("LINEBELOW", (0, 0), (-1, 0), 0.6, BLACK)]
    if narrow:
        for r in range(1, len(rows), 2):
            style += [("SPAN", (1, r), (4, r)), ("TOPPADDING", (0, r + 1), (-1, r + 1), 0)]
            if r + 1 < len(rows) - 1:
                style.append(("LINEBELOW", (0, r + 1), (-1, r + 1), 0.25, BLACK))
    else:
        style.append(("LINEBELOW", (0, 1), (-1, -2), 0.25, BLACK))
    items.setStyle(TableStyle(style))
    flow += [items, Spacer(1, 1.5 * mm)]

    flow.append(Spacer(1, 1.5 * mm))
    subtotal = order.original_subtotal if order.original_subtotal is not None else order.subtotal
    discount = order.total_discount if order.total_discount is not None else order.discount
    exclusive = bool(order.tax) and order.total > (Decimal(str(subtotal or 0)) - Decimal(str(discount or 0)) + Decimal("0.005"))
    totals = [("Subtotal (Excl. VAT)" if exclusive else "Subtotal (Incl. VAT)" if order.tax else "Subtotal", money(subtotal))]
    if discount:
        totals.append(("Discount", f"-{money(discount)}"))
        for offer in order.discount_details or []:
            if isinstance(offer, dict) and offer.get("amount"):
                totals.append((f"  {offer.get('name') or 'Offer'}", f"-{money(offer.get('amount'))}"))
    if order.tax:
        rates = {Decimal(str(i.tax_rate)).normalize() for i in order.items if getattr(i, "tax_rate", None) and getattr(i, "tax_amount", None)}
        label = f"VAT {next(iter(rates)):f}%" if len(rates) == 1 else "VAT"  # the rate when the sale has one
        totals.append((label if exclusive else f"{label} (included)", money(order.tax)))
    flow.append(_rows(totals, st, width, strong=True))
    settled = not (order.outstanding_balance and order.outstanding_balance > 0)
    taken = [p for p in order.payments or [] if not p.reversed_at]
    insured = any(p.payment_method == "insurance" for p in taken)
    total = Table([[Paragraph("TOTAL PAID" if settled and not insured else "TOTAL", st["total"]), Paragraph(escape(money(order.total)), st["totalright"])]],
                  colWidths=[width * 0.45, width * 0.55])
    total.setStyle(TableStyle([("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0), ("TOPPADDING", (0, 0), (-1, -1), 3)]))
    flow += [total, Spacer(1, 2 * mm)]

    pay = []
    if insured:  # the insurer's part, then what the customer paid
        pay += [("Insurance covers" if p.payment_method == "insurance" else f"Customer paid ({_method(p.payment_method)})", money(p.amount)) for p in taken]
    elif len(taken) > 1:
        for p in taken:
            pay.append((_method(p.payment_method), money(p.amount)))
    else:
        pay.append(("Payment Method", _method(order.payment_method)))
        if order.amount_tendered and Decimal(str(order.amount_tendered)) > Decimal(str(order.total or 0)):  # only when change was given
            pay.append(("Tendered", money(order.amount_tendered)))
    if not settled and not insured:
        pay.append(("Paid", money(order.amount_paid)))
    if order.outstanding_balance and order.outstanding_balance > 0:
        pay.append(("Balance due", money(order.outstanding_balance)))
        if order.due_date:
            pay.append(("Due date", order.due_date.strftime("%d %b %Y")))
    elif order.change_due:
        pay.append(("Change", money(order.change_due)))
    flow.append(_rows(pay, st, width, strong=True))
    target = receipt_qr_target(tenant, order)
    if target:
        url, caption = target
        flow += [Spacer(1, 3 * mm), _qr(url, 24 * mm), Paragraph(escape(caption), st["center"])]
    flow += [Spacer(1, 3 * mm), Paragraph(escape(f"Thank you for shopping with {(tenant.name or '').strip() or 'us'}!"), st["thanks"]),
             Paragraph("We look forward to seeing you again.", st["center"]),
             *([Paragraph(escape(f"Customer Care: {tenant.phone}"), st["center"])] if getattr(tenant, "phone", None) else []),
             Spacer(1, 2.5 * mm), Paragraph(POWERED_BY_MARKUP, st["powered"])]

    # Measure the content so the page is exactly as long as the receipt (thermal paper has no fixed length).
    height = A4[1] if sheet else margin * 2 + sum(f.wrap(width, 10_000)[1] + getattr(f, "spaceBefore", 0) for f in flow) + 6 * mm
    out = io.BytesIO()
    doc = SimpleDocTemplate(out, pagesize=(page_w, height), leftMargin=margin, rightMargin=margin, topMargin=top, bottomMargin=top,
                            title=f"Receipt {order.order_number} - {business_name(tenant)}", author=business_name(tenant))
    doc.build(flow)
    return out.getvalue()


async def generate_order_receipt_pdf(db: AsyncSession, tenant_id: uuid.UUID, order_id: uuid.UUID, paper: str = "80mm") -> tuple[str, bytes]:
    from app.modules.sales.service.order import get_order
    from app.modules.tenants.models import User
    from app.modules.tenants.repository import TenantRepository

    order = await get_order(db, tenant_id, order_id)
    tenant = await TenantRepository(db).get(tenant_id)
    cashier = order.salesperson_name
    if not cashier and order.created_by:
        user = await db.get(User, order.created_by)
        cashier = user.full_name if user and user.tenant_id == tenant_id else None
    branch = None
    if getattr(order, "branch_id", None):
        from app.modules.tenants.models import Branch
        found = await db.get(Branch, order.branch_id)
        branch = found.name if found is not None and found.tenant_id == tenant_id else None
    # built in a worker thread: generating the file is CPU work and must not hold up other people's requests
    pdf = await asyncio.to_thread(build_receipt, order, tenant, paper, cashier, branch)
    from app.modules.sales.service.document_words import file_name

    return file_name("Receipt", order.order_number), pdf
