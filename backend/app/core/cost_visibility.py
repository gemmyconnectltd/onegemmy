"""Cost prices are shown only to people allowed to see them.

Owners, administrators and roles granted `cost_prices:read` see what products cost the business. For everyone else every
cost figure (a product's or variant's cost, a batch's unit cost, stock value at cost, margins) is removed from the
responses of the inventory, sales, reports and services APIs: the value is sent as null, so a hidden cost can't be
read from the browser either. Purchasing and accounting keep their figures: recording what a purchase or an expense cost
is the work of the people with access there. A repair's estimated and final cost are what the customer pays, so Repairs
is left alone.

The decision is made once per request, when the signed-in user is loaded (deps.get_current_user), and applied where every
JSON response is built (core.response)."""
from contextvars import ContextVar
from typing import Any

PERMISSION = "cost_prices:read"

# Field names that carry a cost, or a figure that reveals it (a margin is price minus cost).
COST_KEYS = frozenset({
    "cost", "unit_cost", "cost_price", "average_cost", "avg_cost", "last_cost", "landed_cost",
    "cost_value", "value_cost", "stock_value_cost", "margin", "margin_pct", "unit_margin",
})
# APIs (after /api/v1/tenants) where product costs appear and are hidden.
SCOPED_PATHS = ("/inventory", "/sales", "/reports", "/services")

_hide: ContextVar[bool] = ContextVar("hide_cost_prices", default=False)


def can_see_costs(user: Any) -> bool:
    if user is None or getattr(user, "tenant_id", None) is None or getattr(user, "is_superuser", False):
        return True  # Pesaa staff and business owners
    if (getattr(user, "role", "") or "").lower() in ("admin", "owner"):
        return True
    return PERMISSION in getattr(user, "permissions_names", [])


def decide_for_request(user: Any, tenant_path: str) -> None:
    """Called once the user is known: costs are hidden in this request when they may not see them on this API."""
    _hide.set(not can_see_costs(user) and tenant_path.startswith(SCOPED_PATHS))


def hiding_costs() -> bool:
    return _hide.get()


def at_cost(value: Any) -> Any:
    """A figure worked out from costs under a general name (a stock "value"): None when this request hides costs."""
    return None if _hide.get() else value


def redact(value: Any) -> Any:
    """The same JSON content with every cost field set to null (only when this request hides costs)."""
    if not _hide.get():
        return value
    return _strip(value)


def _strip(value: Any) -> Any:
    if isinstance(value, dict):
        return {k: (None if k in COST_KEYS else _strip(v)) for k, v in value.items()}
    if isinstance(value, list):
        return [_strip(v) for v in value]
    return value


def keep_cost_unchanged(user: Any, data: Any) -> None:
    """An update from someone who can't see costs leaves the cost as it is, whatever the form sent (an empty or stale
    value can't overwrite it)."""
    if not can_see_costs(user):
        data.__pydantic_fields_set__.discard("cost")
