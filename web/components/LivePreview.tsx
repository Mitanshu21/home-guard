"use client";

import { useEffect, useState } from "react";
import { media } from "@/lib/api";

/** The detector's annotated frame (zones, boxes, alerts), refreshed every second. */
export function LivePreview({ cameraId, className = "" }: { cameraId: string; className?: string }) {
  const [tick, setTick] = useState(() => Date.now());
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    const t = setInterval(() => setTick(Date.now()), 1000);
    return () => clearInterval(t);
  }, []);
  return (
    <div className={`relative aspect-video overflow-hidden rounded-lg bg-black ${className}`}>
      {failed ? (
        <div className="grid h-full place-items-center text-sm text-neutral-500">Waiting for the detector…</div>
      ) : (
        // biome-ignore lint/performance/noImgElement: a 1 fps MJPEG-style refresh, not a static asset
        <img
          src={`${media(`live/${cameraId}.jpg`)}?t=${tick}`}
          alt="Detection view"
          className="h-full w-full object-contain"
          onError={() => setFailed(true)}
          onLoad={() => setFailed(false)}
        />
      )}
      <span className="absolute top-2 right-2 flex items-center gap-1.5 rounded bg-black/60 px-2 py-0.5 text-[11px] font-medium text-detect">
        <span className="size-1.5 animate-pulse rounded-full bg-detect" /> AI VIEW
      </span>
    </div>
  );
}
