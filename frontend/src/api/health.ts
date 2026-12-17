import { useEffect, useState } from 'react';
import { apiGet } from './client.ts';

/** Mirrors the backend's HealthResponse schema (GET /api/v1/health). */
export interface HealthResponse {
  status: 'ok' | 'degraded';
  version: string;
  environment: string;
  database: 'ok' | 'unavailable';
}

export type BackendStatus =
  { state: 'checking' } | { state: 'online'; health: HealthResponse } | { state: 'offline' };

export function fetchHealth(signal?: AbortSignal): Promise<HealthResponse> {
  return apiGet<HealthResponse>('/health', { signal });
}

/** Checks the backend once on mount. */
export function useBackendStatus(): BackendStatus {
  const [status, setStatus] = useState<BackendStatus>({ state: 'checking' });

  useEffect(() => {
    const controller = new AbortController();
    fetchHealth(controller.signal)
      .then((health) => setStatus({ state: 'online', health }))
      .catch(() => {
        if (!controller.signal.aborted) setStatus({ state: 'offline' });
      });
    return () => controller.abort();
  }, []);

  return status;
}
