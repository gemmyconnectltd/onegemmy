from fastapi import APIRouter

from app.modules.pharmacy.routes.insurance import router as insurance_router

pharmacy_router = APIRouter()
pharmacy_router.include_router(insurance_router)
