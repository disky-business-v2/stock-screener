import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { ApiError } from '../api/client.ts';
import type { ListingSearchItem } from '../api/listings.ts';
import { DEFAULT_SCREENER_COLUMNS } from '../api/screener.ts';
import {
  addWatchlistItem,
  createWatchlist,
  deleteWatchlist,
  fetchWatchlistDetail,
  fetchWatchlists,
  removeWatchlistItem,
  renameWatchlist,
  type WatchlistDetailResponse,
  type WatchlistSummary,
} from '../api/watchlists.ts';
import {
  formatDate,
  formatInr,
  formatMetricValue,
  formatMissingReason,
  formatSignedInr,
  formatSignedPercent,
  type MetricFormat,
} from '../utils/format.ts';
import { StockSearch } from './StockSearch.tsx';

const METRIC_META: Record<string, { label: string; format: MetricFormat }> = {
  market_cap: { label: 'Market Cap', format: 'currency_inr' },
  pe_ratio: { label: 'P/E', format: 'ratio' },
  pb_ratio: { label: 'P/B', format: 'ratio' },
  roe: { label: 'ROE', format: 'percent' },
  roce: { label: 'ROCE', format: 'percent' },
  revenue_growth_yoy: { label: 'Rev YoY', format: 'percent' },
  debt_to_equity: { label: 'D/E', format: 'ratio' },
};

/** Screeners manager: create, rename, delete user screeners and view/manage stocks inside each tab. */
export function WatchlistsView() {
  const [watchlists, setWatchlists] = useState<WatchlistSummary[] | null>(null);
  const [listError, setListError] = useState<string | null>(null);
  const [selectedId, setSelectedId] = useState<number | null>(null);

  const [detailState, setDetailState] = useState<{
    id: number;
    version: number;
    detail: WatchlistDetailResponse | null;
    error: string | null;
  } | null>(null);
  const [reloadCounter, setReloadCounter] = useState(0);

  const [newName, setNewName] = useState('');
  const [actionError, setActionError] = useState<string | null>(null);

  const [renaming, setRenaming] = useState(false);
  const [renameDraft, setRenameDraft] = useState('');
  const [confirmDelete, setConfirmDelete] = useState(false);

  useEffect(() => {
    const controller = new AbortController();
    fetchWatchlists(controller.signal)
      .then((res) => {
        setWatchlists(res.items);
        setSelectedId((prev) => {
          if (prev !== null && res.items.some((w) => w.id === prev)) return prev;
          return res.items[0]?.id ?? null;
        });
      })
      .catch((err: unknown) => {
        if (err instanceof DOMException && err.name === 'AbortError') return;
        setListError('Failed to load screeners.');
        setWatchlists([]);
      });
    return () => controller.abort();
  }, []);

  useEffect(() => {
    if (selectedId === null) return;
    const controller = new AbortController();
    const version = reloadCounter;

    fetchWatchlistDetail(selectedId, controller.signal)
      .then((detail) => {
        setDetailState({ id: selectedId, version, detail, error: null });
      })
      .catch((err: unknown) => {
        if (err instanceof DOMException && err.name === 'AbortError') return;
        const message = err instanceof ApiError ? err.message : 'Failed to load screener stocks.';
        setDetailState({ id: selectedId, version, detail: null, error: message });
      });

    return () => controller.abort();
  }, [selectedId, reloadCounter]);

  async function refreshListAndSelect(nextId: number | null) {
    const res = await fetchWatchlists();
    setWatchlists(res.items);
    if (nextId !== null && res.items.some((w) => w.id === nextId)) {
      setSelectedId(nextId);
    } else {
      setSelectedId(res.items[0]?.id ?? null);
    }
    setReloadCounter((c) => c + 1);
  }

  async function handleCreate(event: React.FormEvent) {
    event.preventDefault();
    const cleaned = newName.trim();
    if (!cleaned) {
      setActionError('Enter a screener name.');
      return;
    }
    setActionError(null);
    try {
      const created = await createWatchlist(cleaned);
      setNewName('');
      await refreshListAndSelect(created.id);
    } catch (err: unknown) {
      setActionError(err instanceof Error ? err.message : 'Could not create screener.');
    }
  }

  async function handleRename(event: React.FormEvent) {
    event.preventDefault();
    if (selectedId === null) return;
    const cleaned = renameDraft.trim();
    if (!cleaned) {
      setActionError('Watchlist name must not be empty.');
      return;
    }
    setActionError(null);
    try {
      await renameWatchlist(selectedId, cleaned);
      setRenaming(false);
      await refreshListAndSelect(selectedId);
    } catch (err: unknown) {
      setActionError(err instanceof Error ? err.message : 'Could not rename watchlist.');
    }
  }

  async function handleDelete() {
    if (selectedId === null) return;
    setActionError(null);
    try {
      await deleteWatchlist(selectedId);
      setConfirmDelete(false);
      await refreshListAndSelect(null);
    } catch (err: unknown) {
      setActionError(err instanceof Error ? err.message : 'Could not delete watchlist.');
    }
  }

  async function handleAddStock(item: ListingSearchItem) {
    if (selectedId === null) return;
    setActionError(null);
    try {
      await addWatchlistItem(selectedId, { exchange: item.exchange, symbol: item.symbol });
      await refreshListAndSelect(selectedId);
    } catch (err: unknown) {
      setActionError(err instanceof Error ? err.message : 'Could not add stock.');
    }
  }

  async function handleRemoveItem(listingId: number) {
    if (selectedId === null) return;
    setActionError(null);
    try {
      await removeWatchlistItem(selectedId, listingId);
      await refreshListAndSelect(selectedId);
    } catch (err: unknown) {
      setActionError(err instanceof Error ? err.message : 'Could not remove stock.');
    }
  }

  const detailLoading =
    selectedId !== null &&
    (detailState?.id !== selectedId || detailState?.version !== reloadCounter);
  const detail = selectedId !== null && detailState?.id === selectedId ? detailState.detail : null;
  const detailError =
    selectedId !== null && detailState?.id === selectedId ? detailState.error : null;

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-4 rounded-xl border border-stone-200 bg-white p-4 sm:flex-row sm:items-center sm:justify-between">
        <div role="tablist" aria-label="Your screeners" className="flex flex-wrap items-center gap-2">
          {watchlists === null && <span className="text-xs text-stone-500">Loading…</span>}
          {watchlists?.map((wl) => {
            const active = wl.id === selectedId;
            return (
              <button
                key={wl.id}
                type="button"
                role="tab"
                aria-selected={active}
                onClick={() => {
                  setSelectedId(wl.id);
                  setRenaming(false);
                  setConfirmDelete(false);
                  setActionError(null);
                }}
                className={`rounded-lg px-3 py-1.5 text-xs font-medium transition-colors ${
                  active
                    ? 'bg-stone-900 text-white'
                    : 'bg-stone-100 text-stone-700 hover:bg-stone-200'
                }`}
              >
                {wl.name} <span className="opacity-70">({wl.item_count})</span>
              </button>
            );
          })}
        </div>

        <form onSubmit={(e) => void handleCreate(e)} className="flex items-center gap-2">
          <input
            type="text"
            aria-label="New screener name"
            value={newName}
            onChange={(e) => setNewName(e.target.value)}
            placeholder="New screener name…"
            className="w-44 rounded-lg border border-stone-300 bg-white px-3 py-1.5 text-xs text-stone-900 placeholder:text-stone-400 focus:border-stone-500 focus:outline-none"
          />
          <button
            type="submit"
            className="rounded-lg bg-stone-900 px-3 py-1.5 text-xs font-medium text-white hover:bg-stone-800"
          >
            + Create
          </button>
        </form>
      </div>

      {listError && (
        <p role="alert" className="text-sm text-rose-600">
          {listError}
        </p>
      )}
      {actionError && (
        <p role="alert" className="text-sm text-rose-600">
          {actionError}
        </p>
      )}

      {watchlists && watchlists.length === 0 && (
        <section className="rounded-xl border border-stone-200 bg-white px-6 py-12 text-center">
          <h2 className="text-base font-medium text-stone-900">No Screeners Yet</h2>
          <p className="mt-1 text-sm text-stone-500">
            Create your first screener above, or add stocks from the{' '}
            <Link to="/stocks" className="font-medium text-stone-900 underline underline-offset-2">
              All Stocks
            </Link>{' '}
            tab.
          </p>
        </section>
      )}

      {selectedId !== null && (
        <section className="overflow-hidden rounded-xl border border-stone-200 bg-white">
          <div className="flex flex-col gap-4 border-b border-stone-100 p-5 sm:flex-row sm:items-center sm:justify-between">
            <div>
              {!renaming ? (
                <div className="flex flex-wrap items-center gap-3">
                  <h2 className="text-lg font-semibold text-stone-900">
                    {detail?.name ?? 'Screener'}
                  </h2>
                  <button
                    type="button"
                    onClick={() => {
                      setRenameDraft(detail?.name ?? '');
                      setRenaming(true);
                      setConfirmDelete(false);
                      setActionError(null);
                    }}
                    className="text-xs text-stone-500 hover:text-stone-900"
                  >
                    Rename
                  </button>
                  {!confirmDelete ? (
                    <button
                      type="button"
                      onClick={() => setConfirmDelete(true)}
                      className="text-xs text-rose-600 hover:text-rose-800"
                    >
                      Delete
                    </button>
                  ) : (
                    <span className="inline-flex items-center gap-2 text-xs">
                      <button
                        type="button"
                        onClick={() => void handleDelete()}
                        className="rounded bg-rose-600 px-2 py-0.5 font-medium text-white hover:bg-rose-700"
                      >
                        Confirm delete
                      </button>
                      <button
                        type="button"
                        onClick={() => setConfirmDelete(false)}
                        className="text-stone-500 hover:text-stone-800"
                      >
                        Cancel
                      </button>
                    </span>
                  )}
                </div>
              ) : (
                <form onSubmit={(e) => void handleRename(e)} className="flex items-center gap-2">
                  <input
                    type="text"
                    aria-label="Rename screener"
                    value={renameDraft}
                    onChange={(e) => setRenameDraft(e.target.value)}
                    className="rounded-md border border-stone-300 px-2.5 py-1 text-sm text-stone-900"
                  />
                  <button
                    type="submit"
                    className="rounded-md bg-stone-900 px-2.5 py-1 text-xs font-medium text-white"
                  >
                    Save
                  </button>
                  <button
                    type="button"
                    onClick={() => setRenaming(false)}
                    className="text-xs text-stone-500"
                  >
                    Cancel
                  </button>
                </form>
              )}
            </div>

            <StockSearch onSelect={(item) => void handleAddStock(item)} />
          </div>

          {detailLoading && !detail && (
            <p className="px-5 py-12 text-center text-sm text-stone-500">Loading screener…</p>
          )}
          {detailError && (
            <p role="alert" className="px-5 py-10 text-center text-sm text-rose-600">
              {detailError}
            </p>
          )}
          {detail && detail.items.length === 0 && (
            <p className="px-5 py-12 text-center text-sm text-stone-500">
              This screener is empty. Search for a stock above or add stocks from All Stocks.
            </p>
          )}

          {detail && detail.items.length > 0 && (
            <div className="overflow-x-auto">
              <table className="min-w-full divide-y divide-stone-200 text-left text-sm">
                <thead className="bg-stone-50 text-xs font-medium text-stone-600">
                  <tr>
                    <th className="sticky left-0 z-10 bg-stone-50 px-4 py-3">Stock</th>
                    <th className="px-3 py-3 text-right">Close</th>
                    <th className="px-3 py-3 text-right">1D Change</th>
                    {DEFAULT_SCREENER_COLUMNS.map((col) => (
                      <th key={col} className="whitespace-nowrap px-3 py-3 text-right">
                        {METRIC_META[col]?.label ?? col}
                      </th>
                    ))}
                    <th className="px-3 py-3 text-right">Actions</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-stone-100">
                  {detail.items.map((item) => {
                    const pos = item.change === null || item.change >= 0;
                    return (
                      <tr key={item.listing_id} className="hover:bg-stone-50/70">
                        <td className="sticky left-0 bg-white px-4 py-3">
                          <div className="flex flex-col">
                            <Link
                              to={`/companies/${item.company_id}`}
                              className="font-medium text-stone-900 hover:underline"
                            >
                              {item.company_name}
                            </Link>
                            <div className="mt-0.5 flex items-center gap-2 text-xs text-stone-500">
                              <Link
                                to={`/stocks/${item.exchange}/${item.symbol}`}
                                className="rounded bg-stone-100 px-1.5 py-0.5 text-[11px] font-medium text-stone-700 hover:bg-stone-200"
                              >
                                {item.exchange}:{item.symbol}
                              </Link>
                              {item.sector && <span>{item.sector}</span>}
                            </div>
                          </div>
                        </td>
                        <td className="whitespace-nowrap px-3 py-3 text-right tabular-nums">
                          <div className="font-medium text-stone-900">
                            {formatInr(item.latest_close)}
                          </div>
                          {item.latest_price_date && (
                            <div className="text-[11px] text-stone-400">
                              {formatDate(item.latest_price_date)}
                            </div>
                          )}
                        </td>
                        <td
                          className={`whitespace-nowrap px-3 py-3 text-right text-xs font-medium tabular-nums ${
                            item.change === null
                              ? 'text-stone-400'
                              : pos
                                ? 'text-emerald-700'
                                : 'text-rose-700'
                          }`}
                        >
                          {item.change === null
                            ? '—'
                            : `${formatSignedInr(item.change)} (${formatSignedPercent(item.change_pct)})`}
                        </td>
                        {DEFAULT_SCREENER_COLUMNS.map((col) => {
                          const cell = item.metrics[col];
                          const meta = METRIC_META[col] ?? { label: col, format: 'number' };
                          const isNull = !cell || cell.value === null;
                          return (
                            <td
                              key={col}
                              title={isNull ? formatMissingReason(cell?.missing_reason) : undefined}
                              className={`whitespace-nowrap px-3 py-3 text-right tabular-nums ${
                                isNull ? 'text-stone-400' : 'text-stone-800'
                              }`}
                            >
                              {formatMetricValue(cell?.value ?? null, meta.format)}
                            </td>
                          );
                        })}
                        <td className="whitespace-nowrap px-3 py-3 text-right">
                          <button
                            type="button"
                            onClick={() => void handleRemoveItem(item.listing_id)}
                            className="text-xs text-stone-500 hover:text-rose-700"
                          >
                            Remove
                          </button>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </section>
      )}
    </div>
  );
}
