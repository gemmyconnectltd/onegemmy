import uuid
from datetime import date
from typing import Annotated, Literal

from fastapi import APIRouter, Query

from app.core.deps import CurrentUser, DbSession
from app.core.exceptions import ValidationError
from app.core.pagination import PageQuery
from app.core.response import paginated_response, success_response
from app.modules.pharmacy import service
from app.modules.pharmacy.schemas import (
    ClaimDecision,
    ClaimPayment,
    ClaimPaymentReverse,
    InsuranceClaimUpdate,
    InsuranceCoverageRuleCreate,
    InsuranceCoverageRuleUpdate,
    InsurancePatientCoverageCreate,
    InsurancePatientCoverageUpdate,
    InsurancePlanCreate,
    InsurancePlanUpdate,
    InsurancePreviewIn,
    InsuranceProviderCreate,
    InsuranceProviderUpdate,
)
from app.modules.pharmacy.schemas.insurance import InsuranceClaimStatus

router = APIRouter(tags=["Pharmacy - Insurance"])

Search = Annotated[str | None, Query(max_length=100)]
Active = Annotated[bool | None, Query()]


def _require_tenant(tenant_id) -> None:
    if tenant_id is None:
        raise ValidationError("This account has no tenant.")


@router.get("/pharmacy/insurance/overview")
async def insurance_overview(db: DbSession, current_user: CurrentUser):
    _require_tenant(current_user.tenant_id)
    result = await service.get_overview(db, current_user.tenant_id)
    return success_response(data=result.model_dump(), message="Insurance overview retrieved successfully")


@router.get("/pharmacy/insurance/providers")
async def list_providers(db: DbSession, current_user: CurrentUser, page_params: PageQuery, search: Search = None, active: Active = None):
    _require_tenant(current_user.tenant_id)
    items = await service.list_providers(db, current_user.tenant_id, page_params.offset, page_params.limit, search, active)
    total = await service.count_providers(db, current_user.tenant_id, search, active)
    return paginated_response(items=[item.model_dump() for item in items], total=total, page=page_params.page, page_size=page_params.page_size, message="Insurance providers retrieved successfully")


@router.post("/pharmacy/insurance/providers", status_code=201)
async def create_provider(data: InsuranceProviderCreate, db: DbSession, current_user: CurrentUser):
    _require_tenant(current_user.tenant_id)
    result = await service.create_provider(db, current_user.tenant_id, data, actor=current_user)
    return success_response(data=result.model_dump(), message="Insurance provider created successfully", status_code=201)


@router.patch("/pharmacy/insurance/providers/{provider_id}")
async def update_provider(provider_id: uuid.UUID, data: InsuranceProviderUpdate, db: DbSession, current_user: CurrentUser):
    _require_tenant(current_user.tenant_id)
    result = await service.update_provider(db, current_user.tenant_id, provider_id, data, actor=current_user)
    return success_response(data=result.model_dump(), message="Insurance provider updated successfully")


@router.get("/pharmacy/insurance/plans")
async def list_plans(db: DbSession, current_user: CurrentUser, page_params: PageQuery, search: Search = None, active: Active = None):
    _require_tenant(current_user.tenant_id)
    items = await service.list_plans(db, current_user.tenant_id, page_params.offset, page_params.limit, search, active)
    total = await service.count_plans(db, current_user.tenant_id, search, active)
    return paginated_response(items=[item.model_dump() for item in items], total=total, page=page_params.page, page_size=page_params.page_size, message="Insurance plans retrieved successfully")


@router.post("/pharmacy/insurance/plans", status_code=201)
async def create_plan(data: InsurancePlanCreate, db: DbSession, current_user: CurrentUser):
    _require_tenant(current_user.tenant_id)
    result = await service.create_plan(db, current_user.tenant_id, data, actor=current_user)
    return success_response(data=result.model_dump(), message="Insurance plan created successfully", status_code=201)


@router.patch("/pharmacy/insurance/plans/{plan_id}")
async def update_plan(plan_id: uuid.UUID, data: InsurancePlanUpdate, db: DbSession, current_user: CurrentUser):
    _require_tenant(current_user.tenant_id)
    result = await service.update_plan(db, current_user.tenant_id, plan_id, data, actor=current_user)
    return success_response(data=result.model_dump(), message="Insurance plan updated successfully")


@router.get("/pharmacy/insurance/patient-coverages")
async def list_patient_coverages(db: DbSession, current_user: CurrentUser, page_params: PageQuery, search: Search = None, active: Active = None,
                                 customer_id: uuid.UUID | None = None):
    _require_tenant(current_user.tenant_id)
    items = await service.list_coverages(db, current_user.tenant_id, page_params.offset, page_params.limit, search, active, customer_id)
    total = await service.count_coverages(db, current_user.tenant_id, search, active, customer_id)
    return paginated_response(items=[item.model_dump() for item in items], total=total, page=page_params.page, page_size=page_params.page_size, message="Patient insurance coverages retrieved successfully")


@router.post("/pharmacy/insurance/patient-coverages", status_code=201)
async def create_patient_coverage(data: InsurancePatientCoverageCreate, db: DbSession, current_user: CurrentUser):
    _require_tenant(current_user.tenant_id)
    result = await service.create_coverage(db, current_user.tenant_id, data, actor=current_user)
    return success_response(data=result.model_dump(), message="Patient insurance coverage created successfully", status_code=201)


@router.patch("/pharmacy/insurance/patient-coverages/{coverage_id}")
async def update_patient_coverage(coverage_id: uuid.UUID, data: InsurancePatientCoverageUpdate, db: DbSession, current_user: CurrentUser):
    _require_tenant(current_user.tenant_id)
    result = await service.update_coverage(db, current_user.tenant_id, coverage_id, data, actor=current_user)
    return success_response(data=result.model_dump(), message="Patient insurance coverage updated successfully")


@router.get("/pharmacy/insurance/rules")
async def list_rules(db: DbSession, current_user: CurrentUser, page_params: PageQuery, search: Search = None, active: Active = None):
    _require_tenant(current_user.tenant_id)
    items = await service.list_rules(db, current_user.tenant_id, page_params.offset, page_params.limit, search, active)
    total = await service.count_rules(db, current_user.tenant_id, search, active)
    return paginated_response(items=[item.model_dump() for item in items], total=total, page=page_params.page, page_size=page_params.page_size, message="Insurance coverage rules retrieved successfully")


@router.post("/pharmacy/insurance/rules", status_code=201)
async def create_rule(data: InsuranceCoverageRuleCreate, db: DbSession, current_user: CurrentUser):
    _require_tenant(current_user.tenant_id)
    result = await service.create_rule(db, current_user.tenant_id, data, actor=current_user)
    return success_response(data=result.model_dump(), message="Insurance coverage rule created successfully", status_code=201)


@router.patch("/pharmacy/insurance/rules/{rule_id}")
async def update_rule(rule_id: uuid.UUID, data: InsuranceCoverageRuleUpdate, db: DbSession, current_user: CurrentUser):
    _require_tenant(current_user.tenant_id)
    result = await service.update_rule(db, current_user.tenant_id, rule_id, data, actor=current_user)
    return success_response(data=result.model_dump(), message="Insurance coverage rule updated successfully")


@router.post("/pharmacy/insurance/preview")
async def preview_split(data: InsurancePreviewIn, db: DbSession, current_user: CurrentUser):
    """What the insurer and the patient would each pay for a cart (read-only: the checkout works it out again)."""
    _require_tenant(current_user.tenant_id)
    result = await service.preview(db, current_user.tenant_id, data)
    return success_response(data=result.model_dump(), message="Insurance split calculated")


@router.get("/pharmacy/insurance/claims")
async def list_claims(db: DbSession, current_user: CurrentUser, page_params: PageQuery, search: Search = None, status: InsuranceClaimStatus | Literal["to_collect"] | None = None,
                      provider_id: uuid.UUID | None = None, date_from: date | None = None, date_to: date | None = None):
    _require_tenant(current_user.tenant_id)
    filters = (search, status, provider_id, date_from, date_to)
    items = await service.list_claims(db, current_user.tenant_id, page_params.offset, page_params.limit, *filters)
    total = await service.count_claims(db, current_user.tenant_id, *filters)
    return paginated_response(items=[item.model_dump() for item in items], total=total, page=page_params.page, page_size=page_params.page_size, message="Insurance claims retrieved successfully")


@router.get("/pharmacy/insurance/claims/{claim_id}")
async def get_claim(claim_id: uuid.UUID, db: DbSession, current_user: CurrentUser):
    _require_tenant(current_user.tenant_id)
    result = await service.get_claim(db, current_user.tenant_id, claim_id)
    return success_response(data=result.model_dump(), message="Insurance claim retrieved successfully")


@router.patch("/pharmacy/insurance/claims/{claim_id}")
async def update_claim(claim_id: uuid.UUID, data: InsuranceClaimUpdate, db: DbSession, current_user: CurrentUser):
    """Notes only: a claim's state changes through its actions below."""
    _require_tenant(current_user.tenant_id)
    claim = await service.update_claim_notes(db, current_user.tenant_id, claim_id, data, current_user)
    return success_response(data=service.claim_read(claim).model_dump(), message="Insurance claim updated successfully")


@router.post("/pharmacy/insurance/claims/{claim_id}/submit")
async def submit_claim(claim_id: uuid.UUID, db: DbSession, current_user: CurrentUser):
    _require_tenant(current_user.tenant_id)
    claim = await service.submit_claim(db, current_user.tenant_id, claim_id, current_user)
    return success_response(data=service.claim_read(claim).model_dump(), message="Claim marked as sent to the insurer")


@router.post("/pharmacy/insurance/claims/{claim_id}/decision")
async def decide_claim(claim_id: uuid.UUID, data: ClaimDecision, db: DbSession, current_user: CurrentUser):
    _require_tenant(current_user.tenant_id)
    claim = await service.decide_claim(db, current_user.tenant_id, claim_id, data, current_user)
    return success_response(data=service.claim_read(claim).model_dump(), message="The insurer's answer was recorded")


@router.post("/pharmacy/insurance/claims/{claim_id}/payment")
async def pay_claim(claim_id: uuid.UUID, data: ClaimPayment, db: DbSession, current_user: CurrentUser):
    _require_tenant(current_user.tenant_id)
    claim = await service.pay_claim(db, current_user.tenant_id, claim_id, data, current_user)
    return success_response(data=service.claim_read(claim).model_dump(), message="The insurer's payment was recorded")


@router.post("/pharmacy/insurance/claims/{claim_id}/payment/reverse")
async def reverse_claim_payment(claim_id: uuid.UUID, data: ClaimPaymentReverse, db: DbSession, current_user: CurrentUser):
    _require_tenant(current_user.tenant_id)
    claim = await service.reverse_claim_payment(db, current_user.tenant_id, claim_id, data.reason.strip(), current_user)
    return success_response(data=service.claim_read(claim).model_dump(), message="The insurer's payment was reversed")
