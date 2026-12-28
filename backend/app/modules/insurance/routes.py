import uuid
from typing import Annotated

from fastapi import APIRouter, Query

from app.core.branches import visible_branches
from app.core.deps import CurrentUser, DbSession
from app.core.exceptions import ValidationError
from app.core.pagination import PageQuery
from app.core.response import paginated_response, success_response
from app.modules.insurance import service
from app.modules.insurance.schemas import (
    CardIn,
    CardPatch,
    DecisionIn,
    ProviderIn,
    ProviderPatch,
    RemittanceIn,
    SubmitIn,
)

router = APIRouter(prefix="/insurance", tags=["Insurance"])


def _tenant(user) -> uuid.UUID:
    if user.tenant_id is None:
        raise ValidationError("This account has no business.")
    return user.tenant_id


@router.get("/summary")
async def summary(db: DbSession, user: CurrentUser):
    return success_response(data=await service.summary(db, _tenant(user)))


@router.get("/providers")
async def providers(db: DbSession, user: CurrentUser, active: bool = False):
    return success_response(data=await service.list_providers(db, _tenant(user), active_only=active))


@router.post("/providers")
async def add_provider(data: ProviderIn, db: DbSession, user: CurrentUser):
    return success_response(data=await service.save_provider(db, _tenant(user), user, data), message="Insurer added", status_code=201)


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
                 provider_id: uuid.UUID | None = None, q: Annotated[str | None, Query(max_length=100)] = None, overdue: bool = False):
    items, total = await service.list_claims(db, _tenant(user), status=status, provider_id=provider_id, q=q, overdue=overdue,
                                             branch_ids=visible_branches(user, None), offset=page_params.offset, limit=page_params.limit)
    return paginated_response(items=items, total=total, page=page_params.page, page_size=page_params.page_size, message="Claims retrieved")


@router.get("/claims/{claim_id}")
async def claim(claim_id: uuid.UUID, db: DbSession, user: CurrentUser):
    return success_response(data=await service.get_claim(db, _tenant(user), claim_id))


@router.post("/claims/submit")
async def submit(data: SubmitIn, db: DbSession, user: CurrentUser):
    n = await service.submit_claims(db, _tenant(user), user, data.claim_ids, data.insurer_reference)
    return success_response(data={"submitted": n}, message=f"{n} claim{'s' if n != 1 else ''} sent to the insurer")


@router.post("/claims/{claim_id}/decision")
async def decide(claim_id: uuid.UUID, data: DecisionIn, db: DbSession, user: CurrentUser):
    result = await service.decide_claim(db, _tenant(user), user, claim_id, data.approved_amount, data.reason, data.insurer_reference)
    return success_response(data=result, message="Insurer's decision recorded")


@router.post("/remittances")
async def remit(data: RemittanceIn, db: DbSession, user: CurrentUser):
    result = await service.record_remittance(db, _tenant(user), user, data)
    return success_response(data=result, message=f"Payment {result['reference']} recorded")
