"""Shared authorization for every inventory route, including bulk and variant writes."""
from fastapi import Request

from app.core.branches import has_branch_restriction
from app.core.deps import CurrentUser, require_permission
from app.core.exceptions import ForbiddenError


def _branch_prices(path: str) -> bool:
    """Branch-price screens and switch: guarded by their own rules in routes/branch_pricing.py (branch_prices:manage, own branches,
    owner-only switch), not by the generic item permissions."""
    return "/inventory/branch-prices" in path or "/inventory/branch-pricing/" in path or ("/inventory/products/" in path and (path.rstrip("/").endswith("/branches") or path.rstrip("/").endswith("/variant-branches")))


async def inventory_access(request: Request, user: CurrentUser) -> None:
    path = request.url.path
    if _branch_prices(path):
        return
    # A person limited to some branches may START a transfer that involves their branch (the route checks that): it always waits for
    # an approval, so company-wide stock is never moved on their say-so. Everything else about transfers stays with company-wide users.
    starts_transfer = request.method == "POST" and path.rstrip("/").endswith("/inventory/transfers")
    reads_transfer = request.method == "GET" and "/transfers" in path  # the routes narrow these to the person's own branches
    # They may also mark a transfer RECEIVED at their own branch; the route allows only that, and only for the receiving branch.
    receives_transfer = request.method == "PATCH" and "/inventory/transfers/" in path
    if "/transfers" in path and has_branch_restriction(user) and not starts_transfer and not reads_transfer and not receives_transfer:
        raise ForbiddenError("You can request and follow transfers for your branches. An owner approves and completes them.")
    action = {"GET": "read", "POST": "create", "PATCH": "update", "PUT": "update",
              "DELETE": "delete"}.get(request.method, "read")
    if "/packaging" in path:
        # Packages are part of the product: setting them up is editing the item (package prices also need pricing:update, in the service).
        await require_permission("items:read" if request.method == "GET" else "items:update")(user)
        return
    if "/stock-adjustments" in path:
        # Adjustment documents: requesting one needs stock:create; deciding one is for people with approval authority (checked in the route).
        # A person limited to some branches may adjust only their own branch's warehouses (the service refuses any other).
        if request.method == "POST" and path.rstrip("/").endswith(("/approve", "/reject")):
            return
        await require_permission("stock:read" if request.method == "GET" else "stock:create")(user)
        return
    if "/inventory/lots" in path:
        # Medicine batches are stock: reading needs stock:read. What each action needs is decided in core/access.py and the service, which
        # also limits a person to their own branches.
        # The till only asks which batch to take for the products in its cart, so reading products is enough there.
        if request.method == "GET":
            await require_permission("items:read" if path.rstrip("/").endswith("/inventory/lots/till") else "stock:read")(user)
        return
    stock_operation = any(part in path for part in ("/restock", "/transfers", "/reports/valuation", "/low-stock"))
    # They may also count or restock their OWN branch: the service only lets them pick one of their branch's warehouses, and refuses
    # when the business has no warehouses (then stock is one company-wide figure).
    own_branch_stock = request.method == "POST" and path.rstrip("/").endswith("/restock")
    if stock_operation and request.method != "GET" and has_branch_restriction(user) and not starts_transfer and not receives_transfer and not own_branch_stock:
        raise ForbiddenError("Direct stock corrections use company-wide balances. Ask an owner with company-wide access to make this correction.")
    resource = "stock" if stock_operation else "items"
    await require_permission(f"{resource}:{action}")(user)
    if request.method in ("POST", "PATCH", "PUT") and "application/json" in request.headers.get("content-type", ""):
        # The app marks every request as JSON, including actions that carry no body (switch on, activate, deactivate): an empty body is not an error.
        try:
            data = await request.json()
        except ValueError:
            data = None
        rows = data.get("items", []) if isinstance(data, dict) else []
        rows = rows if isinstance(rows, list) else []
        if isinstance(data, dict) and ("stock" in data or any(isinstance(row, dict) and "stock" in row for row in rows)):
            await require_permission("stock:update")(user)
            if has_branch_restriction(user):
                raise ForbiddenError("Direct stock corrections use company-wide balances. Ask an owner with company-wide access to make this correction.")
