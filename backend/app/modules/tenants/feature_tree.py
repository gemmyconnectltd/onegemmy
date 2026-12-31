"""Submodules and features inside each module, and the routes each feature covers.

A module (``feature_flags``) is what plans sell and what a business switches on. Inside it, optional capabilities can be
switched off on their own, by Pesaa for every business or for one business, without touching the module or any data.
Only optional capabilities are listed: a module's core screens (products, sales orders, journal) go with the module.

Paths are matched on the path after ``/api/v1/tenants`` at a segment boundary. A switched-off feature stays readable,
so history can always be reconciled; it only refuses new writes. The migration that creates ``module_features`` seeds
these same rows; a key added here later needs a migration that inserts its row (until then it counts as on).
"""
from dataclasses import dataclass


@dataclass(frozen=True)
class Node:
    key: str
    module: str
    name: str
    description: str
    parent: str | None = None  # a submodule key
    paths: tuple[str, ...] = ()  # only features carry routes; a submodule switches all of its features
    # Recognised from what a request sends or which screen is open rather than from its route (see sale_paths): the
    # till's sales all go to POST /sales/orders, and several report tabs share one API, so their parts are told apart
    # there instead of by the route.
    virtual: bool = False

    @property
    def level(self) -> str:
        return "feature" if self.paths else "submodule"


TREE: tuple[Node, ...] = (
    Node("inventory.stock_control", "inventory", "Stock control", "Moving and counting stock"),
    Node("inventory.transfers", "inventory", "Stock transfers", "Move stock between warehouses and branches",
         "inventory.stock_control", ("/inventory/transfers",)),
    Node("inventory.stock_counts", "inventory", "Stock counts", "Count stock and post the differences",
         "inventory.stock_control", ("/inventory/stock-counts",)),
    Node("inventory.traceability", "inventory", "Traceability", "Follow individual units and lots"),
    Node("inventory.batches", "inventory", "Batch tracking", "Lots with expiry dates",
         "inventory.traceability", ("/inventory/batches",)),
    Node("inventory.serials", "inventory", "Serial numbers", "Track each unit by its serial number",
         "inventory.traceability", ("/inventory/serials",)),
    Node("inventory.warranty", "inventory", "Warranty", "Warranty records for sold units",
         "inventory.traceability", ("/inventory/warranty",)),
    Node("inventory.catalogue_extras", "inventory", "Catalogue extras", "Optional product catalogue tools"),
    Node("inventory.brands", "inventory", "Brands", "Group products by brand",
         "inventory.catalogue_extras", ("/inventory/brands",)),
    Node("inventory.markdowns", "inventory", "Markdowns", "Reduce prices of slow or damaged stock",
         "inventory.catalogue_extras", ("/inventory/markdowns",)),
    Node("sales.quotations", "sales", "Quotations", "Send quotations and convert them to sales",
         paths=("/sales/quotations",)),
    Node("sales.returns", "sales", "Sales returns", "Take back sold items and refund", paths=("/sales/returns",)),
    Node("sales.targets", "sales", "Sales targets", "Targets for the team and each seller", paths=("/sales/targets",)),
    Node("sales.deals", "sales", "Deals", "Track deals before they become sales", paths=("/sales/deals",)),
    Node("procurement.requisitions", "procurement", "Purchase requests", "Staff request what should be bought",
         paths=("/procurement/requisitions",)),
    Node("procurement.supplier_bills", "procurement", "Supplier bills", "Record and pay supplier bills",
         paths=("/procurement/supplier-bills",)),
    Node("procurement.purchase_returns", "procurement", "Purchase returns", "Send goods back to suppliers",
         paths=("/procurement/purchase-returns",)),
    Node("accounting.budgets", "accounting", "Budgets", "Plan spending and compare it with actuals",
         paths=("/accounting/budgets",)),
    Node("hr.attendance", "hr", "Attendance", "Clock-in records and timesheets", paths=("/hr/attendance",)),
    Node("hr.leave", "hr", "Leave", "Leave requests and balances", paths=("/hr/leave",)),
    Node("hr.payroll", "hr", "Payroll", "Pay runs and payslips", paths=("/hr/payroll",)),
    Node("hr.recruitment", "hr", "Recruitment", "Applicants and hiring", paths=("/hr/applicants",)),
    Node("crm.campaigns", "crm", "Campaigns", "Customer campaigns and emails", paths=("/crm/campaigns", "/crm/emails")),
    # Parts added with the full feature controls (migration f1b7d2e9a405). Expenses and Debt Management are served by the
    # accounting router, so their parts sit under the accounting module.
    Node("accounting.recurring_expenses", "accounting", "Recurring expenses", "Expenses that repeat on a schedule",
         paths=("/expense-management/recurring",)),
    Node("accounting.debt_reminders", "accounting", "Debt reminders & statements", "Remind customers and send statements",
         paths=("/debts/receivable/remind", "/debts/receivable/statement")),
    Node("services.staff_commissions", "services", "Staff commissions", "Commission for staff who deliver services",
         paths=("/services/staff-commissions",)),
    Node("manufacturing.boms", "manufacturing", "Bills of materials", "What each product is made of",
         paths=("/manufacturing/boms",)),
    Node("manufacturing.work_orders", "manufacturing", "Work orders", "Produce goods from a bill of materials",
         paths=("/manufacturing/orders",)),
    Node("discounts.coupons", "discounts", "Coupons", "Coupon codes customers can use", paths=("/sales/discounts/coupons",)),
    Node("discounts.campaigns", "discounts", "Promotions", "Time-limited promotional campaigns",
         paths=("/sales/discounts/campaigns",)),
    Node("discounts.approvals", "discounts", "Discount approvals", "Ask a manager to approve a discount",
         paths=("/sales/discounts/approvals",)),
    # Point of Sale: recognised from the sale (pricing_channel "pos"), see sale_paths.
    Node("pos.payments", "pos", "Payment methods", "How customers can pay at the till"),
    Node("pos.cash", "pos", "Cash", "Take cash at the till", "pos.payments", ("/pos/pay/cash",), virtual=True),
    Node("pos.mobile_money", "pos", "Mobile Money", "Take mobile money at the till", "pos.payments", ("/pos/pay/mobile",), virtual=True),
    Node("pos.card", "pos", "Card", "Take card payments at the till", "pos.payments", ("/pos/pay/card",), virtual=True),
    Node("pos.split", "pos", "Split payment", "Take one sale in several payment methods", "pos.payments", ("/pos/pay/split",),
         virtual=True),
    Node("pos.manual_discounts", "pos", "Manual discounts", "Discounts the cashier types in at the till",
         paths=("/pos/manual-discount",), virtual=True),
    # The rest of the till, so every part of it can be switched per industry or per business. Credit, partial payment, a sale
    # date and a typed price are recognised from the sale itself; holding, quoting, returns, adding a customer and the note are
    # actions the till offers that the same screens elsewhere in the ERP also do, so switching them off hides them at the till.
    Node("pos.paying_later", "pos", "Paying later", "Sales the customer settles later"),
    Node("pos.credit", "pos", "On credit", "Sell now; the customer pays all of it later", "pos.paying_later", ("/pos/credit",),
         virtual=True),
    Node("pos.partial", "pos", "Partial payment", "Take part of the total now and the rest later", "pos.paying_later",
         ("/pos/partial",), virtual=True),
    Node("pos.till_tools", "pos", "Till tools", "Holding, quoting and returns at the till"),
    Node("pos.hold", "pos", "Hold sales", "Park a sale and pick it up again later", "pos.till_tools", ("/pos/hold",), virtual=True),
    Node("pos.quotes", "pos", "Quotations", "Give the customer a quotation from the cart", "pos.till_tools", ("/pos/quote",),
         virtual=True),
    Node("pos.returns", "pos", "Returns", "Take goods back at the till", "pos.till_tools", ("/pos/returns",), virtual=True),
    Node("pos.cashier", "pos", "Cashier controls", "What the cashier may change on a sale"),
    Node("pos.price_change", "pos", "Change the price", "Type a different unit price on a line", "pos.cashier", ("/pos/price",),
         virtual=True),
    Node("pos.backdate", "pos", "Sale date", "Record a sale for an earlier date and time", "pos.cashier", ("/pos/backdate",),
         virtual=True),
    Node("pos.new_customer", "pos", "Add a customer", "Create a new customer at the till", "pos.cashier", ("/pos/new-customer",),
         virtual=True),
    Node("pos.notes", "pos", "Sale notes", "Add a note to the sale", "pos.cashier", ("/pos/note",), virtual=True),
    # Business reports: each tab can be switched off on its own. Stock, purchases and customers share the operations
    # API, so those three are told apart by the tab the person opened (virtual), like the till's payment methods.
    Node("reports.overview", "reports", "Overview", "Business-wide performance for the chosen period",
         paths=("/reports/performance",)),
    Node("reports.daily", "reports", "Daily report", "Each branch's day: sales, stock, debt, expense and deposits",
         paths=("/reports/daily-branches",)),
    Node("reports.team", "reports", "Team performance", "Sales per salesperson", paths=("/reports/salespeople",)),
    Node("reports.sales", "reports", "Sales report", "Sales broken down by product, customer and branch",
         paths=("/reports/sales-breakdown",)),
    Node("reports.finance", "reports", "Finance report", "Income, expenses and cash position", paths=("/reports/financial",)),
    Node("reports.stock", "reports", "Stock report", "Stock valuation and movements", paths=("/reports/operations",), virtual=True),
    Node("reports.purchases", "reports", "Purchases report", "Supplier spend and purchase orders", paths=("/reports/operations",), virtual=True),
    Node("reports.customers", "reports", "Customers report", "Customer buying and new customers", paths=("/reports/operations",), virtual=True),
)

POS_SALE = "/pos/sale"  # the POS module itself
METHOD_PATHS = {"cash": "/pos/pay/cash", "mobile": "/pos/pay/mobile", "mobile_money": "/pos/pay/mobile", "momo": "/pos/pay/mobile",
                "card": "/pos/pay/card"}


def _zero(value: object) -> bool:
    try:
        return value is not None and float(value) == 0  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return False


def sale_paths(body: object) -> list[str]:
    """For a sale rung up at the till, the POS paths it touches: the module, each payment method used, a split, credit or a
    partial payment, a manual discount, a typed price and an earlier sale date. Empty for any other sale. ``body`` is the
    JSON sent to POST /sales/orders."""
    if not isinstance(body, dict) or body.get("pricing_channel") != "pos":
        return []
    payments = [p for p in body.get("payments") or [] if isinstance(p, dict)]
    credit = not payments and _zero(body.get("amount_paid"))  # nothing taken now: the method sent is only a placeholder
    methods = [] if credit else [body.get("payment_method")] + [p.get("method") for p in payments]
    out = [POS_SALE]
    for m in methods:
        path = METHOD_PATHS.get(str(m or "").strip().lower())
        if path and path not in out:
            out.append(path)
    if len(payments) > 1:
        out.append("/pos/pay/split")
    if credit:
        out.append("/pos/credit")
    elif body.get("due_date"):  # some paid now, the rest due later
        out.append("/pos/partial")
    if body.get("manual_discount"):
        out.append("/pos/manual-discount")
    if any(isinstance(i, dict) and i.get("manual_price") for i in body.get("items") or []):
        out.append("/pos/price")
    if body.get("ordered_at"):
        out.append("/pos/backdate")
    return out

# A part that cannot work while another one is off: it stops taking changes too, and the controls warn first.
PART_DEPENDENCIES: dict[str, tuple[str, ...]] = {
    "inventory.warranty": ("inventory.serials",),  # warranty is recorded against serial numbers
    "manufacturing.work_orders": ("manufacturing.boms",),  # a work order produces from a bill of materials
    "procurement.purchase_returns": ("procurement.supplier_bills",),  # refunds settle against the supplier's bill
}


def part_dependents(key: str) -> list[str]:
    return sorted(k for k, needs in PART_DEPENDENCIES.items() if key in needs)

BY_KEY: dict[str, Node] = {n.key: n for n in TREE}


def chain(key: str) -> list[str]:
    """The feature and every submodule above it, innermost first."""
    out: list[str] = []
    node = BY_KEY.get(key)
    while node is not None:
        out.append(node.key)
        node = BY_KEY.get(node.parent) if node.parent else None
    return out


def feature_for_path(module: str, path: str) -> str | None:
    """The feature of ``module`` that covers ``path`` (already stripped of /api/v1/tenants), if any."""
    path = path.rstrip("/") or "/"
    for node in TREE:
        if node.module == module and any(path == p or path.startswith(p + "/") for p in node.paths):
            return node.key
    return None


def descendants(key: str) -> list[str]:
    return [n.key for n in TREE if n.parent == key]
