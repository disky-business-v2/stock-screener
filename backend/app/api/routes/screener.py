from fastapi import APIRouter
from pydantic import BaseModel, Field
from sqlalchemy.orm import sessionmaker

from app.api.deps import SessionDep
from app.ingestion.snapshots import ingest_snapshots
from app.schemas import ScreenerMetricCatalogResponse, ScreenerQueryRequest, ScreenerQueryResponse
from app.services import ScreenerService

router = APIRouter(prefix="/screener", tags=["screener"])


class ScreenerEnrichRequest(BaseModel):
    symbols: list[str] = Field(min_length=1, max_length=30)


class ScreenerEnrichResponse(BaseModel):
    total: int
    succeeded: int
    failed: int
    skipped_fresh: int = 0


class ScreenerSectorsResponse(BaseModel):
    items: list[str]


@router.get("/metrics", response_model=ScreenerMetricCatalogResponse)
def list_screener_metrics(session: SessionDep) -> ScreenerMetricCatalogResponse:
    return ScreenerService(session).list_metrics()


@router.get("/sectors", response_model=ScreenerSectorsResponse)
def list_screener_sectors(session: SessionDep) -> ScreenerSectorsResponse:
    return ScreenerSectorsResponse(items=ScreenerService(session).list_sectors())


@router.post("/query", response_model=ScreenerQueryResponse)
def query_screener(request: ScreenerQueryRequest, session: SessionDep) -> ScreenerQueryResponse:
    return ScreenerService(session).query(request)


@router.post("/enrich", response_model=ScreenerEnrichResponse)
def enrich_screener_symbols(
    request: ScreenerEnrichRequest, session: SessionDep
) -> ScreenerEnrichResponse:
    """Dynamically fetch stale or missing screener KPIs for visible NSE symbols."""
    bind = session.get_bind()
    session_factory = sessionmaker(bind=bind, expire_on_commit=False)
    summary = ingest_snapshots(session_factory, request.symbols, max_workers=6, only_stale=True)
    return ScreenerEnrichResponse(
        total=summary.total,
        succeeded=summary.succeeded,
        failed=summary.failed,
        skipped_fresh=summary.skipped_fresh,
    )
