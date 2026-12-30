"use client";

import { useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";
import useSWRInfinite from "swr/infinite";
import { EventRow } from "@/components/EventRow";
import { KindBadge, StatusText } from "@/components/ui";
import { api, EVENT_LABEL, type EventKind, fetcher, type HgEvent, media } from "@/lib/api";

type Page = { items: HgEvent[]; next: number | null };

function Events() {
  const params = useSearchParams();
  const [kind, setKind] = useState<EventKind | "">("");
  const [open, setOpen] = useState<HgEvent | null>(null);
  const key = (_i: number, prev: Page | null) =>
    prev && !prev.next ? null : `/events?limit=20${kind ? `&kind=${kind}` : ""}${prev?.next ? `&before=${prev.next}` : ""}`;
  const { data, size, setSize, mutate } = useSWRInfinite<Page>(key, fetcher, { refreshInterval: 5000 });
  const items = data?.flatMap((p) => p.items) ?? [];

  useEffect(() => {
    const id = Number(params.get("id"));
    if (id && !open) setOpen(items.find((e) => e.id === id) ?? null);
  }, [params, items, open]);

  const ack = async (e: HgEvent) => {
    await api(`/events/${e.id}/ack`, { method: "POST" });
    setOpen({ ...e, acknowledged_at: new Date().toISOString() });
    await mutate();
  };

  return (
    <div className="space-y-6">
      <header className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight">Events</h1>
          <p className="text-sm text-neutral-500">Every detection, with its snapshot, clip and delivery status.</p>
        </div>
        <select value={kind} onChange={(e) => setKind(e.target.value as EventKind | "")} className="input w-48">
          <option value="">All kinds</option>
          {(Object.keys(EVENT_LABEL) as EventKind[]).map((k) => (
            <option key={k} value={k}>
              {EVENT_LABEL[k]}
            </option>
          ))}
        </select>
      </header>
      <div className="card divide-y divide-line p-2">
        {items.map((e) => (
          <EventRow key={e.id} e={e} onOpen={setOpen} />
        ))}
        {data && !items.length && <p className="p-4 text-sm text-neutral-500">No events.</p>}
      </div>
      {data?.at(-1)?.next && (
        <button type="button" className="btn" onClick={() => setSize(size + 1)}>
          Load more
        </button>
      )}

      {open && (
        <div
          className="fixed inset-0 z-10 flex justify-end bg-black/60"
          onClick={() => setOpen(null)}
          onKeyDown={(k) => k.key === "Escape" && setOpen(null)}
          role="presentation"
        >
          <aside
            className="h-full w-full max-w-2xl space-y-4 overflow-y-auto border-l border-line bg-panel p-6"
            onClick={(e) => e.stopPropagation()}
            onKeyDown={() => {}}
            role="dialog"
          >
            <div className="flex items-start justify-between gap-4">
              <div>
                <KindBadge kind={open.kind}>{EVENT_LABEL[open.kind]}</KindBadge>
                <h2 className="mt-2 text-xl font-semibold">{open.title}</h2>
                <p className="text-sm text-neutral-500">
                  {open.camera_name} · {new Date(open.created_at).toLocaleString()}
                </p>
              </div>
              <button type="button" className="btn" onClick={() => setOpen(null)}>
                Close
              </button>
            </div>
            {open.clip ? (
              <video
                key={open.clip}
                src={media(open.clip)}
                poster={open.snapshot ? media(open.snapshot) : undefined}
                controls
                autoPlay
                muted
                loop
                className="w-full rounded-lg bg-black"
              />
            ) : (
              // biome-ignore lint/performance/noImgElement: authenticated media from the API
              open.snapshot && <img src={media(open.snapshot)} alt="Snapshot" className="w-full rounded-lg" />
            )}
            <dl className="grid grid-cols-2 gap-4 text-sm">
              <div>
                <dt className="label">Confidence</dt>
                <dd>{Math.round(open.confidence * 100)}%</dd>
              </div>
              <div>
                <dt className="label">Severity</dt>
                <dd className={open.severity === "critical" ? "text-danger" : ""}>{open.severity}</dd>
              </div>
              <div>
                <dt className="label">Alert</dt>
                <dd>
                  <StatusText status={open.status} /> {open.deliveries > 0 && `· ${open.deliveries} channel(s)`}
                </dd>
              </div>
              <div>
                <dt className="label">Attempts</dt>
                <dd>{open.attempts}</dd>
              </div>
              {open.note && (
                <div className="col-span-2">
                  <dt className="label">Model check</dt>
                  <dd>{open.note}</dd>
                </div>
              )}
              {open.last_error && (
                <div className="col-span-2">
                  <dt className="label">Last error</dt>
                  <dd className="text-danger">{open.last_error}</dd>
                </div>
              )}
            </dl>
            {!open.acknowledged_at && (
              <button type="button" className="btn-primary" onClick={() => ack(open)}>
                Acknowledge
              </button>
            )}
          </aside>
        </div>
      )}
    </div>
  );
}

export default function EventsPage() {
  return (
    <Suspense>
      <Events />
    </Suspense>
  );
}
