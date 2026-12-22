from fastapi import APIRouter, Depends, Request

from app.core.deps import CurrentUser, DbSession
from app.modules.manufacturing.routes.bom import router as bom_router
from app.modules.manufacturing.routes.controls import router as controls_router
from app.modules.manufacturing.routes.production_order import router as production_order_router
from app.modules.manufacturing.routes.quality import router as quality_router
from app.modules.manufacturing.routes.resources import readings_router, sources_router
from app.modules.manufacturing.routes.sale_options import router as sale_options_router
from app.modules.manufacturing.routes.sku_profile import router as sku_profile_router
from app.modules.manufacturing.routes.workflows import router as workflows_router


async def use_industry_words(request: Request, db: DbSession, user: CurrentUser) -> None:
    """Server messages from manufacturing use the same words as the screens (Manufacturing Settings > Industry)."""
    if user.tenant_id is None:
        return
    from app.modules.manufacturing.service.settings import get_settings
    from app.modules.manufacturing.service.terminology import rewrite
    industry = (await get_settings(db, user.tenant_id)).get("industry")
    request.state.mfg_industry = industry
    request.state.rewrite_message = lambda text: rewrite(text, industry)


manufacturing_router = APIRouter(dependencies=[Depends(use_industry_words)])
manufacturing_router.include_router(production_order_router)
manufacturing_router.include_router(bom_router)
manufacturing_router.include_router(sku_profile_router)
manufacturing_router.include_router(sale_options_router)
manufacturing_router.include_router(sources_router)
manufacturing_router.include_router(readings_router)
manufacturing_router.include_router(quality_router)
manufacturing_router.include_router(controls_router)
manufacturing_router.include_router(workflows_router)
