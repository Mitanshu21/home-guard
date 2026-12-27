"use client";

import Link from "next/link";
import useSWR from "swr";
import { EventRow } from "@/components/EventRow";
import { LivePreview } from "@/components/LivePreview";
import { Stat } from "@/components/ui";
import { type Camera, fetcher, type HgEvent, type Stats } from "@/lib/api";

export default function Overview() {
  const { data: stats } = useSWR<Stats>("/stats", fetcher, { refreshInterval: 5000 });
  const { data: cameras } = useSWR<Camera[]>("/cameras", fetcher);
  const { data: events } = useSWR<{ items: HgEvent[] }>("/events?limit=6", fetcher, { refreshInterval: 3000 });

  return (
    <div className="space-y-8">
      <header>
        <h1 className="text-2xl font-semibold tracking-tight">Overview</h1>
        <p className="text-sm text-neutral-500">Last 24 hours across all cameras.</p>
      </header>
      <section className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <Stat label="Alerts" value={stats?.alerts_24h ?? "–"} />
        <Stat label="Critical" value={stats?.critical_24h ?? "–"} tone="text-danger" />
        <Stat label="Not acknowledged" value={stats?.unacknowledged ?? "–"} tone="text-detect" />
        <Stat label="Filtered by model" value={stats?.suppressed_24h ?? "–"} tone="text-neutral-400" />
      </section>
      <section className="grid gap-6 xl:grid-cols-[1fr_380px]">
        <div className={`grid content-start gap-4 ${(cameras?.length ?? 0) > 1 ? "md:grid-cols-2" : ""}`}>
          {cameras?.map((c) => (
            <Link key={c.id} href={`/cameras/${c.id}`} className="card block p-3 hover:border-neutral-600">
              <LivePreview cameraId={c.id} />
              <div className="mt-3 flex items-center justify-between">
                <span className="font-medium">{c.name}</span>
                <span className="text-xs text-neutral-500">
                  {c.zone_count} zones · {c.fps} fps
                </span>
              </div>
            </Link>
          ))}
          {cameras?.length === 0 && (
            <div className="card p-6 text-sm text-neutral-400">
              No cameras yet.{" "}
              <Link href="/settings" className="text-white underline">
                Add one in Settings
              </Link>
              .
            </div>
          )}
        </div>
        <div className="card p-3">
          <div className="flex items-center justify-between px-2 pb-2">
            <h2 className="font-medium">Recent events</h2>
            <Link href="/events" className="text-xs text-neutral-400 hover:text-white">
              View all
            </Link>
          </div>
          {events?.items.map((e) => (
            <Link key={e.id} href={`/events?id=${e.id}`}>
              <EventRow e={e} />
            </Link>
          ))}
          {events?.items.length === 0 && <p className="p-2 text-sm text-neutral-500">Nothing yet. That's good news.</p>}
        </div>
      </section>
    </div>
  );
}
