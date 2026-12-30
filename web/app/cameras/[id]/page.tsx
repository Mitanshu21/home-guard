"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useState } from "react";
import useSWR from "swr";
import { AiView } from "@/components/AiView";
import { ZoneEditor } from "@/components/ZoneEditor";
import { api, type Camera, fetcher } from "@/lib/api";

export default function CameraPage() {
  const { id } = useParams<{ id: string }>();
  const { data: cameras, mutate } = useSWR<Camera[]>("/cameras", fetcher, { refreshInterval: 5000 });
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
      {camera?.view_changed_at && (
        <div className="card border-danger p-4 text-sm">
          Some zones can't be found in the picture since {new Date(camera.view_changed_at).toLocaleString()}. They are hidden from the AI
          view and raise no alerts. They come back by themselves once their spot is in view and lit again. If it now looks different, delete
          the zone below and draw it again.
        </div>
      )}
      {camera?.has_sound === false && (
        <p className="text-sm text-neutral-400">This camera sends no sound, so crying alerts are off for it. Everything else works.</p>
      )}
      {view === "ai" ? (
        <AiView cameraId={id} />
      ) : (
        <iframe
          title="Live video"
          src={`/api/live/stream.html?src=${id}&mode=mse`}
          className="aspect-video w-full rounded-lg border-0 bg-black"
          allow="autoplay"
        />
      )}
      <section className="space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="text-lg font-semibold">Zones</h2>
            <p className="text-xs text-neutral-500">
              {camera?.scan_requested
                ? "Looking for sofas, beds, chairs and tables…"
                : camera?.zones_scanned_at
                  ? `Found automatically ${new Date(camera.zones_scanned_at).toLocaleString()}. Keep the ones you want, switch off the rest, or draw your own.`
                  : "Zones appear automatically once the detector sees the camera."}
            </p>
          </div>
          <button
            type="button"
            className="btn"
            disabled={camera?.scan_requested}
            onClick={async () => {
              await api(`/cameras/${id}/scan`, { method: "POST" });
              await mutate();
            }}
          >
            Find zones again
          </button>
        </div>
        <ZoneEditor cameraId={id} />
      </section>
    </div>
  );
}
