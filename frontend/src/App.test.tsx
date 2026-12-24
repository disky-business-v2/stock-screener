import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';
import App from './App.tsx';

function stubAppFetch(healthResponse: Promise<Response>) {
  return vi.fn((url: string) => {
    if (url === '/api/v1/health') return healthResponse;
    if (url === '/api/v1/screener/metrics') return Promise.resolve(Response.json({ items: [] }));
    if (url === '/api/v1/screener/sectors') return Promise.resolve(Response.json({ items: [] }));
    if (url === '/api/v1/screener/query') {
      return Promise.resolve(
        Response.json({ total: 0, limit: 25, offset: 0, columns: [], rows: [] }),
      );
    }
    return Promise.resolve(Response.json({}));
  });
}

describe('App', () => {
  it('renders the app title, navigation, and Connecting state', () => {
    vi.stubGlobal('fetch', stubAppFetch(new Promise(() => {})));
    render(<App />);
    expect(screen.getByRole('heading', { name: 'Stock Screener' })).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'All Stocks' })).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Screeners' })).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Technical Analyser' })).toBeInTheDocument();
    expect(screen.queryByRole('link', { name: 'Chart' })).not.toBeInTheDocument();
    expect(screen.queryByRole('link', { name: 'Watchlists' })).not.toBeInTheDocument();
    expect(screen.getByRole('status')).toHaveTextContent('Connecting…');
  });

  it('navigates to the Technical Analyser tab', async () => {
    const user = userEvent.setup();
    window.history.replaceState({}, '', '/');
    vi.stubGlobal('fetch', stubAppFetch(new Promise(() => {})));
    render(<App />);

    await user.click(screen.getByRole('link', { name: 'Technical Analyser' }));
    expect(
      await screen.findByRole('heading', { name: 'Technical Analyser' }),
    ).toBeInTheDocument();
    expect(screen.getByText(/Search for an NSE or BSE stock above/i)).toBeInTheDocument();
  });

  it('shows Connected with version details when the backend is healthy', async () => {
    const health = { status: 'ok', version: '0.1.0', environment: 'development', database: 'ok' };
    vi.stubGlobal('fetch', stubAppFetch(Promise.resolve(Response.json(health))));
    render(<App />);

    expect(await screen.findByText('Connected')).toBeInTheDocument();
    expect(screen.getByRole('status')).toHaveAttribute(
      'title',
      'API v0.1.0 (development), database ok',
    );
  });

  it('shows Database unavailable when the backend reports a degraded database', async () => {
    const health = {
      status: 'degraded',
      version: '0.1.0',
      environment: 'development',
      database: 'unavailable',
    };
    vi.stubGlobal('fetch', stubAppFetch(Promise.resolve(Response.json(health))));
    render(<App />);

    expect(await screen.findByText('Database unavailable')).toBeInTheDocument();
  });

  it('shows Server unreachable when the backend is down', async () => {
    vi.stubGlobal('fetch', stubAppFetch(Promise.reject(new TypeError('Failed to fetch'))));
    render(<App />);

    expect(await screen.findByText('Server unreachable')).toBeInTheDocument();
  });
});
