"""The A4 invoice / order document as a PDF: the business's colour band, the facts strip, bill-to and from, the lines, the amount in
words, VAT, how to pay, the totals with what was paid and what is still due, a status stamp, signature lines and the closing.

The same document as the screen (frontend/src/components/accounting/InvoiceDocument.tsx): change one, change the other. Nothing is
printed that the business or the sale doesn't have: an empty field leaves no line. There is no QR code or fiscal (EBM/VFD) number:
those are only issued by a certified tax device, and printing them would make the document claim a verification it never had."""
import io
from xml.sax.saxutils import escape as esc

from reportlab.graphics.barcode import createBarcodeDrawing
from reportlab.graphics.shapes import Circle, Drawing, Group, Rect, String
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.platypus import (
    Flowable,
    Image,
    KeepTogether,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from app.core.amount_words import amount_in_words
from app.core.brand_pdf import POWERED_BY_MARKUP, business_name, logo_flowable
from app.modules.sales.service import invoice_pdf as base
from app.modules.sales.service.document_words import sale_document

PAGE_W, PAGE_H = A4
MARGIN = 14 * mm
CONTENT_W = PAGE_W - 2 * MARGIN
BAND_H = 30 * mm
DEFAULT_BRAND = "#15803D"  # Pesaa green, when the business hasn't chosen a colour
INK = colors.HexColor("#111827")
MUTED = colors.HexColor("#6b7280")
LINE = colors.HexColor("#e5e7eb")
ZEBRA = colors.HexColor("#f8faf9")
GREEN = colors.HexColor("#15803D")
AMBER, AMBER_BG, AMBER_LINE = colors.HexColor("#B45309"), colors.HexColor("#FFFBEB"), colors.HexColor("#FCD34D")
RED, RED_BG, RED_LINE = colors.HexColor("#B91C1C"), colors.HexColor("#FEF2F2"), colors.HexColor("#FCA5A5")


def brand_of(tenant) -> colors.Color:
    value = (getattr(tenant, "brand_color", None) or "").strip()
    try:
        return colors.HexColor(value if value.startswith("#") and len(value) == 7 else DEFAULT_BRAND)
    except ValueError:
        return colors.HexColor(DEFAULT_BRAND)


def on_brand(c: colors.Color) -> colors.Color:
    """White text on a dark brand colour, near-black on a light one, so the band is always readable."""
    lum = 0.2126 * c.red + 0.7152 * c.green + 0.0722 * c.blue
    return colors.white if lum < 0.6 else INK


def tint(c: colors.Color, amount: float = 0.08) -> colors.Color:
    return colors.Color(1 - (1 - c.red) * amount, 1 - (1 - c.green) * amount, 1 - (1 - c.blue) * amount)


def payment_state(order) -> str:
    """paid | part | credit | void | open — what the stamp, the status line and the balance box say."""
    if order.status == "Cancelled":
        return "void"
    if order.status != "Completed":
        return "open"
    return {"Paid": "paid", "PartiallyPaid": "part"}.get(order.payment_status, "credit")


STATUS_TEXT = {"paid": "Paid in full", "part": "Part paid", "credit": "Unpaid · on credit", "void": "Void"}
STAMP_TEXT = {"paid": "PAID", "part": "PART PAID", "credit": "ON CREDIT", "void": "VOID"}


def _ps(size=8.5, bold=False, color=INK, align=0, leading=None):
    from reportlab.lib.styles import ParagraphStyle
    return ParagraphStyle("p", fontName=base.FONT_BOLD if bold else base.FONT, fontSize=size, leading=leading or size * 1.35, textColor=color, alignment=align)


def _day(value) -> str:
    return value.strftime("%d %b %Y") if value else ""


def _box(rows, widths, style=()):
    t = Table(rows, colWidths=widths)
    t.setStyle(TableStyle([("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0), ("TOPPADDING", (0, 0), (-1, -1), 0),
                           ("BOTTOMPADDING", (0, 0), (-1, -1), 0), ("VALIGN", (0, 0), (-1, -1), "TOP"), *style]))
    return t


class Stamp(Flowable):
    """The status stamp: the word in a rounded outline, tilted like an ink stamp."""

    def __init__(self, text: str, color: colors.Color):
        super().__init__()
        self.text, self.color = text, color
        self.w = pdfmetrics.stringWidth(text, base.FONT_BOLD, 13) + 14 * mm * 0.6 + 12
        self.width, self.height = self.w + 10, 16 * mm

    def wrap(self, *_):
        return self.width, self.height

    def draw(self):
        d = Drawing(self.width, self.height)
        g = Group(Rect(0, 0, self.w, 9 * mm, rx=4, ry=4, strokeColor=self.color, strokeWidth=1.6, fillColor=None),
                  String(self.w / 2, 3 * mm, self.text, fontName=base.FONT_BOLD, fontSize=13, fillColor=self.color, textAnchor="middle"))
        g.translate(4, 4 * mm)
        g.rotate(-8)
        d.add(g)
        d.drawOn(self.canv, 0, 0)


def _header(order, tenant, brand, ink, title) -> list:
    """Logo, the business and its address line on the colour band; the document's title and number on the right."""
    name = business_name(tenant)
    initials = "".join(w[0] for w in (name or "•").split()[:2]).upper() or "•"
    uploaded = logo_flowable(tenant, 11, 11)
    if isinstance(uploaded, Image):  # the business's own logo, on a white tile so it reads on any band colour
        logo = _box([[uploaded]], [13 * mm], [("BACKGROUND", (0, 0), (-1, -1), colors.white), ("ROUNDEDCORNERS", [4, 4, 4, 4]),
                                              ("LEFTPADDING", (0, 0), (-1, -1), 3), ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3)])
    else:  # no logo: its initials in a white circle
        logo = Drawing(13 * mm, 13 * mm)
        logo.add(Circle(6.5 * mm, 6.5 * mm, 6.5 * mm, fillColor=colors.white, strokeColor=None))
        logo.add(String(6.5 * mm, 4.8 * mm, initials, fontName=base.FONT_BOLD, fontSize=12, fillColor=brand, textAnchor="middle"))
    place = [x for x in (getattr(tenant, "address", None), ", ".join(x for x in (getattr(tenant, "city", None), getattr(tenant, "country", None)) if x)) if x]
    ids = [f"TIN {tenant.tin}" if getattr(tenant, "tin", None) else "", f"VAT No {tenant.vat_number}" if getattr(tenant, "vat_enabled", False) and getattr(tenant, "vat_number", None) else ""]
    sub = " · ".join(x for x in [*place, *ids] if x)
    left = _box([[logo, _box([[Paragraph(esc(name.upper()), _ps(12.5, True, ink, leading=15))], [Paragraph(esc(sub), _ps(7.5, color=ink, leading=10))]], [CONTENT_W * 0.6 - 17 * mm])]],
                [17 * mm, CONTENT_W * 0.6 - 17 * mm], [("VALIGN", (0, 0), (-1, -1), "MIDDLE")])
    right = _box([[Paragraph(esc(title.upper()), _ps(21, False, ink, 2, 24))],
                  [Paragraph(f'<font size="7.5">{esc(title)} no.</font>&nbsp;&nbsp;<b>{esc(order.order_number)}</b>', _ps(9, False, ink, 2))]], [CONTENT_W * 0.4])
    return [_box([[left, right]], [CONTENT_W * 0.6, CONTENT_W * 0.4], [("VALIGN", (0, 0), (-1, -1), "MIDDLE")]), Spacer(1, 11 * mm)]


def _facts(order, date_label, state, owing) -> list:
    """The strip under the band: date, how it was paid or when it is due, branch, references and status."""
    cells = [(date_label, _day(order.ordered_at))]
    if owing and order.due_date:
        cells.append(("Due date", _day(order.due_date)))
    elif order.payment_method:
        cells.append(("Payment", base._method(order.payment_method)))
    if getattr(order, "branch_name", None):
        cells.append(("Branch", order.branch_name))
    if getattr(order, "sales_order_number", None):
        cells.append(("Order ref.", order.sales_order_number))
    if getattr(order, "quotation_number", None):
        cells.append(("Quotation ref.", order.quotation_number))
    status_color = {"paid": GREEN, "part": AMBER, "credit": RED, "void": RED}.get(state, MUTED)
    status = STATUS_TEXT.get(state, order.status) + (" · overdue" if getattr(order, "is_overdue", False) and state in ("part", "credit") else "")
    cells.append(("Status", f'<font color="{status_color.hexval().replace("0x", "#")}">●</font>&nbsp;{esc(status)}'))
    w = CONTENT_W / len(cells)
    row = [_box([[Paragraph(esc(k.upper()), _ps(6.3, True, MUTED))], [Spacer(1, 1)], [Paragraph(v if k == "Status" else esc(v), _ps(8.3, True, status_color if k == "Status" else INK))]], [w - 16])
           for k, v in cells]
    t = Table([row], colWidths=[w] * len(cells))
    t.setStyle(TableStyle([("BOX", (0, 0), (-1, -1), 0.6, LINE), ("LINEAFTER", (0, 0), (-2, -1), 0.6, LINE), ("ROUNDEDCORNERS", [5, 5, 5, 5]),
                           ("LEFTPADDING", (0, 0), (-1, -1), 8), ("TOPPADDING", (0, 0), (-1, -1), 6), ("BOTTOMPADDING", (0, 0), (-1, -1), 6)]))
    return [t, Spacer(1, 5 * mm)]


def _parties(order, tenant, brand) -> list:
    half = (CONTENT_W - 5 * mm) / 2
    bill = [[Paragraph("BILL TO", _ps(6.5, True, brand))], [Spacer(1, 2)]]
    c = order.customer
    if c:
        bill.append([Paragraph(esc(c.name), _ps(10, True))])
        for line in (c.address, f"Tel {c.phone}" if c.phone else "", c.email, f"TIN {c.tin}" if getattr(c, "tin", None) else ""):
            if line:
                bill.append([Paragraph(esc(line), _ps(8, color=INK))])
    else:
        bill.append([Paragraph("Walk-in customer", _ps(10, True))])
    frm = [[Paragraph("FROM", _ps(6.5, True, brand))], [Spacer(1, 2)]]
    for line in (f"Tel {tenant.phone}" if getattr(tenant, "phone", None) else "", getattr(tenant, "email", None), getattr(tenant, "website", None)):
        if line:
            frm.append([Paragraph(esc(line), _ps(8, color=INK))])
    if order.salesperson_name:
        frm.append([Paragraph(f"Served by <b>{esc(order.salesperson_name)}</b>", _ps(8, color=INK))])
    pad = [("LEFTPADDING", (0, 0), (-1, -1), 9), ("RIGHTPADDING", (0, 0), (-1, -1), 9), ("TOPPADDING", (0, 0), (0, 0), 8), ("BOTTOMPADDING", (0, -1), (-1, -1), 8), ("ROUNDEDCORNERS", [5, 5, 5, 5])]
    left = _box(bill, [half], [("BACKGROUND", (0, 0), (-1, -1), tint(brand)), *pad])
    right = _box(frm, [half], [("BOX", (0, 0), (-1, -1), 0.6, LINE), *pad])
    return [_box([[left, Spacer(5 * mm, 1), right]], [half, 5 * mm, half]), Spacer(1, 5 * mm)]


def _lines(order, brand, ink, m, inclusive) -> list:
    items = order.items
    show_unit = any(getattr(i, "unit", None) for i in items)
    show_disc = any((i.discount or 0) > 0 for i in items)
    show_vat = any(i.tax_treatment in base.TREATMENT_LABELS for i in items)
    cols = [("#", 8 * mm, 1), ("DESCRIPTION", None, 0), ("QTY", 13 * mm, 2)]
    if show_unit:
        cols.append(("UNIT", 14 * mm, 0))
    cols.append(("UNIT PRICE", 25 * mm, 2))
    if show_disc:
        cols.append(("DISCOUNT", 20 * mm, 2))
    if show_vat:
        cols.append(("VAT", 14 * mm, 1))
    cols.append(("AMOUNT", 27 * mm, 2))
    fixed = sum(w for _, w, _ in cols if w)
    widths = [w or CONTENT_W - fixed for _, w, _ in cols]
    rows = [[Paragraph(n, _ps(6.8, True, ink, a)) for n, _, a in cols]]
    for n, i in enumerate(items, 1):
        desc = [[Paragraph(esc(i.product_name), _ps(8.5))]]
        extra = " · ".join(x for x in (i.sku, base._variant_text(getattr(i, "variant_attributes", None))) if x)
        if extra:
            desc.append([Paragraph(esc(extra), _ps(6.8, color=MUTED))])
        qty_text, price = base.sold_as(i)
        row = [Paragraph(str(n), _ps(8, color=MUTED, align=1)), _box(desc, [widths[1] - 8]), Paragraph(esc(qty_text), _ps(8.5, align=2))]
        if show_unit:
            row.append(Paragraph(esc(getattr(i, "unit", None) or ""), _ps(8, color=MUTED)))
        row.append(Paragraph(m(price), _ps(8.5, align=2)))
        if show_disc:
            row.append(Paragraph(m(i.discount) if i.discount else "—", _ps(8.5, color=MUTED, align=2)))
        if show_vat:
            row.append(Paragraph(esc(base._tax_label(i)) or "—", _ps(7, color=MUTED, align=1)))
        row.append(Paragraph(m(i.line_total), _ps(8.5, True, align=2)))
        rows.append(row)
    t = Table(rows, colWidths=widths, repeatRows=1)
    style = [("BACKGROUND", (0, 0), (-1, 0), brand), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
             ("TOPPADDING", (0, 0), (-1, -1), 5), ("BOTTOMPADDING", (0, 0), (-1, -1), 5), ("LEFTPADDING", (0, 0), (-1, -1), 5), ("RIGHTPADDING", (0, 0), (-1, -1), 5),
             ("LINEBELOW", (0, 1), (-1, -1), 0.4, LINE)]
    style += [("BACKGROUND", (0, r), (-1, r), ZEBRA) for r in range(2, len(rows), 2)]
    t.setStyle(TableStyle(style))
    units = sum(float(i.quantity) for i in items)
    vat_rates = sorted({f"{float(i.tax_rate or 0):g}%" for i in items if i.tax_treatment == "standard"})
    note = f"Amounts in {order.currency_code or ''}".strip()
    if show_vat:
        note += f" · prices {'include' if inclusive else 'exclude'} VAT" + (f" {', '.join(vat_rates)}" if vat_rates else "")
    under = _box([[Paragraph(f"{len(items)} item{'s' if len(items) != 1 else ''} · {units:g} units", _ps(7, color=MUTED)), Paragraph(esc(note), _ps(7, color=MUTED, align=2))]],
                 [CONTENT_W / 2, CONTENT_W / 2], [("TOPPADDING", (0, 0), (-1, -1), 3)])
    return [t, under, Spacer(1, 5 * mm)]


def build(order, tenant) -> bytes:
    base._register_fonts()
    brand, base_currency = brand_of(tenant), tenant.currency or "USD"
    ink = on_brand(brand)
    currency = order.currency_code or base_currency
    m = lambda v: base._fmt_money(v, currency)
    title, date_label = sale_document(order.order_number)
    state = payment_state(order)
    owing = order.status == "Completed" and order.outstanding_balance > 0
    inclusive = base._inclusive(tenant)
    issuer = business_name(tenant)

    flow: list = _header(order, tenant, brand, ink, title)
    flow += _facts(order, date_label, state, owing)
    flow += _parties(order, tenant, brand)
    flow += _lines(order, brand, ink, m, inclusive)

    side_w, tot_w = CONTENT_W - 78 * mm - 8 * mm, 78 * mm
    cap = lambda t: Paragraph(esc(t), _ps(6.5, True, brand))
    # ── Left: amount in words, VAT summary, how to pay, notes
    side: list = [[_box([[Paragraph("AMOUNT IN WORDS", _ps(6.5, True, MUTED))], [Spacer(1, 2)], [Paragraph(esc(amount_in_words(order.total, currency)), _ps(8.5, True))]],
                        [side_w], [("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#f3f4f6")), ("LEFTPADDING", (0, 0), (-1, -1), 8), ("RIGHTPADDING", (0, 0), (-1, -1), 8),
                                   ("TOPPADDING", (0, 0), (0, 0), 7), ("BOTTOMPADDING", (0, -1), (-1, -1), 7), ("ROUNDEDCORNERS", [5, 5, 5, 5])])], [Spacer(1, 4 * mm)]]
    vat_rows = base._vat_summary(order)
    if vat_rows and (order.tax > 0 or len(vat_rows) > 1):
        vt = [[Paragraph("Rate", _ps(7, color=MUTED)), Paragraph("Net amount", _ps(7, color=MUTED, align=2)), Paragraph("VAT", _ps(7, color=MUTED, align=2))]]
        vt += [[Paragraph(esc(n), _ps(8)), Paragraph(m(b), _ps(8, align=2)), Paragraph(m(t) if n != "Exempt" else "—", _ps(8, align=2))] for n, b, t in vat_rows]
        side += [[cap("VAT SUMMARY")], [_box(vt, [side_w * 0.4, side_w * 0.33, side_w * 0.27], [("TOPPADDING", (0, 0), (-1, -1), 2), ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
                                                                                              ("LINEBELOW", (0, 0), (-1, 0), 0.5, LINE)])], [Spacer(1, 4 * mm)]]
    pay = []
    if owing:
        by = f" by <b>{_day(order.due_date)}</b>" if order.due_date else ""
        pay.append(f"Please pay {'the balance of' if order.amount_paid else ''} <b>{esc(m(order.outstanding_balance))}</b>{by}.".replace("pay  ", "pay "))
    pay += [esc(line) for line in (getattr(tenant, "quotation_terms", None) or "").splitlines() if line.strip()]
    if owing or pay:
        pay.append(f"Use <b>{esc(order.order_number)}</b> as the payment reference.")
    if pay:
        side += [[cap("HOW TO PAY")], *[[Paragraph(p, _ps(8))] for p in pay], [Spacer(1, 4 * mm)]]
    note = base.customer_note(order.notes)
    if note:
        side += [[cap("NOTES")], [Paragraph(esc(note), _ps(8))]]

    # ── Right: amounts, the total, what was paid and what is still due, then the stamp
    row = lambda k, v, st=None: [Paragraph(esc(k), _ps(8.3, color=MUTED)), Paragraph(v, st or _ps(8.3, align=2))]
    tot = []
    if order.discount > 0:
        tot += [row("Subtotal", m(order.subtotal)), row("Discount", f"− {m(order.discount)}")]
    if order.tax > 0 or any(i.tax_treatment in base.TREATMENT_LABELS for i in order.items):
        tot += [row("Amount excl. VAT", m(round(order.total - order.tax, 2))), row("VAT (included)" if inclusive else "VAT", m(order.tax))]
    right: list = []
    if tot:
        right += [[_box(tot, [tot_w * 0.5, tot_w * 0.5], [("TOPPADDING", (0, 0), (-1, -1), 2), ("BOTTOMPADDING", (0, 0), (-1, -1), 2)])], [Spacer(1, 2 * mm)]]
    right += [[_box([[Paragraph("TOTAL", _ps(8.5, True, ink)), Paragraph(esc(m(order.total)), _ps(13, True, ink, 2, 16))]], [tot_w * 0.35, tot_w * 0.65],
                    [("BACKGROUND", (0, 0), (-1, -1), brand), ("ROUNDEDCORNERS", [5, 5, 5, 5]), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                     ("LEFTPADDING", (0, 0), (-1, -1), 9), ("RIGHTPADDING", (0, 0), (-1, -1), 9), ("TOPPADDING", (0, 0), (-1, -1), 8), ("BOTTOMPADDING", (0, 0), (-1, -1), 8)])],
              [Spacer(1, 2.5 * mm)]]
    if currency != base_currency and order.base_total is not None and order.exchange_rate is not None:
        right += [[_box([row(f"In {base_currency}", base._fmt_money(order.base_total, base_currency)),
                         row("Exchange rate", esc(f"1 {currency} = {base.format_money(order.exchange_rate, base_currency)}"))], [tot_w * 0.5, tot_w * 0.5])], [Spacer(1, 2.5 * mm)]]
    if order.status == "Completed":
        received = [p for p in order.payments if p.status != "Reversed"]
        lines = []
        if state == "credit" and order.due_date and order.ordered_at:
            days = (order.due_date - (order.ordered_at.date() if hasattr(order.ordered_at, "date") else order.ordered_at)).days
            lines.append(row("Terms", f"<b>{days} days credit</b>" if days > 0 else "<b>Due on receipt</b>"))
        if getattr(order, "approved_by_name", None):
            lines.append(row("Credit approved by", f"<b>{esc(order.approved_by_name)}</b>"))
        for p in received:
            label = " · ".join(x for x in ("Paid", base._method(p.payment_method), _day(p.paid_at), f"ref. {p.reference_number}" if p.reference_number else "") if x)
            lines.append(row(label, m(p.amount)))
        if len(received) > 1 or (received and owing) or state == "credit":
            lines.append(row("Paid so far" if owing else "Total paid", f"<b>{esc(m(order.amount_paid))}</b>"))
        if not owing:
            lines.append(row("Balance due", f'<font color="#15803D"><b>{esc(m(0))}</b></font>'))
        if lines:
            right += [[_box(lines, [tot_w * 0.64, tot_w * 0.36], [("BOX", (0, 0), (-1, -1), 0.6, LINE), ("ROUNDEDCORNERS", [5, 5, 5, 5]),
                                                                  ("LEFTPADDING", (0, 0), (-1, -1), 8), ("RIGHTPADDING", (0, 0), (-1, -1), 8),
                                                                  ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
                                                                  ("TOPPADDING", (0, 0), (-1, 0), 7), ("BOTTOMPADDING", (0, -1), (-1, -1), 7)])], [Spacer(1, 2.5 * mm)]]
        if owing:
            fg, bg, line = (AMBER, AMBER_BG, AMBER_LINE) if state == "part" else (RED, RED_BG, RED_LINE)
            label = "BALANCE DUE" if order.amount_paid else "AMOUNT DUE"
            sub = f"by {_day(order.due_date)}" if order.due_date else ""
            right += [[_box([[_box([[Paragraph(label, _ps(7, True, fg))], [Paragraph(esc(sub), _ps(7, color=fg))]], [tot_w * 0.45]),
                              Paragraph(esc(m(order.outstanding_balance)), _ps(12, True, fg, 2, 15))]], [tot_w * 0.45, tot_w * 0.55],
                            [("BACKGROUND", (0, 0), (-1, -1), bg), ("BOX", (0, 0), (-1, -1), 0.8, line), ("ROUNDEDCORNERS", [5, 5, 5, 5]), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                             ("LEFTPADDING", (0, 0), (-1, -1), 9), ("RIGHTPADDING", (0, 0), (-1, -1), 9), ("TOPPADDING", (0, 0), (-1, -1), 7), ("BOTTOMPADDING", (0, 0), (-1, -1), 7)])]]
    if state in STAMP_TEXT:
        stamp_color = {"paid": GREEN, "part": AMBER, "credit": RED, "void": RED}[state]
        text = "OVERDUE" if state in ("part", "credit") and getattr(order, "is_overdue", False) else STAMP_TEXT[state]
        s = Stamp(text, stamp_color)
        right += [[Spacer(1, 2 * mm)], [_box([[Spacer(tot_w - s.width, 1), s]], [tot_w - s.width, s.width])]]
    flow.append(_box([[_box(side, [side_w]), Spacer(8 * mm, 1), _box(right, [tot_w])]], [side_w, 8 * mm, tot_w]))

    # ── Signatures and the closing
    half = (CONTENT_W - 12 * mm) / 2
    sign = lambda t: _box([[Spacer(1, 12 * mm)], [Paragraph(esc(t), _ps(7.5, color=MUTED))]], [half], [("LINEBELOW", (0, 0), (-1, 0), 0.6, colors.HexColor("#9ca3af")), ("TOPPADDING", (0, 1), (-1, 1), 3)])
    # Signed when the goods are handed over: the customer confirms receipt, the business confirms the sale
    flow += [Spacer(1, 9 * mm), _box([[sign("Customer signature"), Spacer(12 * mm, 1), sign(f"Authorised signature · {issuer}")]], [half, 12 * mm, half]), Spacer(1, 9 * mm)]
    phone = getattr(tenant, "phone", None)
    closing = [[Paragraph(esc(f"Thank you for doing business with {(issuer or '').strip() or 'us'}!"), _ps(9.5, True, brand))]]
    if phone:
        closing.append([Paragraph(esc(f"Questions? Call {phone}."), _ps(7.5, color=MUTED))])
    # The order number as a scannable Code 128 barcode (scan it at the till or in Sales to find the sale), above "Powered by Pesaa"
    code = createBarcodeDrawing("Code128", value=order.order_number, barHeight=9 * mm, barWidth=0.3 * mm, humanReadable=False)
    number = Paragraph(f'<font name="{base.FONT_MONO}">{esc(order.order_number)}</font>', _ps(7.5, color=INK, align=2))
    tag = _box([[code], [Spacer(1, 1.5)], [number], [Paragraph(POWERED_BY_MARKUP, _ps(7, color=MUTED, align=2))]], [CONTENT_W * 0.3], [("ALIGN", (0, 0), (-1, -1), "RIGHT")])
    flow.append(KeepTogether([_box([[_box(closing, [CONTENT_W * 0.7]), tag]], [CONTENT_W * 0.7, CONTENT_W * 0.3],
                                   [("LINEABOVE", (0, 0), (-1, 0), 1.2, brand), ("TOPPADDING", (0, 0), (-1, 0), 6), ("VALIGN", (0, 0), (-1, -1), "BOTTOM")])]))

    def band(canvas, doc):
        canvas.saveState()
        canvas.setFillColor(brand)
        if doc.page == 1:
            canvas.rect(0, PAGE_H - BAND_H, PAGE_W, BAND_H, stroke=0, fill=1)
        else:
            canvas.rect(0, PAGE_H - 2 * mm, PAGE_W, 2 * mm, stroke=0, fill=1)
        canvas.restoreState()

    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=MARGIN, rightMargin=MARGIN, topMargin=8 * mm, bottomMargin=14 * mm,
                            title=f"{title} {order.order_number} — {issuer}", author=issuer)
    doc.build(flow, onFirstPage=band, onLaterPages=band)
    return buf.getvalue()

