"""Which specialist modules each kind of business uses, and which Point of Sale add-ons.

Core modules (sales, pos, inventory, procurement, reports) stay on for everyone and are never switched
here. The POS itself is the same for every business; what differs by industry are its add-ons (POS_ADDONS), each one of
the business's own switches (a Tenant column), set here like a module. Discounts & Promotions is managed by industry but starts on everywhere. The plan still decides what a business may use: switching a module on here
never grants it; it only shows it when the plan includes it.
"""

from app.modules.tenants.onboarding import BUSINESS_KINDS
from app.modules.tenants.service.feature import DEPENDENCIES

CORE_MODULES = frozenset({"sales", "pos", "inventory", "procurement", "reports"})
SPECIALIST_MODULES = frozenset(
    {
        "crm",
        "accounting",
        "tax",
        "hr",
        "manufacturing",
        "services",
        "appointments",
        "queue",
        "repairs",
        "insurance",
        "discounts",
        "hospitality",
    }
)

# Point of Sale add-ons managed by industry: rule key -> (Tenant column, name). Paying by cash, mobile money or card and the
# rest of the till are common to every business. Insurance and discounts at the till come with their own modules.
POS_ADDONS: dict[str, tuple[str, str]] = {
    "pos.wholesale": ("wholesale", "Wholesale prices"),
    "pos.salesperson_picker": ("pos_salesperson_picker", "Choose the salesperson"),
    "pos.sale_options": ("sale_options", "Sale options (refill / new container)"),
}
ADDON_NEEDS: dict[str, tuple[str, ...]] = {"pos.sale_options": ("manufacturing",)}
# Everything the industry rules switch: specialist modules and POS add-ons.
MANAGED = SPECIALIST_MODULES | frozenset(POS_ADDONS)

INDUSTRY_MODULES: dict[str, frozenset[str]] = {
    "Retail": frozenset({"discounts", "crm", "accounting", "hr"}),
    "Wholesale": frozenset({"discounts", "crm", "accounting", "tax", "hr", "pos.wholesale"}),
    "Retail & Wholesale": frozenset({"discounts", "crm", "accounting", "tax", "hr", "pos.wholesale"}),
    "Manufacturing": frozenset({"discounts", "manufacturing", "accounting", "tax", "hr"}),
    "Services": frozenset({"discounts", "services", "appointments", "queue", "crm", "accounting", "hr"}),
    "Hospitality": frozenset({"hospitality", "discounts", "crm", "accounting", "hr"}),
    "Technology": frozenset({"discounts", "services", "repairs", "crm", "accounting", "hr"}),
    "Agriculture": frozenset({"discounts", "accounting", "hr"}),
    "Construction": frozenset({"discounts", "crm", "accounting", "tax", "hr"}),
    "Healthcare": frozenset({"discounts", "services", "appointments", "queue", "insurance", "accounting", "hr"}),
    "Pharmacy": frozenset({"discounts", "crm", "insurance", "accounting", "hr"}),
    "Education": frozenset({"discounts", "services", "crm", "accounting", "hr"}),
    "Other": frozenset({"discounts", "crm", "accounting", "hr"}),
}

# A kind that needs more or less than its industry.
KIND_MODULES: dict[str, frozenset[str]] = {
    "services-cleaning": frozenset({"discounts", "services", "crm", "accounting", "hr"}),
    "services-repairs": frozenset({"discounts", "services", "repairs", "crm", "accounting", "hr"}),
    "hospitality-hotel": frozenset({"hospitality", "discounts", "services", "appointments", "crm", "accounting", "hr"}),
    "technology-software": frozenset({"discounts", "services", "crm", "accounting", "hr"}),
    "pharmacy-wholesale": frozenset({"discounts", "crm", "accounting", "tax", "hr", "pos.wholesale"}),
    "healthcare-laboratory": frozenset({"discounts", "services", "queue", "accounting", "hr"}),
}


def _with_needs(keys: set[str]) -> frozenset[str]:
    out = set(keys)
    changed = True
    while changed:
        changed = False
        for key in list(out):
            for need in (*DEPENDENCIES.get(key, ()), *ADDON_NEEDS.get(key, ())):
                if need not in out and need in MANAGED:
                    out.add(need)
                    changed = True
    return frozenset(out)


def modules_for(industry: str | None, business_kind: str | None) -> frozenset[str]:
    """Specialist modules and POS add-ons that should be on; a typed or missing industry counts as Other."""
    if business_kind in KIND_MODULES:
        return _with_needs(set(KIND_MODULES[business_kind]))
    return _with_needs(set(INDUSTRY_MODULES.get(industry or "", INDUSTRY_MODULES["Other"])))


assert set(INDUSTRY_MODULES) == set(BUSINESS_KINDS), "every industry needs a module list"
assert all(
    k in {kind["value"] for kinds in BUSINESS_KINDS.values() for kind in kinds}
    for k in KIND_MODULES
)
assert all(m <= MANAGED for m in (*INDUSTRY_MODULES.values(), *KIND_MODULES.values()))
