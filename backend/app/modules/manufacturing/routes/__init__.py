from fastapi import APIRouter

from app.modules.manufacturing.routes.bom import router as bom_router
from app.modules.manufacturing.routes.controls import router as controls_router
from app.modules.manufacturing.routes.production_order import router as production_order_router
from app.modules.manufacturing.routes.quality import router as quality_router
from app.modules.manufacturing.routes.resources import readings_router, sources_router
from app.modules.manufacturing.routes.sku_profile import router as sku_profile_router
from app.modules.manufacturing.routes.workflows import router as workflows_router

manufacturing_router = APIRouter()
manufacturing_router.include_router(production_order_router)
manufacturing_router.include_router(bom_router)
manufacturing_router.include_router(sku_profile_router)
manufacturing_router.include_router(sources_router)
manufacturing_router.include_router(readings_router)
manufacturing_router.include_router(quality_router)
manufacturing_router.include_router(controls_router)
manufacturing_router.include_router(workflows_router)
