"use client";

import { useEffect, useRef, useState } from "react";
import useSWR from "swr";
import { type CameraStatus, fetcher, media } from "@/lib/api";

const STALE_S = 30;
const RETRY_MS = 1000;
const STALL_MS = 10_000;

/** The detector's annotated frame (zones, boxes, alerts), refreshed every `intervalMs`. Keeps retrying and says why it's blank. */
export function LivePreview({
  cameraId,
  intervalMs = 1000,
  className = "",
}: {
  cameraId: string;
  intervalMs?: number;
  className?: string;
}) {
  const [tick, setTick] = useState(() => Date.now());
  const [failed, setFailed] = useState(false);
  const { data: status } = useSWR<CameraStatus>(failed ? `/cameras/${cameraId}/status` : null, fetcher, {
    refreshInterval: 5000,
  });
  // Ask for the next picture only once this one has arrived, so a slow connection gets fewer pictures, not a backlog.
  const timer = useRef<ReturnType<typeof setTimeout>>(undefined);
  useEffect(() => () => clearTimeout(timer.current), []);
  // If a request hangs, or its load event is missed while the page starts up, carry on instead of freezing.
  // biome-ignore lint/correctness/useExhaustiveDependencies: restarts with every new picture
  useEffect(() => {
    const stalled = setTimeout(() => setTick(Date.now()), STALL_MS);
    return () => clearTimeout(stalled);
  }, [tick]);
  const next = (gapMs: number) => {
    clearTimeout(timer.current);
    timer.current = setTimeout(() => setTick(Date.now()), Math.max(0, tick + gapMs - Date.now()));
  };
  return (
    <div className={`relative aspect-video overflow-hidden rounded-lg bg-black ${className}`}>
      {/* biome-ignore lint/performance/noImgElement: an MJPEG-style refresh, not a static asset */}
      <img
        src={`${media(`live/${cameraId}.jpg`)}?t=${tick}`}
        alt="Detection view"
        className={`h-full w-full object-contain ${failed ? "invisible" : ""}`}
        onError={() => {
          setFailed(true);
          next(RETRY_MS);
        }}
        onLoad={() => {
          setFailed(false);
          next(intervalMs);
        }}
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
