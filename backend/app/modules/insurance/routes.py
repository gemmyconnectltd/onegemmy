import uuid
from datetime import date
from typing import Annotated

from fastapi import APIRouter, Query, Response

from app.core.branches import visible_branches
from app.core.deps import CurrentUser, DbSession
from app.core.exceptions import ValidationError
from app.core.filenames import content_disposition
from app.core.pagination import PageQuery
from app.core.response import paginated_response, success_response
from app.modules.insurance import report, service, setup
from app.modules.insurance.schemas import (
    CardIn,
    CardPatch,
    ClaimNotes,
    CommonProvidersIn,
    DecisionIn,
    PlanIn,
    PlanPatch,
    PreviewIn,
    ProviderIn,
    ProviderPatch,
    RemittanceIn,
    ReverseIn,
    RuleIn,
    RulePatch,
    SubmitIn,
)

router = APIRouter(prefix="/insurance", tags=["Insurance"])


def _tenant(user) -> uuid.UUID:
    if user.tenant_id is None:
        raise ValidationError("This account has no business.")
    return user.tenant_id


@router.get("/summary")
async def summary(db: DbSession, user: CurrentUser):
    return success_response(data=await service.summary(db, _tenant(user), visible_branches(user, None)))


@router.get("/providers")
async def providers(db: DbSession, user: CurrentUser, active: bool = False):
    return success_response(data=await service.list_providers(db, _tenant(user), active_only=active))


@router.post("/providers")
async def add_provider(data: ProviderIn, db: DbSession, user: CurrentUser):
    return success_response(data=await service.save_provider(db, _tenant(user), user, data), message="Insurer added", status_code=201)


@router.get("/providers/common")
async def common_providers(db: DbSession, user: CurrentUser):
    return success_response(data=await service.common_providers(db, _tenant(user)))


@router.post("/providers/common")
async def add_common_providers(data: CommonProvidersIn, db: DbSession, user: CurrentUser):
    result = await service.add_common_providers(db, _tenant(user), user, data.codes)
    n = len(result["added"])
    return success_response(data=result, message=f"{n} insurer{'s' if n != 1 else ''} added" if n else "These insurers were already added", status_code=201 if n else 200)


@router.patch("/providers/{provider_id}")
async def update_provider(provider_id: uuid.UUID, data: ProviderPatch, db: DbSession, user: CurrentUser):
    return success_response(data=await service.save_provider(db, _tenant(user), user, data, provider_id), message="Insurer updated")


@router.get("/cards")
async def cards(db: DbSession, user: CurrentUser, customer_id: uuid.UUID | None = None, provider_id: uuid.UUID | None = None,
                q: Annotated[str | None, Query(max_length=100)] = None):
    return success_response(data=await service.list_cards(db, _tenant(user), customer_id=customer_id, q=q, provider_id=provider_id))


@router.post("/cards")
async def add_card(data: CardIn, db: DbSession, user: CurrentUser):
    return success_response(data=await service.save_card(db, _tenant(user), user, data), message="Insurance card added", status_code=201)


@router.patch("/cards/{card_id}")
async def update_card(card_id: uuid.UUID, data: CardPatch, db: DbSession, user: CurrentUser):
    return success_response(data=await service.save_card(db, _tenant(user), user, data, card_id), message="Insurance card updated")


@router.get("/claims")
async def claims(db: DbSession, user: CurrentUser, page_params: PageQuery, status: Annotated[str | None, Query(max_length=20)] = None,
                 provider_id: uuid.UUID | None = None, q: Annotated[str | None, Query(max_length=100)] = None, overdue: bool = False,
                 date_from: date | None = None, date_to: date | None = None):
    items, total = await service.list_claims(db, _tenant(user), status=status, provider_id=provider_id, q=q, overdue=overdue,
                                             branch_ids=visible_branches(user, None), date_from=date_from, date_to=date_to,
                                             offset=page_params.offset, limit=page_params.limit)
    return paginated_response(items=items, total=total, page=page_params.page, page_size=page_params.page_size, message="Claims retrieved")


@router.get("/claims/general-report")
async def general_report(db: DbSession, user: CurrentUser, status: Annotated[str | None, Query(max_length=20)] = None, provider_id: uuid.UUID | None = None,
                         q: Annotated[str | None, Query(max_length=100)] = None, overdue: bool = False, date_from: date | None = None, date_to: date | None = None):
    """The insurer's general report (Excel): one row per medicine sold, with its batch number. Same filters as the claims list."""
    _tenant(user)
    name, content = await report.general_report(db, user, status=status, provider_id=provider_id, q=q, overdue=overdue,
                                                branch_ids=visible_branches(user, None), date_from=date_from, date_to=date_to)
    return Response(content, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", headers={"Content-Disposition": content_disposition(name)})


@router.get("/claims/{claim_id}")
async def claim(claim_id: uuid.UUID, db: DbSession, user: CurrentUser):
    return success_response(data=await service.get_claim(db, _tenant(user), claim_id, visible_branches(user, None)))


@router.post("/claims/submit")
async def submit(data: SubmitIn, db: DbSession, user: CurrentUser):
    n = await service.submit_claims(db, _tenant(user), user, data.claim_ids, data.insurer_reference, visible_branches(user, None))
    return success_response(data={"submitted": n}, message=f"{n} claim{'s' if n != 1 else ''} sent to the insurer")


@router.post("/claims/{claim_id}/decision")
async def decide(claim_id: uuid.UUID, data: DecisionIn, db: DbSession, user: CurrentUser):
    result = await service.decide_claim(db, _tenant(user), user, claim_id, data.approved_amount, data.reason, data.insurer_reference,
                                        data.patient_due_date, visible_branches(user, None))
    return success_response(data=result, message="Insurer's decision recorded")


@router.post("/remittances")
async def remit(data: RemittanceIn, db: DbSession, user: CurrentUser):
    result = await service.record_remittance(db, _tenant(user), user, data, visible_branches(user, None))
    return success_response(data=result, message=f"Payment {result['reference']} recorded")


@router.post("/remittances/{remittance_id}/reverse")
async def undo_remittance(remittance_id: uuid.UUID, data: ReverseIn, db: DbSession, user: CurrentUser):
    result = await service.reverse_remittance(db, _tenant(user), user, remittance_id, data.reason, visible_branches(user, None))
    return success_response(data=result, message=f"Payment {result['reference']} undone")


@router.patch("/claims/{claim_id}")
async def note(claim_id: uuid.UUID, data: ClaimNotes, db: DbSession, user: CurrentUser):
    """Notes only: a claim's state changes through its actions."""
    return success_response(data=await service.save_notes(db, _tenant(user), user, claim_id, data.notes, visible_branches(user, None)), message="Notes saved")


@router.post("/preview")
async def preview(data: PreviewIn, db: DbSession, user: CurrentUser):
    """What the insurer and the patient would each pay for a cart (read-only: the checkout works it out again)."""
    return success_response(data=await service.preview(db, _tenant(user), data))


Search = Annotated[str | None, Query(max_length=100)]


@router.get("/plans")
async def plans(db: DbSession, user: CurrentUser, page_params: PageQuery, q: Search = None, active: bool | None = None, provider_id: uuid.UUID | None = None):
    items, total = await setup.list_plans(db, _tenant(user), q=q, active=active, provider_id=provider_id, offset=page_params.offset, limit=page_params.limit)
    return paginated_response(items=items, total=total, page=page_params.page, page_size=page_params.page_size, message="Plans retrieved")


@router.post("/plans")
async def add_plan(data: PlanIn, db: DbSession, user: CurrentUser):
    return success_response(data=await setup.save_plan(db, _tenant(user), user, data), message="Plan added", status_code=201)


@router.patch("/plans/{plan_id}")
async def update_plan(plan_id: uuid.UUID, data: PlanPatch, db: DbSession, user: CurrentUser):
    return success_response(data=await setup.save_plan(db, _tenant(user), user, data, plan_id), message="Plan updated")


@router.get("/rules")
async def rules(db: DbSession, user: CurrentUser, page_params: PageQuery, q: Search = None, active: bool | None = None, provider_id: uuid.UUID | None = None):
    items, total = await setup.list_rules(db, _tenant(user), q=q, active=active, provider_id=provider_id, offset=page_params.offset, limit=page_params.limit)
    return paginated_response(items=items, total=total, page=page_params.page, page_size=page_params.page_size, message="Coverage rules retrieved")


@router.post("/rules")
async def add_rule(data: RuleIn, db: DbSession, user: CurrentUser):
    return success_response(data=await setup.save_rule(db, _tenant(user), user, data), message="Coverage rule added", status_code=201)


@router.patch("/rules/{rule_id}")
async def update_rule(rule_id: uuid.UUID, data: RulePatch, db: DbSession, user: CurrentUser):
    return success_response(data=await setup.save_rule(db, _tenant(user), user, data, rule_id), message="Coverage rule updated")
