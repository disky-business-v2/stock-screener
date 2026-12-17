from fastapi import APIRouter

from app.api.routes import companies, health, listings, screener, watchlists

API_PREFIX = "/api/v1"

api_router = APIRouter(prefix=API_PREFIX)
api_router.include_router(health.router)
api_router.include_router(listings.router)
api_router.include_router(companies.router)
api_router.include_router(screener.router)
api_router.include_router(watchlists.router)
