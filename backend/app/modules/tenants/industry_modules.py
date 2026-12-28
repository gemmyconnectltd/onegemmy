"""Which specialist modules each kind of business uses.

Core modules (sales, pos, inventory, procurement, discounts, reports) stay on for everyone and are
never switched here. The plan still decides what a business may use: switching a module on here
never grants it; it only shows it when the plan includes it.
"""

from app.modules.tenants.onboarding import BUSINESS_KINDS
from app.modules.tenants.service.feature import DEPENDENCIES

CORE_MODULES = frozenset({"sales", "pos", "inventory", "procurement", "discounts", "reports"})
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
    }
)

INDUSTRY_MODULES: dict[str, frozenset[str]] = {
    "Retail": frozenset({"crm", "accounting", "hr"}),
    "Wholesale": frozenset({"crm", "accounting", "tax", "hr"}),
    "Retail & Wholesale": frozenset({"crm", "accounting", "tax", "hr"}),
    "Manufacturing": frozenset({"manufacturing", "accounting", "tax", "hr"}),
    "Services": frozenset({"services", "appointments", "queue", "crm", "accounting", "hr"}),
    "Hospitality": frozenset({"crm", "accounting", "hr"}),
    "Technology": frozenset({"services", "repairs", "crm", "accounting", "hr"}),
    "Agriculture": frozenset({"accounting", "hr"}),
    "Construction": frozenset({"crm", "accounting", "tax", "hr"}),
    "Healthcare": frozenset({"services", "appointments", "queue", "accounting", "hr"}),
    "Pharmacy": frozenset({"crm", "accounting", "hr"}),
    "Education": frozenset({"services", "crm", "accounting", "hr"}),
    "Other": frozenset({"crm", "accounting", "hr"}),
}

# A kind that needs more or less than its industry.
KIND_MODULES: dict[str, frozenset[str]] = {
    "services-cleaning": frozenset({"services", "crm", "accounting", "hr"}),
    "services-repairs": frozenset({"services", "repairs", "crm", "accounting", "hr"}),
    "hospitality-hotel": frozenset({"services", "appointments", "crm", "accounting", "hr"}),
    "technology-software": frozenset({"services", "crm", "accounting", "hr"}),
    "pharmacy-wholesale": frozenset({"crm", "accounting", "tax", "hr"}),
    "healthcare-laboratory": frozenset({"services", "queue", "accounting", "hr"}),
}


def _with_needs(keys: set[str]) -> frozenset[str]:
    out = set(keys)
    changed = True
    while changed:
        changed = False
        for key in list(out):
            for need in DEPENDENCIES.get(key, ()):
                if need not in out and need in SPECIALIST_MODULES:
                    out.add(need)
                    changed = True
    return frozenset(out)


def modules_for(industry: str | None, business_kind: str | None) -> frozenset[str]:
    """Specialist modules that should be on; a typed or missing industry counts as Other."""
    if business_kind in KIND_MODULES:
        return _with_needs(set(KIND_MODULES[business_kind]))
    return _with_needs(set(INDUSTRY_MODULES.get(industry or "", INDUSTRY_MODULES["Other"])))


assert set(INDUSTRY_MODULES) == set(BUSINESS_KINDS), "every industry needs a module list"
assert all(
    k in {kind["value"] for kinds in BUSINESS_KINDS.values() for kind in kinds}
    for k in KIND_MODULES
)
assert all(m <= SPECIALIST_MODULES for m in (*INDUSTRY_MODULES.values(), *KIND_MODULES.values()))
