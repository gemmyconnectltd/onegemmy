import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Header, UploadFile
from pydantic import BaseModel

from app.core.deps import CurrentUser, DbSession, require_permission
from app.core.exceptions import ForbiddenError, NotFoundError, ValidationError
from app.core.pagination import PageQuery
from app.core.response import paginated_response, success_response
from app.modules.audit.service import record_audit
from app.modules.tenants import service
from app.modules.tenants.schemas import TenantCreate, TenantUpdate

router = APIRouter(tags=["Tenants"])

MAX_LOGO_BYTES = 2 * 1024 * 1024
# SVG excluded: it can embed <script>, and uploads are served back as static
# files, so allowing it would let a tenant admin plant stored XSS on our origin.
ALLOWED_LOGO_TYPES = {"image/png", "image/jpeg", "image/webp"}


def _require_own_tenant(current_user, tenant_id: uuid.UUID) -> None:
    """Tenant admins may only manage their own company. Hides existence."""
    if current_user.tenant_id is None or current_user.tenant_id != tenant_id:
        raise NotFoundError("Company not found")


@router.get("/")
async def list_tenants(db: DbSession, current_user: CurrentUser, page_params: PageQuery):
    if current_user.tenant_id is None:
        tenants, total = [], 0
    else:
        tenant = await service.get_by_id(db, current_user.tenant_id)
        tenants = [tenant.model_dump()] if tenant else []
        total = len(tenants)
    return paginated_response(
        items=tenants,
        total=total,
        page=page_params.page,
        page_size=page_params.page_size,
        message="Companies retrieved successfully",
    )


async def _platform_admin_only(current_user: CurrentUser) -> None:
    if current_user.tenant_id is not None or not current_user.is_superuser:
        raise ForbiddenError("Creating a company requires platform administration")


@router.post("/", dependencies=[Depends(_platform_admin_only)])
async def create_tenant(data: TenantCreate, db: DbSession, current_user: CurrentUser):
    tenant = await service.create_tenant(db, data)
    return success_response(
        data=tenant.model_dump(),
        message="Company created successfully",
        status_code=201,
    )


@router.get("/me/current")
async def get_current_tenant(db: DbSession, current_user: CurrentUser):
    tenant = await service.get_by_id(db, current_user.tenant_id)
    return success_response(
        data=tenant.model_dump(),
        message="Current company retrieved successfully",
    )


@router.get("/me/entitlements")
async def get_current_tenant_entitlements(db: DbSession, current_user: CurrentUser,
                                          x_branch_id: Annotated[uuid.UUID | None, Header(alias="X-Branch-Id")] = None):
    """Effective feature flags + usage limits for the current tenant."""
    if current_user.tenant_id is None:
        features, limits, modules, parts, controls = {}, {}, {}, {}, {}
    else:
        from app.modules.tenants.service.feature_control import controls_for
        from app.modules.tenants.service.feature_items import part_states
        modules = await service.resolve_modules(db, current_user.tenant_id)
        # Submodules and features Pesaa switched off or restricted: the ERP shows them read-only.
        parts = await part_states(db, current_user.tenant_id, modules)
        # One rule for what the business can open (POS and Discounts need Sales; the Discounts page opens whenever its
        # module is on, so the business can switch discount management on from its Settings tab).
        features = await service.get_effective_features(db, current_user.tenant_id)
        limits_data = await service.get_tenant_limits(db, current_user.tenant_id)
        limits = limits_data.model_dump()
        # Pesaa's controls for this person: status messages, beta and rollout, kill switch, actions switched off.
        controls = await controls_for(db, current_user, x_branch_id)
        for key, c in controls.items():
            if not c["visible"] and key in features:
                features[key] = False  # Coming soon, or a beta or rollout this business is not part of yet
        # Not a module: a per-business switch Pesaa turns on (branch prices). It rides along so the ERP shows its screens
        # only to businesses that have it.
        from app.modules.inventory.service.branch_pricing import is_enabled as branch_pricing_on
        features["branch_pricing"] = bool(features.get("inventory")) and await branch_pricing_on(db, current_user.tenant_id)
        # Wholesale (prices, POS switch, wholesale customers, the channel split): only where Pesaa switched it on.
        from app.modules.sales.service.order import wholesale_enabled
        features["wholesale"] = await wholesale_enabled(db, current_user.tenant_id)
        # Manufacturing sale options (Refill / New container): Manufacturing on and Pesaa switched them on for this business.
        from app.modules.manufacturing.service.sale_options import (
            manufacturing_on as sale_options_on,
        )
        features["sale_options"] = await sale_options_on(db, current_user.tenant_id)
        # Whether this person may choose the salesperson at the POS: the business switch and its rules (who may pick).
        from app.modules.sales.service.order import may_choose_salesperson
        features["pos_salesperson_picker"] = await may_choose_salesperson(db, current_user)
        # Pharmacies: medicine comes in with its batch number and expiry date (batch and expiry screens show only there).
        from app.modules.inventory.service.lots import lots_on
        features["batch_expiry"] = bool(features.get("inventory")) and await lots_on(db, current_user.tenant_id)
        from app.core.sod import is_manufacturer
        features["manufacturer"] = await is_manufacturer(db, current_user.tenant_id)  # makes its own stock: no typed-in stock
        # Whether this person sees and works in every branch (Owner, Admin, Operations Manager): the till's branch switch.
        from app.core.branches import sees_every_branch
        features["all_branches"] = sees_every_branch(current_user)
        # The manufacturing workflows this business switched on (Manufacturing › Settings), so the menu shows only their pages.
        from app.modules.manufacturing.service.settings import SWITCHES
        from app.modules.manufacturing.service.settings import (
            get_settings as manufacturing_settings,
        )
        flows = await manufacturing_settings(db, current_user.tenant_id)
        for key in SWITCHES:
            features[f"mfg_{key}"] = bool(features.get("manufacturing")) and bool(flows.get(key))
    return success_response(
        data={"features": features, "modules": modules, "limits": limits, "parts": parts, "controls": controls},
        message="Current company entitlements retrieved successfully",
    )


class ModuleActivation(BaseModel):
    enabled: bool


@router.get("/me/modules")
async def get_my_modules(db: DbSession, current_user: CurrentUser):
    """The plan and every module's state for the signed-in business (see service.resolve_modules)."""
    if current_user.tenant_id is None:
        raise ForbiddenError("Modules belong to a business account")
    return success_response(data=await service.my_modules(db, current_user.tenant_id), message="Modules retrieved")


@router.patch("/me/modules/{key}", dependencies=[Depends(require_permission("tenants:update"))])
async def set_my_module(key: str, data: ModuleActivation, db: DbSession, current_user: CurrentUser):
    """The business administrator turns a module their plan includes on or off. Data is never deleted."""
    if current_user.tenant_id is None:
        raise ForbiddenError("Modules belong to a business account")
    result = await service.set_module_activation(db, current_user.tenant_id, key, data.enabled)
    await record_audit(
        db, tenant_id=current_user.tenant_id, actor_user_id=current_user.id,
        actor_name=current_user.full_name or current_user.email,
        action="tenant.module.enable" if data.enabled else "tenant.module.disable", entity_type="module", entity_id=key,
        summary=f"Module {key} turned {'on' if data.enabled else 'off'}", changes={"enabled": data.enabled},
    )
    await db.commit()
    return success_response(data=result, message="Module updated")


@router.get("/{tenant_id}")
async def get_tenant(tenant_id: uuid.UUID, db: DbSession, current_user: CurrentUser):
    _require_own_tenant(current_user, tenant_id)
    tenant = await service.get_by_id(db, tenant_id)
    return success_response(
        data=tenant.model_dump(),
        message="Company retrieved successfully",
    )


@router.patch("/{tenant_id}")
async def update_tenant(
    tenant_id: uuid.UUID, data: TenantUpdate, db: DbSession, current_user: CurrentUser
):
    _require_own_tenant(current_user, tenant_id)
    if {"subscription_plan", "subscription_status", "is_active"} & data.model_fields_set:
        raise ForbiddenError("Subscription and activation changes require platform administration")
    if {"branch_pricing", "branch_pricing_self_service"} & data.model_fields_set:
        raise ForbiddenError("Switch branch prices on or off in Business Settings → Sales & pricing.")
    if {"pos_salesperson_picker", "pos_salesperson_rules"} & data.model_fields_set:
        raise ForbiddenError("Choosing the salesperson at the POS is switched on by Pesaa. Contact support.")
    if "wholesale" in data.model_fields_set:
        raise ForbiddenError("Wholesale is switched on by Pesaa. Contact support to sell at wholesale.")
    if "sale_options" in data.model_fields_set:
        raise ForbiddenError("Sale options (Refill / New container) are switched on by Pesaa. Contact support.")
    if "online_shop" in data.model_fields_set:
        raise ForbiddenError("The online shop (Pesaa Shop) is switched on by Pesaa. Contact support.")
    # The daily credit limit is the General Manager/CEO's call: only someone holding credit:approve (or the
    # platform superuser) may set or clear it. Everything else in this PATCH keeps its existing rules.
    if "credit_daily_limit" in data.model_fields_set and not (
        current_user.is_superuser or "credit:approve" in current_user.permissions_names
    ):
        raise ForbiddenError("Permission required: credit:approve")
    if {"debt_limit_per_client", "approval_rules"} & data.model_fields_set and not (
        current_user.is_superuser or "approvals:approve" in current_user.permissions_names
    ):
        raise ForbiddenError("Permission required: approvals:approve")
    # VAT registration and pricing policy are tax decisions: owners, administrators or tax:update.
    vat_fields = {"vat_enabled", "vat_number", "vat_registered_from", "vat_pricing_mode"} & data.model_fields_set
    may_set_vat = current_user.is_superuser or (current_user.role or "").lower() in ("owner", "admin") or "tax:update" in current_user.permissions_names
    if vat_fields and not may_set_vat:
        raise ForbiddenError("Permission required: tax:update")
    if data.model_fields_set - {"credit_daily_limit"} - vat_fields:
        await require_permission("tenants:update")(current_user)
    before = None
    if vat_fields:
        from app.modules.tenants.models import Tenant
        row = await db.get(Tenant, tenant_id)
        before = {f: getattr(row, f) for f in vat_fields} if row else None
    tenant = await service.update_tenant(db, tenant_id, data)
    if vat_fields and before is not None:
        after = {f: getattr(tenant, f) for f in vat_fields}
        if after != before:  # the change only affects documents priced from now on; nothing already recorded is touched
            from fastapi.encoders import jsonable_encoder

            from app.modules.audit.service import record_audit
            await record_audit(db, tenant_id=tenant_id, actor_user_id=current_user.id, actor_name=current_user.full_name,
                               action="tenant.vat_settings_changed", entity_type="tenant", entity_id=str(tenant_id),
                               summary="VAT settings changed", changes={"before": jsonable_encoder(before), "after": jsonable_encoder(after)})
            await db.commit()
    return success_response(
        data=tenant.model_dump(),
        message="Company updated successfully",
    )


@router.delete("/{tenant_id}")
async def delete_tenant(tenant_id: uuid.UUID, db: DbSession, current_user: CurrentUser):
    from app.core.deps import require_permission
    await require_permission("tenants:delete")(current_user)
    _require_own_tenant(current_user, tenant_id)
    await service.delete_tenant(db, tenant_id)
    return success_response(message="Company deleted successfully")


@router.post("/{tenant_id}/logo", dependencies=[Depends(require_permission("tenants:update"))])
async def upload_logo(tenant_id: uuid.UUID, file: UploadFile, db: DbSession, current_user: CurrentUser):
    _require_own_tenant(current_user, tenant_id)
    if file.content_type not in ALLOWED_LOGO_TYPES:
        raise ValidationError("Logo must be a PNG, JPEG or WEBP image")
    content = await file.read()
    if len(content) > MAX_LOGO_BYTES:
        raise ValidationError("Logo must be smaller than 2MB")
    url = await service.upload_logo(db, tenant_id, file.filename or "logo.png", content)
    return success_response(data={"logo_url": url}, message="Logo uploaded successfully")
