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
CHANGE_PERMISSION = "cost_prices:update"
NO_CHANGE = "Only people allowed to change cost prices can enter a purchase price. Ask the owner for the \"Change cost prices\" permission."
NO_VIEW = "This shows cost prices. Ask the owner for the \"See cost prices\" permission."
# Fields of a create or update request that set what something cost the business.
COST_INPUTS = ("cost", "unit_cost")

# Field names that carry a cost, or a figure that reveals it (a margin is price minus cost).
COST_KEYS = frozenset({
    "cost", "unit_cost", "cost_price", "average_cost", "avg_cost", "last_cost", "landed_cost",
    "cost_value", "value_cost", "stock_value_cost", "increase_cost_value", "decrease_cost_value", "margin", "margin_pct", "unit_margin",
    # Figures that are sales minus cost: they reveal the cost as surely as the cost itself.
    "gross_profit", "gross_margin", "cogs", "cost_of_goods", "total_cogs", "previous_gross_profit",
})
# APIs (after /api/v1/tenants) where product costs appear and are hidden.
SCOPED_PATHS = ("/inventory", "/sales", "/reports", "/services")

_hide: ContextVar[bool] = ContextVar("hide_cost_prices", default=False)


def _allowed(user: Any, permission: str) -> bool:
    if user is None or getattr(user, "tenant_id", None) is None or getattr(user, "is_superuser", False):
        return True  # Pesaa staff and business owners
    if (getattr(user, "role", "") or "").lower() in ("admin", "owner"):
        return True
    return permission in getattr(user, "permissions_names", [])


def can_see_costs(user: Any) -> bool:
    return _allowed(user, PERMISSION)


def can_change_costs(user: Any) -> bool:
    """Entering or changing a purchase price needs its own grant (cost_prices:update), separate from seeing it."""
    return _allowed(user, CHANGE_PERMISSION)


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


async def security_event(db: Any, user: Any, action: str, summary: str, **details: Any) -> None:
    """Record a refused attempt at cost prices in the audit log (Activity), committed at once so the refusal that follows
    can't roll it back."""
    from app.modules.audit.service import record_audit
    await record_audit(db, tenant_id=getattr(user, "tenant_id", None), actor_user_id=getattr(user, "id", None),
                       actor_name=getattr(user, "full_name", None), action=action, entity_type="security", summary=summary,
                       changes=details or None)
    await db.commit()


async def refuse_view(db: Any, user: Any, what: str) -> None:
    """A screen, report or file that exists only to show costs: refused (and recorded) for people who may not see them."""
    if can_see_costs(user):
        return
    await security_event(db, user, "cost_prices.view_refused", f"Refused: {what} (shows cost prices)", what=what)
    from app.core.exceptions import ForbiddenError
    raise ForbiddenError(NO_VIEW)


async def guard_cost_input(db: Any, user: Any, data: Any, what: str) -> None:
    """Purchase prices are entered only by people allowed to change them. From anyone else an empty or zero cost is
    ignored (the record keeps its cost, a new one starts at zero), and a real figure is refused and recorded."""
    if can_change_costs(user):
        return
    rows = [data, *(getattr(data, "items", None) or [])]
    sent = False
    for row in rows:
        fields = type(row).model_fields
        for key in COST_INPUTS:
            if key not in fields:
                continue
            if getattr(row, key) not in (None, 0):
                sent = True
            setattr(row, key, fields[key].default)
            row.__pydantic_fields_set__.discard(key)
    if sent:
        await security_event(db, user, "cost_prices.change_refused", f"Refused: entering a cost price ({what}) without permission", what=what)
        from app.core.exceptions import ForbiddenError
        raise ForbiddenError(NO_CHANGE)
