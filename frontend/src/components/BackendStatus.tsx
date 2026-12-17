import type { BackendStatus as Status } from '../api/health.ts';

type Display = 'checking' | 'online' | 'degraded' | 'offline';

const STYLES: Record<Display, { dot: string; label: string }> = {
  checking: { dot: 'bg-stone-300', label: 'Connecting…' },
  online: { dot: 'bg-emerald-500', label: 'Connected' },
  degraded: { dot: 'bg-amber-500', label: 'Database unavailable' },
  offline: { dot: 'bg-rose-500', label: 'Server unreachable' },
};

function display(status: Status): Display {
  if (status.state === 'online' && status.health.database !== 'ok') return 'degraded';
  return status.state;
}

/** A quiet status dot; details (version, environment, database) only on hover. */
export function BackendStatus({ status }: { status: Status }) {
  const { dot, label } = STYLES[display(status)];
  const title =
    status.state === 'online'
      ? `API v${status.health.version} (${status.health.environment}), database ${status.health.database}`
      : undefined;

  return (
    <span role="status" className="flex items-center gap-2 text-xs text-stone-500" title={title}>
      <span aria-hidden="true" className={`size-2 rounded-full ${dot}`} />
      {label}
    </span>
  );
}
