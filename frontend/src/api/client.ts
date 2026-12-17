/** Base URL of the backend API. The default goes through the Vite dev proxy. */
export const API_BASE_URL: string = import.meta.env.VITE_API_BASE_URL ?? '/api/v1';

/** A failed API call: `status` is the HTTP status, or null if the request never got a response. */
export class ApiError extends Error {
  readonly status: number | null;

  constructor(message: string, status: number | null) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
  }
}

async function extractErrorMessage(response: Response): Promise<string> {
  const fallback = `Request failed: ${response.status} ${response.statusText}`;
  const contentType = response.headers.get('content-type') ?? '';
  if (!contentType.includes('application/json')) return fallback;
  try {
    const data = (await response.json()) as { detail?: unknown };
    if (typeof data?.detail === 'string' && data.detail.trim()) {
      return data.detail;
    }
  } catch {
    return fallback;
  }
  return fallback;
}

async function apiRequest<T>(path: string, init: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`${API_BASE_URL}${path}`, init);
  } catch (error) {
    if (error instanceof DOMException && error.name === 'AbortError') throw error;
    throw new ApiError('Could not reach the server', null);
  }
  if (!response.ok) {
    throw new ApiError(await extractErrorMessage(response), response.status);
  }
  if (response.status === 204) {
    return undefined as T;
  }
  return (await response.json()) as T;
}

/** GET a JSON resource from the backend, e.g. `apiGet<HealthResponse>('/health')`. */
export function apiGet<T>(path: string, init?: RequestInit): Promise<T> {
  return apiRequest<T>(path, {
    ...init,
    headers: { Accept: 'application/json', ...init?.headers },
  });
}

/** POST a JSON body to the backend and parse the JSON response. */
export function apiPost<T>(path: string, body?: unknown, init?: RequestInit): Promise<T> {
  return apiRequest<T>(path, {
    ...init,
    method: 'POST',
    headers: {
      Accept: 'application/json',
      'Content-Type': 'application/json',
      ...init?.headers,
    },
    body: body !== undefined ? JSON.stringify(body) : undefined,
  });
}

/** PATCH a JSON body to the backend and parse the JSON response. */
export function apiPatch<T>(path: string, body?: unknown, init?: RequestInit): Promise<T> {
  return apiRequest<T>(path, {
    ...init,
    method: 'PATCH',
    headers: {
      Accept: 'application/json',
      'Content-Type': 'application/json',
      ...init?.headers,
    },
    body: body !== undefined ? JSON.stringify(body) : undefined,
  });
}

/** DELETE a resource on the backend (typically 204 No Content). */
export function apiDelete(path: string, init?: RequestInit): Promise<void> {
  return apiRequest<void>(path, {
    ...init,
    method: 'DELETE',
    headers: { Accept: 'application/json', ...init?.headers },
  });
}
