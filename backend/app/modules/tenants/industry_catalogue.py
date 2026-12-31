"""The industries and kinds of business Pesaa offers, as edited in Super Admin › Industries.

The lists in onboarding.py are the starting point. Once Super Admin changes anything, the whole catalogue is kept in
platform_settings ("industry_catalogue"). Stored values never change, because tenants.industry and
tenants.business_kind hold them: only labels, templates and whether a choice is offered can be edited. A hidden
industry or kind is no longer offered at signup, but businesses already in it keep it.
"""

import copy
import re
import uuid
from dataclasses import dataclass

from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.currency.models.currency import PlatformSetting

SETTING_KEY = "industry_catalogue"
OTHER = "Other"
FALLBACK_TEMPLATE = "general-merchandise"


@dataclass
class Catalogue:
    industries: list[dict]  # {value, label, active}
    kinds: dict[str, list[dict]]  # industry value -> [{value, label, template, active}]

    def industry(self, value: str | None) -> dict | None:
        return next((i for i in self.industries if i["value"] == value), None)

    def kinds_for(self, industry: str | None, *, active_only: bool = False) -> list[dict]:
        """The kinds of business for an industry; one typed under "Other" gets the "Other" kinds."""
        if not industry:
            return []
        kinds = self.kinds.get(industry) if self.industry(industry) else self.kinds.get(OTHER, [])
        return [k for k in (kinds or []) if k.get("active", True) or not active_only]

    def kind(self, value: str | None) -> dict | None:
        if not value:
            return None
        return next(
            (k for kinds in self.kinds.values() for k in kinds if k["value"] == value), None
        )

    def kind_values(self) -> set[str]:
        return {k["value"] for kinds in self.kinds.values() for k in kinds}

    def suggested_template(self, industry: str | None, business_kind: str | None) -> str | None:
        """The kind's own template, else the only one for its industry, else General Merchandise for "Other" or a
        typed industry. None for a business that hasn't said its industry yet."""
        if (k := self.kind(business_kind)) is not None:
            return k["template"]
        if not industry:
            return None
        choices = {k["template"] for k in self.kinds_for(industry)}
        return (
            choices.pop()
            if len(choices) == 1
            else (FALLBACK_TEMPLATE if not self.industry(industry) else None)
        )

    def offered(self) -> tuple[list[dict], dict[str, list[dict]]]:
        """What signup offers: shown industries ("Other" always last) and their shown kinds."""
        shown = [i for i in self.industries if i.get("active", True) or i["value"] == OTHER]
        shown.sort(key=lambda i: i["value"] == OTHER)
        industries = [{"value": i["value"], "label": i["label"]} for i in shown]
        kinds = {
            i["value"]: [
                {"value": k["value"], "label": k["label"], "template": k["template"]}
                for k in self.kinds_for(i["value"], active_only=True)
            ]
            for i in shown
        }
        return industries, kinds


def default_catalogue() -> Catalogue:
    from app.modules.tenants.onboarding import BUSINESS_KINDS, INDUSTRIES

    return Catalogue(
        industries=[{**i, "active": True} for i in INDUSTRIES],
        kinds={
            key: [{**k, "active": True} for k in kinds] for key, kinds in BUSINESS_KINDS.items()
        },
    )


DEFAULT = default_catalogue()
# Built-in kinds Pesaa changed: value -> (old name, old template). A saved list still showing the old one gets the new one.
CHANGED_KINDS = {"hospitality-restaurant": ("Restaurant & café", "restaurant-cafe"), "hospitality-bar": ("Bar", "restaurant-cafe")}


async def load_catalogue(db: AsyncSession) -> Catalogue:
    row = await db.get(PlatformSetting, SETTING_KEY)
    if not row or not isinstance(row.value, dict) or not row.value.get("industries"):
        return copy.deepcopy(DEFAULT)
    catalogue = Catalogue(
        industries=list(row.value["industries"]), kinds={k: list(v) for k, v in (row.value.get("kinds") or {}).items()}
    )
    # Built-in industries and kinds added to Pesaa after this list was saved join it (built-in ones can only be hidden, never
    # removed, so one missing from the saved list is new). The saved labels and order of everything else are kept.
    known = {i["value"] for i in catalogue.industries}
    for industry in DEFAULT.industries:
        if industry["value"] not in known:
            catalogue.industries.append(copy.deepcopy(industry))
    for industry, kinds in DEFAULT.kinds.items():
        saved = catalogue.kinds.setdefault(industry, [])
        for k in saved:  # a built-in kind Pesaa changed, still as it was built in (never edited by an admin)
            old = CHANGED_KINDS.get(k.get("value"))
            new = DEFAULT.kind(k.get("value"))
            if old and new:
                if k.get("label") == old[0]:
                    k["label"] = new["label"]
                if k.get("template") == old[1]:
                    k["template"] = new["template"]
        for n, kind in enumerate(kinds):  # a new built-in kind goes after the built-in kind before it
            if any(k["value"] == kind["value"] for k in saved):
                continue
            before = {x["value"] for x in kinds[:n]}
            at = max((i + 1 for i, k in enumerate(saved) if k["value"] in before), default=0)
            saved.insert(at, copy.deepcopy(kind))
    return catalogue


async def save_catalogue(
    db: AsyncSession, catalogue: Catalogue, actor_id: uuid.UUID | None
) -> None:
    value = {"industries": catalogue.industries, "kinds": catalogue.kinds}
    row = await db.get(PlatformSetting, SETTING_KEY)
    if row:
        row.value, row.updated_by = copy.deepcopy(value), actor_id
    else:
        db.add(PlatformSetting(key=SETTING_KEY, value=copy.deepcopy(value), updated_by=actor_id))
    await db.flush()


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:60]


def is_builtin_industry(value: str) -> bool:
    return DEFAULT.industry(value) is not None


def is_builtin_kind(value: str) -> bool:
    return DEFAULT.kind(value) is not None


async def business_counts(
    db: AsyncSession, catalogue: Catalogue
) -> tuple[dict[str, int], dict[str, int]]:
    """Businesses (not archived) per industry and per kind. A typed or missing industry counts under "Other"."""
    from sqlalchemy import func, select

    from app.modules.tenants.models import Tenant

    rows = (
        await db.execute(
            select(Tenant.industry, Tenant.business_kind, func.count())
            .where(Tenant.archived_at.is_(None))
            .group_by(Tenant.industry, Tenant.business_kind)
        )
    ).all()
    known = {i["value"] for i in catalogue.industries}
    industries: dict[str, int] = {}
    kinds: dict[str, int] = {}
    for industry, business_kind, n in rows:
        key = industry if industry in known else OTHER
        industries[key] = industries.get(key, 0) + n
        if business_kind:
            kinds[business_kind] = kinds.get(business_kind, 0) + n
    return industries, kinds
