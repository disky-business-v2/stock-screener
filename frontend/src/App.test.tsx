import { render, screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import App from './App.tsx';

describe('App', () => {
  it('renders the app title', () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(() => new Promise(() => {})),
    );
    render(<App />);
    expect(screen.getByRole('heading', { name: 'Stock Screener' })).toBeInTheDocument();
    expect(screen.getByRole('status')).toHaveTextContent('Connecting…');
  });

  it('shows Connected with version details when the backend is healthy', async () => {
    const health = { status: 'ok', version: '0.1.0', environment: 'development', database: 'ok' };
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(Response.json(health)));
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
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(Response.json(health)));
    render(<App />);

    expect(await screen.findByText('Database unavailable')).toBeInTheDocument();
  });

  it('shows Server unreachable when the backend is down', async () => {
    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new TypeError('Failed to fetch')));
    render(<App />);

    expect(await screen.findByText('Server unreachable')).toBeInTheDocument();
  });
});
