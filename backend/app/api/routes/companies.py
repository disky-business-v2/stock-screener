from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, status
from pydantic import BeforeValidator

from app.api.deps import SessionDep
from app.models import PeriodType, StatementType
from app.schemas import (
    CompanyDetailResponse,
    CompanyMetricsResponse,
    CompanyStatementsResponse,
)
from app.services import CompanyNotFoundError, CompanyService

router = APIRouter(prefix="/companies", tags=["companies"])


def _normalize_lower(value: object) -> object:
    return value.strip().lower() if isinstance(value, str) else value


StatementParam = Annotated[StatementType, BeforeValidator(_normalize_lower)]
PeriodTypeParam = Annotated[PeriodType, BeforeValidator(_normalize_lower)]


@router.get("/{company_id}", response_model=CompanyDetailResponse)
def get_company(company_id: int, session: SessionDep) -> CompanyDetailResponse:
    try:
        return CompanyService(session).get_company(company_id)
    except CompanyNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.get("/{company_id}/statements", response_model=CompanyStatementsResponse)
def get_company_statements(
    company_id: int,
    session: SessionDep,
    statement: Annotated[StatementParam | None, Query()] = None,
    period_type: Annotated[PeriodTypeParam | None, Query()] = None,
) -> CompanyStatementsResponse:
    if period_type == PeriodType.TTM:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Raw statements only exist for 'annual' and 'quarterly' periods.",
        )
    try:
        return CompanyService(session).get_statements(
            company_id, statement=statement, period_type=period_type
        )
    except CompanyNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.get("/{company_id}/metrics", response_model=CompanyMetricsResponse)
def get_company_metrics(
    company_id: int,
    session: SessionDep,
    period_type: Annotated[PeriodTypeParam | None, Query()] = None,
) -> CompanyMetricsResponse:
    try:
        return CompanyService(session).get_metrics(company_id, period_type=period_type)
    except CompanyNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
