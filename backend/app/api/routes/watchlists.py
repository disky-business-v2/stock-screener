from fastapi import APIRouter, HTTPException, Response, status

from app.api.deps import SessionDep
from app.schemas import (
    WatchlistAddItemRequest,
    WatchlistCreateRequest,
    WatchlistDetailResponse,
    WatchlistItemResponse,
    WatchlistListResponse,
    WatchlistRenameRequest,
    WatchlistSummary,
)
from app.services import (
    ListingNotFoundError,
    WatchlistConflictError,
    WatchlistItemNotFoundError,
    WatchlistNotFoundError,
    WatchlistService,
)

router = APIRouter(prefix="/watchlists", tags=["watchlists"])


@router.get("", response_model=WatchlistListResponse)
def list_watchlists(session: SessionDep) -> WatchlistListResponse:
    return WatchlistService(session).list_watchlists()


@router.post("", response_model=WatchlistSummary, status_code=status.HTTP_201_CREATED)
def create_watchlist(request: WatchlistCreateRequest, session: SessionDep) -> WatchlistSummary:
    try:
        return WatchlistService(session).create_watchlist(request.name)
    except WatchlistConflictError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc


@router.get("/{watchlist_id}", response_model=WatchlistDetailResponse)
def get_watchlist(watchlist_id: int, session: SessionDep) -> WatchlistDetailResponse:
    try:
        return WatchlistService(session).get_watchlist(watchlist_id)
    except WatchlistNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.patch("/{watchlist_id}", response_model=WatchlistSummary)
def rename_watchlist(
    watchlist_id: int, request: WatchlistRenameRequest, session: SessionDep
) -> WatchlistSummary:
    try:
        return WatchlistService(session).rename_watchlist(watchlist_id, request.name)
    except WatchlistNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except WatchlistConflictError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc


@router.delete("/{watchlist_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_watchlist(watchlist_id: int, session: SessionDep) -> None:
    try:
        WatchlistService(session).delete_watchlist(watchlist_id)
    except WatchlistNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.post(
    "/{watchlist_id}/items",
    response_model=WatchlistItemResponse,
    status_code=status.HTTP_201_CREATED,
)
def add_watchlist_item(
    watchlist_id: int,
    request: WatchlistAddItemRequest,
    response: Response,
    session: SessionDep,
) -> WatchlistItemResponse:
    try:
        item, created = WatchlistService(session).add_item(watchlist_id, request)
    except (WatchlistNotFoundError, ListingNotFoundError) as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    if not created:
        response.status_code = status.HTTP_200_OK
    return item


@router.delete("/{watchlist_id}/items/{listing_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_watchlist_item(watchlist_id: int, listing_id: int, session: SessionDep) -> None:
    try:
        WatchlistService(session).remove_item(watchlist_id, listing_id)
    except (WatchlistNotFoundError, WatchlistItemNotFoundError) as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
