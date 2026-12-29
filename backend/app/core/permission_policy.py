"""Business operational view/edit and checkout policy; sensitive actions stay role-based."""
import re
from collections.abc import Iterable

OPERATIONAL_RESOURCES = frozenset({
    "items", "warehouses", "stock", "orders", "pricing", "returns", "invoices", "pos",
    "chart_of_accounts", "journal_entries", "accounts_payable", "accounts_receivable",
    "banking", "fixed_assets", "budgeting", "expenses", "tax", "employees", "organization",
    "departments", "recruitment", "attendance", "leave", "payroll", "performance", "vendors", "requisitions",
    "rfq", "purchase_orders", "goods_receipt", "contracts", "leads", "accounts", "contacts",
    "opportunities", "activities", "campaigns", "tickets", "bom", "routing", "mrp", "hospitality",
    "work_orders", "shop_floor", "quality", "costing", "services", "appointments", "queue",
    "service_commissions", "insurance",
})
OPERATIONAL_VIEW_EDIT = frozenset(
    f"{resource}:{action}" for resource in OPERATIONAL_RESOURCES for action in ("read", "update")
)

# Every ERP feature that is turned on gives its screens' view permission by default. Writes stay role-based.
MODULE_VIEW_RESOURCES = frozenset({*OPERATIONAL_RESOURCES, "discounts", "reports"})
DEFAULT_VIEW_PERMISSIONS = frozenset(f"{resource}:read" for resource in MODULE_VIEW_RESOURCES)

# Everyone who can use the till gets every selling feature by default: a sale, adding or editing the buyer, partial payment and
# credit, discounts at checkout and returns. Approving (credit over the limit, approving or voiding sales) stays a separate grant.
CHECKOUT_CREATION = frozenset({
    "pos:create", "orders:create", "contacts:create", "contacts:update", "credit:create", "discounts:apply", "returns:create", "insurance:create", "hospitality:create",
})
# The starting ticks for every role: stored on the role (and so shown and changeable in Team & Access), never added
# behind the scenes. Only a business user with no role at all still falls back to them until a role is given.
BASELINE_PERMISSIONS = frozenset(OPERATIONAL_VIEW_EDIT | CHECKOUT_CREATION | DEFAULT_VIEW_PERMISSIONS)
# What a role made from now on starts with on top of its template: viewing the modules and selling at the till.
NEW_ROLE_PERMISSIONS = frozenset(DEFAULT_VIEW_PERMISSIONS | CHECKOUT_CREATION)


# Where the selling ticks (CHECKOUT_CREATION) create something: the till's own screens.
SELLING_PATHS = frozenset({
    "/sales/orders", "/sales/quotations", "/sales/customers", "/sales/returns", "/sales/discounts/approvals",
    "/hospitality/orders", "/hospitality/reservations", "/hospitality/wastage", "/hospitality/items/status",
    "/insurance/cards", "/insurance/claims/submit",
})
_RECORD_ID = re.compile(r"/([0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}|\d+)(/|$)")


def effective_permissions(assigned: Iterable[str], *, business_user: bool, has_role: bool = True) -> list[str]:
    """What a person may do: exactly their role's ticks. Only an active business user with no role gets the starting ticks."""
    return sorted(set(assigned) | (BASELINE_PERMISSIONS if business_user and not has_role else frozenset()))


def permissions_for_method(
    method: str, effective: Iterable[str], assigned: Iterable[str], *, path: str = "",
) -> list[str]:
    # A POS charge creates one sale. Other POST actions (imports, refunds,
    # payments, approvals) still need explicit role grants at the module gate.
    if method.upper() != "POST":
        return list(effective)
    held = set(assigned)
    if path.rstrip("/") not in SELLING_PATHS and not _RECORD_ID.search(path):
        # The selling ticks every till user has open the till's own screens only, never other new records
        # (a returns tick must not create products, nor an orders tick discount rules).
        held -= CHECKOUT_CREATION
    if path.rstrip("/") == "/sales/orders":
        held.update(set(effective) & {"pos:create", "orders:create"})
    elif path.rstrip("/").endswith("/void-request") and path.startswith("/sales/orders/"):
        held.update(set(effective) & {"orders:update"})
    elif path.rstrip("/") == "/sales/quotations":
        held.update(set(effective) & {"orders:create"})
    elif path.startswith("/sales/quotations/"):
        held.update(set(effective) & {"orders:update"})
    elif path.rstrip("/") == "/sales/customers":
        held.update(set(effective) & {"contacts:create"})
    elif path.startswith("/sales/orders/") and path.rstrip("/").endswith("/invoice/email"):
        # sharing a sale's invoice or receipt with the customer is part of serving them
        held.update(set(effective) & {"orders:create", "pos:create"})
    elif path.rstrip("/") == "/sales/returns":
        held.update(set(effective) & {"returns:create"})
    elif path.rstrip("/") == "/sales/discounts/approvals":
        held.update(set(effective) & {"discounts:apply"})
    return sorted(held)
