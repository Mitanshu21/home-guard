"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useState } from "react";
import useSWR from "swr";
import { LivePreview } from "@/components/LivePreview";
import { ZoneEditor } from "@/components/ZoneEditor";
import { type Camera, fetcher } from "@/lib/api";

export default function CameraPage() {
  const { id } = useParams<{ id: string }>();
  const { data: cameras } = useSWR<Camera[]>("/cameras", fetcher);
  const [view, setView] = useState<"ai" | "live">("ai");
  const camera = cameras?.find((c) => c.id === id);

  return (
    <div className="space-y-8">
      <header className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight">{camera?.name ?? "Camera"}</h1>
          <p className="text-sm text-neutral-500">{camera?.source === "push" ? "Phone browser camera" : camera?.source}</p>
        </div>
        <div className="flex gap-1 rounded-lg border border-line p-1 text-sm">
          {(["ai", "live"] as const).map((v) => (
            <button
              key={v}
              type="button"
              onClick={() => setView(v)}
              className={`rounded-md px-3 py-1 ${view === v ? "bg-white/10" : "text-neutral-500"}`}
            >
              {v === "ai" ? "AI view" : "Live video"}
            </button>
          ))}
        </div>
      </header>
      {camera?.source === "push" && (
        <div className="card flex flex-wrap items-center justify-between gap-3 p-4 text-sm">
          <span>Open this camera's page on the phone you want to use, then tap Use this device.</span>
          <Link href={`/cameras/${id}/phone`} className="btn">
            Use this device
          </Link>
        </div>
      )}
      {view === "ai" ? (
        <LivePreview cameraId={id} />
      ) : (
        <iframe
          title="Live video"
          src={`/api/live/stream.html?src=${id}&mode=mse`}
          className="aspect-video w-full rounded-lg border-0 bg-black"
          allow="autoplay"
        />
      )}
      <section className="space-y-3">
        <h2 className="text-lg font-semibold">Zones</h2>
        <ZoneEditor cameraId={id} />
      </section>
    </div>
  );
}
