import type { BackendStatus as Status } from '../api/health.ts';

const STYLES: Record<Status['state'], { dot: string; label: string }> = {
  checking: { dot: 'bg-stone-300', label: 'Connecting…' },
  online: { dot: 'bg-emerald-500', label: 'Connected' },
  offline: { dot: 'bg-rose-500', label: 'Server unreachable' },
};

/** A quiet status dot; details (version, environment) only on hover. */
export function BackendStatus({ status }: { status: Status }) {
  const { dot, label } = STYLES[status.state];
  const title =
    status.state === 'online'
      ? `API v${status.health.version} (${status.health.environment})`
      : undefined;

  return (
    <span role="status" className="flex items-center gap-2 text-xs text-stone-500" title={title}>
      <span aria-hidden="true" className={`size-2 rounded-full ${dot}`} />
      {label}
    </span>
  );
}
