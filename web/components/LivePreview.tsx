"use client";

import { useEffect, useState } from "react";
import useSWR from "swr";
import { type CameraStatus, fetcher, media } from "@/lib/api";

const STALE_S = 30;

/** The detector's annotated frame (zones, boxes, alerts), refreshed every second. Keeps retrying and says why it's blank. */
export function LivePreview({ cameraId, className = "" }: { cameraId: string; className?: string }) {
  const [tick, setTick] = useState(() => Date.now());
  const [failed, setFailed] = useState(false);
  const { data: status } = useSWR<CameraStatus>(failed ? `/cameras/${cameraId}/status` : null, fetcher, {
    refreshInterval: 5000,
  });
  useEffect(() => {
    const t = setInterval(() => setTick(Date.now()), 1000);
    return () => clearInterval(t);
  }, []);
  return (
    <div className={`relative aspect-video overflow-hidden rounded-lg bg-black ${className}`}>
      {/* biome-ignore lint/performance/noImgElement: a 1 fps MJPEG-style refresh, not a static asset */}
      <img
        src={`${media(`live/${cameraId}.jpg`)}?t=${tick}`}
        alt="Detection view"
        className={`h-full w-full object-contain ${failed ? "invisible" : ""}`}
        onError={() => setFailed(true)}
        onLoad={() => setFailed(false)}
      />
      {failed && (
        <div className="absolute inset-0 grid place-items-center p-6 text-center text-sm text-neutral-400">
          <Reason status={status} />
        </div>
      )}
      <span className="absolute top-2 right-2 flex items-center gap-1.5 rounded bg-black/60 px-2 py-0.5 text-[11px] font-medium text-detect">
        <span className="size-1.5 animate-pulse rounded-full bg-detect" /> AI VIEW
      </span>
    </div>
  );
}

function Reason({ status }: { status?: CameraStatus }) {
  if (status?.problem) return <p>{status.problem}. Fix it in Settings, Cameras.</p>;
  if (status?.preview_age_s != null && status.preview_age_s > STALE_S)
    return <p>The detector's last picture is {status.preview_age_s} s old: it lost the camera and keeps reconnecting.</p>;
  return (
    <p>
      Waiting for the detector's first picture. If this stays, check that the detector is running (<code>docker compose logs detector</code>
      ) and that the camera address plays in a browser.
    </p>
  );
}
