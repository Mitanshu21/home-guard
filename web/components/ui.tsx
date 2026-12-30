import type { EventKind, HgEvent } from "@/lib/api";

const KIND_STYLE: Record<EventKind, string> = {
  furniture: "bg-furniture/15 text-furniture ring-furniture/30",
  surface: "bg-surface/15 text-surface ring-surface/30",
  danger: "bg-danger/15 text-danger ring-danger/30",
  crying: "bg-white/10 text-neutral-200 ring-white/20",
};
const STATUS_STYLE: Record<HgEvent["status"], string> = {
  sent: "text-detect",
  pending: "text-neutral-400",
  failed: "text-danger",
  suppressed: "text-neutral-500 line-through",
};

export function KindBadge({ kind, children }: { kind: EventKind; children?: React.ReactNode }) {
  return <span className={`rounded-md px-2 py-0.5 text-xs font-medium ring-1 ${KIND_STYLE[kind]}`}>{children ?? kind}</span>;
}

export function StatusText({ status }: { status: HgEvent["status"] }) {
  const label = { sent: "Alert sent", pending: "Sending", failed: "Not delivered", suppressed: "Model said no" }[status];
  return <span className={`text-xs ${STATUS_STYLE[status]}`}>{label}</span>;
}

export function Stat({ label, value, tone = "" }: { label: string; value: number | string; tone?: string }) {
  return (
    <div className="card p-4">
      <div className="label">{label}</div>
      <div className={`text-3xl font-semibold tabular-nums ${tone}`}>{value}</div>
    </div>
  );
}

export function timeAgo(iso: string): string {
  const s = Math.round((Date.now() - new Date(iso).getTime()) / 1000);
  if (s < 60) return `${s}s ago`;
  if (s < 3600) return `${Math.round(s / 60)}m ago`;
  if (s < 86400) return `${Math.round(s / 3600)}h ago`;
  return new Date(iso).toLocaleString();
}
