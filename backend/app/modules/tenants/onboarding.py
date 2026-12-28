"""Onboarding for a new business: the choices it is offered and where it stands, all from what the business really has.

GET /tenants/me/onboarding gives the ERP everything its onboarding pages show:
- options: the answers offered in Business details (one list here, so signup, Settings and the admin reports agree);
- steps:   each step done or not, read from data (details filled in, a plan chosen, products, team, sales), never from
           the browser;
- tasks:   the first things to do, only for modules this business has, each marked done from its own records.
"""
from fastapi import APIRouter
from sqlalchemy import func, select

from app.core.deps import CurrentUser, DbSession
from app.core.exceptions import ForbiddenError
from app.core.response import success_response
from app.modules.tenants.models import Tenant, User

router = APIRouter(tags=["Tenants"])

BUSINESS_TYPES = [
    {"value": "sole", "label": "Sole proprietorship", "description": "Owned by one person"},
    {"value": "partnership", "label": "Partnership", "description": "Two or more owners"},
    {"value": "llc", "label": "Limited company", "description": "Registered limited company"},
    {"value": "franchise", "label": "Franchise", "description": "Runs under another brand’s licence"},
    {"value": "unregistered", "label": "Not registered", "description": "Informal or not yet registered"},
]
# Stored value (what tenants.industry holds and every filter, report and template match uses) and the label the dropdown shows.
INDUSTRIES = [
    {"value": "Retail", "label": "Retail (Shop, Supermarket, Boutique)"},
    {"value": "Wholesale", "label": "Wholesale (Bulk Supplier, Distributor)"},
    {"value": "Retail & Wholesale", "label": "Retail & Wholesale (Sells Both Ways)"},
    {"value": "Manufacturing", "label": "Manufacturing (Factory, Workshop, Food Processing)"},
    {"value": "Services", "label": "Services (Salon, Cleaning, Repairs)"},
    {"value": "Hospitality", "label": "Hospitality (Bar, Restaurant, Hotel)"},
    {"value": "Technology", "label": "Technology (Software, Electronics, IT)"},
    {"value": "Agriculture", "label": "Agriculture (Farm, Livestock, Agro-inputs)"},
    {"value": "Construction", "label": "Construction (Contractor, Building Materials)"},
    {"value": "Healthcare", "label": "Healthcare (Clinic, Hospital, Lab)"},
    {"value": "Pharmacy", "label": "Pharmacy (Drugstore, Medical Supplies)"},
    {"value": "Education", "label": "Education (School, Training Centre)"},
    {"value": "Other", "label": "Other"},
]
BUSINESS_CATEGORIES = ["Product-based", "Service-based", "Mixed (Products & Services)"]
EMPLOYEE_COUNTS = ["Just me", "2-5", "6-10", "11-50", "51-200", "200+"]
HEARD_ABOUT = ["Social media", "Friend or colleague", "Search engine", "Advertisement", "Other"]

# The Business details answers that must be given before the step counts as done.
REQUIRED_DETAILS = ("business_type", "industry", "business_category", "employee_count", "business_location")


def options() -> dict:
    return {"business_types": BUSINESS_TYPES, "industries": INDUSTRIES, "business_categories": BUSINESS_CATEGORIES,
            "employee_counts": EMPLOYEE_COUNTS, "heard_about": HEARD_ABOUT}


async def _count(db, model, tenant_id, *where) -> int:
    return (await db.execute(select(func.count()).select_from(model).where(model.tenant_id == tenant_id, *where))).scalar_one()


async def _zero() -> int:
    return 0


async def state(db, tenant_id) -> dict:
    from app.modules.billing.repository import BillingRepository
    from app.modules.inventory.models.category import Category
    from app.modules.inventory.models.product import Product
    from app.modules.sales.models.order import Order
    from app.modules.tenants.models.branch import Branch
    from app.modules.tenants.service.feature import get_tenant_limits, resolve_modules

    tenant = await db.get(Tenant, tenant_id)
    modules = await resolve_modules(db, tenant_id)
    on = lambda key: modules.get(key) == "enabled"
    limits = await get_tenant_limits(db, tenant_id)
    sub = await BillingRepository(db).subscription(tenant_id)

    details = all(getattr(tenant, f) for f in REQUIRED_DETAILS)
    stock = on("inventory") or on("sales")
    count = lambda model, flag, *where: _count(db, model, tenant_id, *where) if flag else _zero()
    categories = await count(Category, on("inventory"))
    products = await count(Product, stock)
    users = await _count(db, User, tenant_id, User.is_active.is_(True))
    branches = await _count(db, Branch, tenant_id)
    sales = await count(Order, on("sales"))

    # Imports first (they fill the business in minutes), then people and places, then the first sale.
    tasks = [{"key": "profile", "title": "Add your logo", "body": "It goes on your receipts, invoices and online shop.",
              "href": "/settings/appearance", "done": bool(tenant.logo_url), "count": int(bool(tenant.logo_url))}]
    if on("inventory"):
        tasks.append({"key": "categories", "title": "Set up your categories", "body": "Start from ready-made categories for your industry, or add your own.",
                      "href": "/inventory/products/settings?tab=categories&templates=1", "done": categories > 0, "count": categories})
    if stock:
        tasks.append({"key": "products", "title": "Import your products", "body": "Upload an Excel or CSV sheet with prices and opening stock.",
                      "href": "/inventory/products?import=1", "done": products > 0, "count": products})
    if limits.max_users is None or limits.max_users > 1:
        tasks.append({"key": "team", "title": "Invite your team", "body": "Give cashiers and managers their own login.",
                      "href": "/settings/users", "done": users > 1, "count": users})
    if limits.max_branches is None or limits.max_branches > 1:
        tasks.append({"key": "branches", "title": "Add your branches", "body": "Your main branch is ready; add the others you run.",
                      "href": "/settings/branches", "done": branches > 1, "count": branches})
    if on("sales"):
        tasks.append({"key": "first_sale", "title": "Make your first sale", "body": "Open the till and ring up a sale.",
                      "href": "/pos", "done": sales > 0, "count": sales})

    imports = {"categories", "products"}  # customers, suppliers and departments are imported from their own pages
    for t in tasks:
        t["group"] = "data" if t["key"] in imports else "ready"

    plan = sub is not None
    return {
        "business_name": tenant.name,
        "steps": {
            "welcome": details or plan,
            "business": details,
            "plan": plan,
            "setup": bool(tasks) and all(t["done"] for t in tasks),
        },
        "tasks": tasks,
        "options": options(),
    }


@router.get("/me/onboarding")
async def my_onboarding(db: DbSession, current_user: CurrentUser):
    if current_user.tenant_id is None:
        raise ForbiddenError("Onboarding belongs to a business account")
    return success_response(data=await state(db, current_user.tenant_id), message="Onboarding")
