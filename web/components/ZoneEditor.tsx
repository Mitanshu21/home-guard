"use client";

import { useEffect, useState } from "react";
import useSWR from "swr";
import { api, fetcher, KIND_LABEL, type Kind, media, type Zone } from "@/lib/api";
import { ZONE_COLOR as COLOR } from "@/lib/overlay";

const DEFAULT_WAIT: Record<Kind, number> = { furniture: 3, surface: 1, danger: 0.5 };
const HINT: Record<Kind, string> = {
  furniture: "Outline the sofa, bed or chair you want to protect.",
  surface: "Draw the strip just above the table or chair top, where feet would be when standing on it.",
  danger: "Outline stairs, a stove, a balcony door or any spot that should never be entered.",
};

/** Click on the frame to place corners; zones are stored as fractions so they fit any resolution. */
export function ZoneEditor({ cameraId }: { cameraId: string }) {
  const { data: zones, mutate } = useSWR<Zone[]>(`/cameras/${cameraId}/zones`, fetcher, { refreshInterval: 5000 });
  const [points, setPoints] = useState<[number, number][]>([]);
  const [kind, setKind] = useState<Kind>("furniture");
  const [name, setName] = useState("");
  const [error, setError] = useState("");
  const [still, setStill] = useState<{ url: string; drawn_at: string | null }>();
  // Zones that moved with the camera need the new picture under them, but never swap it while someone is drawing.
  const layout = JSON.stringify(zones?.map((z) => z.points));
  const drawing = points.length > 0;
  // biome-ignore lint/correctness/useExhaustiveDependencies: a changed layout is the reason to reload
  useEffect(() => {
    if (drawing) return;
    // Fetched by hand for its time: the detector must know which picture a zone was drawn on if the camera moves
    const stop = new AbortController();
    const load = async () => {
      const res = await fetch(`${media(`live/${cameraId}.raw.jpg`)}?t=${Date.now()}`, { signal: stop.signal });
      if (!res.ok) return;
      const saved = res.headers.get("last-modified");
      const url = URL.createObjectURL(await res.blob());
      if (stop.signal.aborted) return URL.revokeObjectURL(url);
      setStill({ url, drawn_at: saved && new Date(saved).toISOString() });
    };
    const reload = () => void load().catch(() => {}); // no picture yet, or the page was left
    reload();
    const timer = setInterval(reload, 5000); // the detector remembers the pictures of the last five minutes
    return () => {
      clearInterval(timer);
      stop.abort();
    };
  }, [cameraId, layout, drawing]);
  useEffect(() => () => URL.revokeObjectURL(still?.url ?? ""), [still]);

  const click = (e: React.MouseEvent<SVGSVGElement>) => {
    const r = e.currentTarget.getBoundingClientRect();
    const round = (v: number) => Math.round(Math.min(1, Math.max(0, v)) * 1000) / 1000;
    setPoints((p) => [...p, [round((e.clientX - r.left) / r.width), round((e.clientY - r.top) / r.height)]]);
  };
  const save = async () => {
    setError("");
    try {
      await api(`/cameras/${cameraId}/zones`, {
        method: "POST",
        json: { name: name || KIND_LABEL[kind], kind, points, drawn_at: still?.drawn_at },
      });
      setPoints([]);
      setName("");
      await mutate();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not save");
    }
  };
  const remove = async (id: string) => {
    await api(`/zones/${id}`, { method: "DELETE" });
    await mutate();
  };
  const toggle = async (z: Zone) => {
    await api(`/zones/${z.id}`, { method: "PATCH", json: { enabled: !z.enabled } });
    await mutate();
  };
  const keep = async (z: Zone) => {
    await api(`/zones/${z.id}`, { method: "PATCH", json: { keep: true } });
    await mutate();
  };

  return (
    <div className="grid gap-6 lg:grid-cols-[1fr_320px]">
      <div className="relative aspect-video overflow-hidden rounded-lg bg-black">
        {/* biome-ignore lint/performance/noImgElement: authenticated media from the API */}
        {still && <img src={still.url} alt="Camera frame" className="absolute inset-0 h-full w-full object-contain" />}
        <svg viewBox="0 0 1 1" preserveAspectRatio="none" className="absolute inset-0 h-full w-full cursor-crosshair" onClick={click}>
          <title>Zones</title>
          {zones?.map((z) => (
            <polygon
              key={z.id}
              points={z.points.map((p) => p.join(",")).join(" ")}
              fill={COLOR[z.kind]}
              fillOpacity={z.enabled ? 0.18 : 0.05}
              stroke={COLOR[z.kind]}
              strokeWidth={0.003}
            />
          ))}
          {points.length > 0 && (
            <polygon
              points={points.map((p) => p.join(",")).join(" ")}
              fill={COLOR[kind]}
              fillOpacity={0.3}
              stroke="#fff"
              strokeWidth={0.003}
              strokeDasharray="0.01 0.006"
            />
          )}
          {points.map(([x, y]) => (
            <circle key={`${x}-${y}`} cx={x} cy={y} r={0.006} fill="#fff" />
          ))}
        </svg>
      </div>
      <div className="space-y-5">
        <div className="card space-y-3 p-4">
          <div className="font-medium">New zone</div>
          <div className="grid grid-cols-3 gap-1 rounded-lg bg-ink p-1">
            {(Object.keys(KIND_LABEL) as Kind[]).map((k) => (
              <button
                key={k}
                type="button"
                onClick={() => setKind(k)}
                className={`rounded-md px-2 py-1.5 text-xs ${kind === k ? "bg-white/10 text-white" : "text-neutral-500"}`}
              >
                {KIND_LABEL[k]}
              </button>
            ))}
          </div>
          <p className="text-xs text-neutral-500">{HINT[kind]}</p>
          <input value={name} onChange={(e) => setName(e.target.value)} placeholder="Name, e.g. sofa" className="input" />
          <div className="flex gap-2">
            <button type="button" className="btn-primary" disabled={points.length < 3} onClick={save}>
              Save zone
            </button>
            <button type="button" className="btn" disabled={!points.length} onClick={() => setPoints((p) => p.slice(0, -1))}>
              Undo point
            </button>
          </div>
          <p className="text-xs text-neutral-500">
            {points.length} point{points.length === 1 ? "" : "s"} placed. Click the frame to add more.
          </p>
          {error && <p className="text-xs text-danger">{error}</p>}
        </div>
        <div className="card divide-y divide-line">
          {zones?.map((z) => (
            <div key={z.id} className="flex items-center gap-3 p-3 text-sm">
              <span className="size-3 rounded-sm" style={{ background: COLOR[z.kind] }} />
              <div className="min-w-0 flex-1">
                <div className="flex items-center gap-1.5 truncate font-medium">
                  {z.name}
                  {z.source === "auto" && <span className="rounded bg-white/10 px-1.5 text-[10px] font-normal text-neutral-400">auto</span>}
                </div>
                <div className="text-xs text-neutral-500">
                  {KIND_LABEL[z.kind]} · {z.subjects.join(", ")} · alerts after {z.dwell_s ?? DEFAULT_WAIT[z.kind]} s
                </div>
              </div>
              {z.source === "auto" && (
                <button type="button" className="text-xs text-neutral-400 hover:text-white" onClick={() => keep(z)}>
                  Keep
                </button>
              )}
              <button type="button" className="text-xs text-neutral-400 hover:text-white" onClick={() => toggle(z)}>
                {z.enabled ? "On" : "Off"}
              </button>
              <button type="button" className="text-xs text-neutral-500 hover:text-danger" onClick={() => remove(z.id)}>
                Delete
              </button>
            </div>
          ))}
          {zones?.length === 0 && (
            <p className="p-3 text-sm text-neutral-500">No zones yet. Sofas, beds, chairs and tables are found automatically.</p>
          )}
        </div>
      </div>
    </div>
  );
}
