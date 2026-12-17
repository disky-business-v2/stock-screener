import { describe, expect, it, vi } from 'vitest';
import { ApiError, apiDelete, apiGet, apiPatch, apiPost } from './client.ts';

describe('API client', () => {
  it('requests the path under the API base URL and returns the JSON body', async () => {
    const fetchMock = vi.fn().mockResolvedValue(Response.json({ ok: true }));
    vi.stubGlobal('fetch', fetchMock);

    await expect(apiGet('/health')).resolves.toEqual({ ok: true });
    expect(fetchMock).toHaveBeenCalledWith(
      '/api/v1/health',
      expect.objectContaining({ headers: { Accept: 'application/json' } }),
    );
  });

  it('sends JSON bodies for POST/PATCH and handles 204 for DELETE', async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(Response.json({ id: 1 }, { status: 201 }))
      .mockResolvedValueOnce(Response.json({ id: 1, name: 'Renamed' }))
      .mockResolvedValueOnce(new Response(null, { status: 204 }));
    vi.stubGlobal('fetch', fetchMock);

    await expect(apiPost('/watchlists', { name: 'Core' })).resolves.toEqual({ id: 1 });
    await expect(apiPatch('/watchlists/1', { name: 'Renamed' })).resolves.toEqual({
      id: 1,
      name: 'Renamed',
    });
    await expect(apiDelete('/watchlists/1')).resolves.toBeUndefined();
  });

  it('throws an ApiError with server detail when available', async () => {
    vi.stubGlobal(
      'fetch',
      vi
        .fn()
        .mockResolvedValue(Response.json({ detail: 'Watchlist already exists' }, { status: 409 })),
    );

    const error = await apiPost('/watchlists', { name: 'Core' }).catch((e: unknown) => e);
    expect(error).toBeInstanceOf(ApiError);
    expect((error as ApiError).status).toBe(409);
    expect((error as ApiError).message).toBe('Watchlist already exists');
  });

  it('throws an ApiError with the status for a non-2xx non-JSON response', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response('nope', { status: 503 })));

    const error = await apiGet('/health').catch((e: unknown) => e);
    expect(error).toBeInstanceOf(ApiError);
    expect((error as ApiError).status).toBe(503);
  });

  it('throws an ApiError with a null status when the server cannot be reached', async () => {
    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new TypeError('Failed to fetch')));

    const error = await apiGet('/health').catch((e: unknown) => e);
    expect(error).toBeInstanceOf(ApiError);
    expect((error as ApiError).status).toBeNull();
  });
});
