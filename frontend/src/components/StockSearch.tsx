import { useEffect, useId, useRef, useState } from 'react';
import { searchListings, type ListingSearchItem } from '../api/listings.ts';

interface StockSearchProps {
  onSelect: (listing: ListingSearchItem) => void;
}

interface SearchState {
  key: string;
  items: ListingSearchItem[];
  error: string | null;
}

/** Debounced NSE/BSE stock search input with keyboard-accessible results dropdown. */
export function StockSearch({ onSelect }: StockSearchProps) {
  const listboxId = useId();
  const containerRef = useRef<HTMLDivElement>(null);

  const [query, setQuery] = useState('');
  const [searchState, setSearchState] = useState<SearchState | null>(null);
  const [open, setOpen] = useState(false);
  const [activeIndex, setActiveIndex] = useState(0);

  const trimmed = query.trim();

  useEffect(() => {
    if (!trimmed) return;

    const controller = new AbortController();
    const timer = window.setTimeout(() => {
      searchListings(trimmed, { limit: 12, signal: controller.signal })
        .then((res) => {
          setSearchState({ key: trimmed, items: res.items, error: null });
          setActiveIndex(0);
        })
        .catch((err: unknown) => {
          if (err instanceof DOMException && err.name === 'AbortError') return;
          setSearchState({
            key: trimmed,
            items: [],
            error: 'Search failed. Check that the backend is running.',
          });
        });
    }, 180);

    return () => {
      window.clearTimeout(timer);
      controller.abort();
    };
  }, [trimmed]);

  const loading = Boolean(trimmed && searchState?.key !== trimmed);
  const results = trimmed && searchState?.key === trimmed ? searchState.items : [];
  const error = trimmed && searchState?.key === trimmed ? searchState.error : null;

  function selectItem(item: ListingSearchItem) {
    onSelect(item);
    setQuery('');
    setSearchState(null);
    setOpen(false);
    setActiveIndex(0);
  }

  function handleKeyDown(event: React.KeyboardEvent<HTMLInputElement>) {
    if (!open || results.length === 0) {
      if (event.key === 'Escape') setOpen(false);
      return;
    }
    if (event.key === 'ArrowDown') {
      event.preventDefault();
      setActiveIndex((prev) => (prev + 1) % results.length);
    } else if (event.key === 'ArrowUp') {
      event.preventDefault();
      setActiveIndex((prev) => (prev <= 0 ? results.length - 1 : prev - 1));
    } else if (event.key === 'Enter') {
      const selected = results[activeIndex];
      if (selected) {
        event.preventDefault();
        selectItem(selected);
      }
    } else if (event.key === 'Escape') {
      setOpen(false);
    }
  }

  const showDropdown = open && trimmed.length > 0;

  return (
    <div
      ref={containerRef}
      className="relative w-full max-w-md"
      onBlur={(e) => {
        if (!containerRef.current?.contains(e.relatedTarget as Node | null)) {
          setOpen(false);
        }
      }}
    >
      <label htmlFor="stock-search-input" className="sr-only">
        Search NSE or BSE stocks
      </label>
      <div className="relative">
        <input
          id="stock-search-input"
          type="search"
          role="combobox"
          aria-expanded={showDropdown}
          aria-controls={listboxId}
          aria-autocomplete="list"
          aria-activedescendant={
            showDropdown && results.length > 0 ? `${listboxId}-opt-${activeIndex}` : undefined
          }
          value={query}
          onChange={(e) => {
            setQuery(e.target.value);
            setOpen(true);
            setActiveIndex(0);
          }}
          onFocus={() => {
            if (trimmed.length > 0) setOpen(true);
          }}
          onKeyDown={handleKeyDown}
          placeholder="Search NSE / BSE symbol or company…"
          className="w-full rounded-lg border border-stone-300 bg-white px-3.5 py-2 text-sm text-stone-900 placeholder:text-stone-400 focus:border-stone-500 focus:outline-none"
        />
      </div>

      {showDropdown && (
        <div
          id={listboxId}
          role="listbox"
          aria-label="Matching stocks"
          className="absolute z-20 mt-1.5 max-h-72 w-full overflow-y-auto rounded-lg border border-stone-200 bg-white py-1 shadow-lg"
        >
          {loading && <p className="px-3.5 py-2.5 text-xs text-stone-500">Searching…</p>}
          {!loading && error && <p className="px-3.5 py-2.5 text-xs text-rose-600">{error}</p>}
          {!loading && !error && results.length === 0 && (
            <p className="px-3.5 py-2.5 text-xs text-stone-500">
              No matching active listings found.
            </p>
          )}
          {!loading &&
            !error &&
            results.map((item, idx) => {
              const active = idx === activeIndex;
              return (
                <button
                  key={item.id}
                  id={`${listboxId}-opt-${idx}`}
                  type="button"
                  role="option"
                  aria-selected={active}
                  onMouseDown={(e) => e.preventDefault()}
                  onMouseEnter={() => setActiveIndex(idx)}
                  onClick={() => selectItem(item)}
                  className={`flex w-full items-center justify-between gap-3 px-3.5 py-2 text-left text-sm ${
                    active ? 'bg-stone-100' : 'hover:bg-stone-50'
                  }`}
                >
                  <div className="min-w-0">
                    <div className="flex items-center gap-2">
                      <span className="font-semibold text-stone-900">{item.symbol}</span>
                      <span className="rounded bg-stone-100 px-1.5 py-0.5 text-[10px] font-medium tracking-wide text-stone-600">
                        {item.exchange}
                      </span>
                    </div>
                    <p className="truncate text-xs text-stone-500">{item.company_name}</p>
                  </div>
                  {item.sector && (
                    <span className="shrink-0 text-xs text-stone-400">{item.sector}</span>
                  )}
                </button>
              );
            })}
        </div>
      )}
    </div>
  );
}
