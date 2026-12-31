"""The Expiry report: a pharmacy's expired and soon expiring batches as a PDF, in the same style as the stock valuation report."""
import asyncio
import io
import uuid
from typing import Any
from xml.sax.saxutils import escape as esc

from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.platypus import HRFlowable, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.brand_pdf import brand_color, business_name, draw_brand_band
from app.core.cost_visibility import can_see_costs
from app.core.filenames import document_filename, period_label
from app.modules.inventory.service import export as pdf
from app.modules.inventory.service import lot_control, lots

TITLES = {"watch": "Expired and expiring within 90 days", "soon": "Expiring within 90 days", "30": "Expiring within 30 days", "60": "Expiring in 31 to 60 days",
          "90": "Expiring in 61 to 90 days", "expired": "Expired batches"}
MOST = 5000


def left_words(days: int | None) -> str:
    if days is None:
        return "No date"
    if days < 0:
        return f"Expired {-days} {'day' if days == -1 else 'days'} ago"
    return "Expires today" if days == 0 else f"{days} {'day' if days == 1 else 'days'} left"


async def build(db: AsyncSession, user: Any, branch_id: uuid.UUID | None, window: str) -> tuple[str, bytes]:
    rows, total = await lot_control.list_lots(db, user, branch_id=branch_id, limit=MOST, window=window)
    tenant = await pdf._load_tenant(db, user.tenant_id)
    today = await lots.business_today(db, user.tenant_id)
    pdf._register_fonts()
    content = await asyncio.to_thread(_draw, rows, total, tenant, today, TITLES[window], can_see_costs(user))
    return document_filename(tenant.name, "Expiry Report", "pdf", period=period_label(None, today)), content


def _draw(rows: list[dict], total: int, tenant, today, title: str, costs: bool) -> bytes:
    styles, buf, wide = pdf._styles(), io.BytesIO(), pdf.CONTENT_W
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=pdf.MARGIN, rightMargin=pdf.MARGIN, topMargin=pdf.MARGIN, bottomMargin=18 * mm,
                            title=f"Expiry report - {tenant.name or 'Company'}", author=business_name(tenant))
    name = [[Paragraph(esc(tenant.name or "Company Name"), styles["company"])], *[[Paragraph(esc(line), styles["contact"])] for line in pdf._tenant_contact_lines(tenant)]]
    head = Table([[pdf._logo_flowable(tenant) or "", Table(name, colWidths=[wide - 60 * mm])]], colWidths=[60 * mm, wide - 60 * mm], hAlign="LEFT")
    head.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0)]))
    worth = sum(r["cost_value"] for r in rows)
    flow: list = [head, Spacer(1, 4 * mm), HRFlowable(width="100%", thickness=1.2, color=pdf.ACCENT), Spacer(1, 6 * mm), Paragraph("Expiry report", styles["title"]),
                  Spacer(1, 2 * mm), Paragraph(f"{title} · {today:%d %b %Y} · {total} {'batch' if total == 1 else 'batches'}" + (f" · {pdf._fmt_money(worth)} at cost" if costs and total == len(rows) else ""),
                                               styles["subtitle"]), Spacer(1, 4 * mm)]
    header, shares = ["Medicine", "Batch", "Expiry date", "Time left", "Quantity", "Branch"], [0.25, 0.14, 0.14, 0.17, 0.13, 0.17]
    if costs:
        header, shares = [*header, "Value at cost"], [0.20, 0.12, 0.14, 0.16, 0.12, 0.12, 0.14]
    body = []
    for r in rows:
        quantity = f"{r['remaining'] + r['on_hold']:g}"
        where = (r["branch_name"] or "All branches") + (" (quarantined)" if r["on_hold"] and not r["remaining"] else "")
        line = [Paragraph(esc(r["product_name"]), styles["cell_bold"]), Paragraph(esc(r["batch_number"]), styles["cell"]),
                Paragraph(f"{r['expiry_date']:%d %b %Y}" if r["expiry_date"] else "", styles["cell"]), Paragraph(left_words(r["days_left"]), styles["cell"]),
                Paragraph(quantity, styles["cell_right"]), Paragraph(esc(where), styles["cell"])]
        body.append([*line, Paragraph(pdf._fmt_money(r["cost_value"]), styles["cell_right"])] if costs else line)
    flow.append(pdf._data_table(header, body, [wide * s for s in shares], styles) if body else Paragraph("No batches to show.", styles["subtitle"]))
    if total > len(rows):
        flow += [Spacer(1, 3 * mm), Paragraph(f"Only the first {len(rows)} of {total} batches are listed.", styles["note"])]

    def footer(canvas, page):
        canvas.saveState()
        draw_brand_band(canvas, pdf.PAGE_W, A4[1], brand_color(tenant))
        canvas.setFont(pdf.FONT, 7.5)
        canvas.setFillColor(pdf.MUTED)
        canvas.drawString(pdf.MARGIN, 10 * mm, f"{business_name(tenant)} · Expiry report")
        canvas.drawRightString(pdf.PAGE_W - pdf.MARGIN, 10 * mm, f"Page {page.page}")
        canvas.restoreState()

    doc.build(flow, onFirstPage=footer, onLaterPages=footer)
    return buf.getvalue()
