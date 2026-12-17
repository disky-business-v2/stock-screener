from fastapi import APIRouter

from app.api.deps import SessionDep
from app.schemas import ScreenerMetricCatalogResponse, ScreenerQueryRequest, ScreenerQueryResponse
from app.services import ScreenerService

router = APIRouter(prefix="/screener", tags=["screener"])


@router.get("/metrics", response_model=ScreenerMetricCatalogResponse)
def list_screener_metrics(session: SessionDep) -> ScreenerMetricCatalogResponse:
    return ScreenerService(session).list_metrics()


@router.post("/query", response_model=ScreenerQueryResponse)
def query_screener(request: ScreenerQueryRequest, session: SessionDep) -> ScreenerQueryResponse:
    return ScreenerService(session).query(request)
