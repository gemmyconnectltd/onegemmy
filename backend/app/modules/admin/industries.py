"""Super Admin › Module management › Industries: the industries and kinds of business offered at signup.

A stored value never changes (businesses hold it). Labels, category templates and whether a choice is offered can be
edited; a choice can be removed only while no business uses it and it isn't built in. Every change is audited.
"""

from typing import Annotated

from fastapi import APIRouter
from pydantic import BaseModel, Field, StringConstraints

from app.core.deps import DbSession, SuperUser
from app.core.exceptions import ConflictError, NotFoundError, ValidationError
from app.core.response import success_response
from app.modules.audit.service import record_audit
from app.modules.inventory.data.category_templates import CATEGORY_TEMPLATES
from app.modules.tenants.industry_catalogue import (
    OTHER,
    Catalogue,
    business_counts,
    is_builtin_industry,
    is_builtin_kind,
    load_catalogue,
    save_catalogue,
    slug,
)

router = APIRouter(prefix="/admin/industries", tags=["Super Admin"])

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=60)]
Label = Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=100)]
TEMPLATE_IDS = {t["id"] for t in CATEGORY_TEMPLATES}


class KindIn(BaseModel):
    label: Label
    template: str = Field(..., max_length=80)


class IndustryIn(BaseModel):
    name: Name  # stored on businesses, e.g. "Logistics"
    label: Label | None = None  # shown at signup, e.g. "Logistics (Courier, Transport)"
    kinds: list[KindIn] = Field(default_factory=list, max_length=30)


class IndustryPatch(BaseModel):
    label: Label | None = None
    active: bool | None = None


class KindPatch(BaseModel):
    label: Label | None = None
    template: str | None = Field(None, max_length=80)
    active: bool | None = None


def _template(template: str) -> str:
    if template not in TEMPLATE_IDS:
        raise ValidationError("Choose a category template from the list.", field_errors={"template": ["Choose a category template from the list."]})
    return template


def _industry(cat: Catalogue, value: str) -> dict:
    found = cat.industry(value)
    if not found:
        raise NotFoundError("Industry not found")
    return found


def _kind(cat: Catalogue, industry: str, value: str) -> dict:
    found = next((k for k in cat.kinds.get(industry, []) if k["value"] == value), None)
    if not found:
        raise NotFoundError("Kind of business not found")
    return found


def _new_kind(cat: Catalogue, industry: str, data: KindIn) -> dict:
    if any(k["label"].lower() == data.label.lower() for k in cat.kinds.get(industry, [])):
        message = f"{industry} already has “{data.label}”."
        raise ConflictError(message, field_errors={"label": [message]})
    base = f"{slug(industry)}-{slug(data.label)}"
    value, n = base, 2
    while cat.kind(value):
        value, n = f"{base}-{n}", n + 1
    return {"value": value, "label": data.label, "template": _template(data.template), "active": True}


async def _audit(db, admin, action: str, entity_id: str, summary: str, changes: dict) -> None:
    await record_audit(
        db, tenant_id=None, actor_user_id=admin.id, actor_name=admin.full_name or admin.email, action=action,
        entity_type="industry", entity_id=entity_id, summary=summary, changes=changes,
    )


async def _list(db) -> dict:
    cat = await load_catalogue(db)
    industries, kinds = await business_counts(db, cat)
    names = {t["id"]: t["name"] for t in CATEGORY_TEMPLATES}
    return {
        "industries": [
            {
                "value": i["value"], "label": i["label"], "active": i.get("active", True), "builtin": is_builtin_industry(i["value"]),
                "businesses": industries.get(i["value"], 0),
                "kinds": [
                    {
                        "value": k["value"], "label": k["label"], "template": k["template"], "template_name": names.get(k["template"], k["template"]),
                        "active": k.get("active", True), "builtin": is_builtin_kind(k["value"]), "businesses": kinds.get(k["value"], 0),
                    }
                    for k in cat.kinds.get(i["value"], [])
                ],
            }
            for i in cat.industries
        ],
        "templates": sorted(({"id": t["id"], "name": t["name"], "industry": t.get("industry")} for t in CATEGORY_TEMPLATES), key=lambda t: t["name"]),
    }


@router.get("")
async def list_industries(db: DbSession, _: SuperUser):
    return success_response(data=await _list(db))


@router.post("")
async def add_industry(data: IndustryIn, db: DbSession, admin: SuperUser):
    cat = await load_catalogue(db)
    if any(i["value"].lower() == data.name.lower() for i in cat.industries):
        message = f"There is already an industry called {data.name}."
        raise ConflictError(message, field_errors={"name": [message]})
    if not data.kinds:
        message = "Add at least one kind of business."
        raise ValidationError(message, field_errors={"kinds": [message]})
    cat.industries.insert(next((n for n, i in enumerate(cat.industries) if i["value"] == OTHER), len(cat.industries)),
                          {"value": data.name, "label": data.label or data.name, "active": True})
    cat.kinds[data.name] = []
    for k in data.kinds:
        cat.kinds[data.name].append(_new_kind(cat, data.name, k))
    await save_catalogue(db, cat, admin.id)
    await _audit(db, admin, "industry.create", data.name, f"Industry {data.name} added",
                 {"label": data.label or data.name, "kinds": [k["label"] for k in cat.kinds[data.name]]})
    await db.commit()
    return success_response(data=await _list(db), message=f"{data.name} added")


@router.patch("/{value}")
async def update_industry(value: str, data: IndustryPatch, db: DbSession, admin: SuperUser):
    cat = await load_catalogue(db)
    industry = _industry(cat, value)
    sent = data.model_fields_set
    if "active" in sent and data.active is False and value == OTHER:
        raise ValidationError("Other is always offered, for businesses that don't fit an industry.")
    before = {k: industry.get(k, True if k == "active" else None) for k in sent}
    for field in sent:
        if getattr(data, field) is not None:
            industry[field] = getattr(data, field)
    await save_catalogue(db, cat, admin.id)
    await _audit(db, admin, "industry.update", value, f"Industry {value} updated", {"before": before, "after": {k: industry.get(k) for k in sent}})
    await db.commit()
    return success_response(data=await _list(db), message=f"{value} updated")


@router.delete("/{value}")
async def delete_industry(value: str, db: DbSession, admin: SuperUser):
    cat = await load_catalogue(db)
    _industry(cat, value)
    if is_builtin_industry(value):
        raise ConflictError("A built-in industry can't be removed. Hide it instead.")
    used = (await business_counts(db, cat))[0].get(value, 0)
    if used:
        raise ConflictError(f"{used} business{'es' if used != 1 else ''} use {value}. Move them to another industry first, or hide it.")
    cat.industries = [i for i in cat.industries if i["value"] != value]
    removed = cat.kinds.pop(value, [])
    await save_catalogue(db, cat, admin.id)
    await _audit(db, admin, "industry.delete", value, f"Industry {value} removed", {"kinds": [k["value"] for k in removed]})
    await db.commit()
    return success_response(data=await _list(db), message=f"{value} removed")


@router.post("/{value}/kinds")
async def add_kind(value: str, data: KindIn, db: DbSession, admin: SuperUser):
    cat = await load_catalogue(db)
    _industry(cat, value)
    kind = _new_kind(cat, value, data)
    cat.kinds.setdefault(value, []).append(kind)
    await save_catalogue(db, cat, admin.id)
    await _audit(db, admin, "industry.kind_create", kind["value"], f"{data.label} added to {value}", kind)
    await db.commit()
    return success_response(data=await _list(db), message=f"{data.label} added")


@router.patch("/{value}/kinds/{kind_value}")
async def update_kind(value: str, kind_value: str, data: KindPatch, db: DbSession, admin: SuperUser):
    cat = await load_catalogue(db)
    kind = _kind(cat, value, kind_value)
    sent = data.model_fields_set
    if "template" in sent and data.template is not None:
        _template(data.template)
    if data.active is False and not [k for k in cat.kinds[value] if k.get("active", True) and k["value"] != kind_value]:
        raise ValidationError("An industry needs at least one kind of business on offer. Hide the industry instead.")
    if data.label and any(k["label"].lower() == data.label.lower() and k["value"] != kind_value for k in cat.kinds[value]):
        message = f"{value} already has “{data.label}”."
        raise ConflictError(message, field_errors={"label": [message]})
    before = {k: kind.get(k, True if k == "active" else None) for k in sent}
    for field in sent:
        if getattr(data, field) is not None:
            kind[field] = getattr(data, field)
    await save_catalogue(db, cat, admin.id)
    await _audit(db, admin, "industry.kind_update", kind_value, f"{kind['label']} updated", {"before": before, "after": {k: kind.get(k) for k in sent}})
    await db.commit()
    return success_response(data=await _list(db), message=f"{kind['label']} updated")


@router.delete("/{value}/kinds/{kind_value}")
async def delete_kind(value: str, kind_value: str, db: DbSession, admin: SuperUser):
    cat = await load_catalogue(db)
    kind = _kind(cat, value, kind_value)
    if is_builtin_kind(kind_value):
        raise ConflictError("A built-in kind of business can't be removed. Hide it instead.")
    used = (await business_counts(db, cat))[1].get(kind_value, 0)
    if used:
        raise ConflictError(f"{used} business{'es' if used != 1 else ''} use {kind['label']}. Move them first, or hide it.")
    if len(cat.kinds[value]) == 1:
        raise ValidationError("An industry needs at least one kind of business.")
    cat.kinds[value] = [k for k in cat.kinds[value] if k["value"] != kind_value]
    await save_catalogue(db, cat, admin.id)
    await _audit(db, admin, "industry.kind_delete", kind_value, f"{kind['label']} removed from {value}", kind)
    await db.commit()
    return success_response(data=await _list(db), message=f"{kind['label']} removed")
