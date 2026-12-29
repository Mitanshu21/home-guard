"use client";

import { useEffect, useRef, useState } from "react";
import useSWR from "swr";
import { LivePreview } from "@/components/LivePreview";
import { fetcher, type Zone } from "@/lib/api";
import { boxesAt, draw, type Frame } from "@/lib/overlay";

const STALL_MS = 5000;
const MAX_WAIT_MS = 1500;

/**
 * The live video with the detector's boxes drawn over it, so it moves as smoothly as the camera does. The video is
 * held back a moment, until the boxes on both sides of each picture are known, so they sit on the subject. Until the video plays, or where the browser
 * can't play it, the detector's own annotated pictures are shown instead.
 */
export function AiView({ cameraId }: { cameraId: string }) {
  const { data: zones } = useSWR<Zone[]>(`/cameras/${cameraId}/zones`, fetcher, { refreshInterval: 5000 });
  const [playing, setPlaying] = useState(false);
  const player = useRef<HTMLIFrameElement>(null);
  const canvas = useRef<HTMLCanvasElement>(null);
  const latestZones = useRef<Zone[]>([]);
  latestZones.current = zones ?? [];

  useEffect(() => {
    const frames: Frame[] = [];
    const waits: number[] = [];
    const source = new EventSource(`/api/cameras/${cameraId}/detections`);
    source.onmessage = (e) => {
      const { age_ms, boxes, alerts } = JSON.parse(e.data);
      const now = performance.now();
      const before = frames.at(-1);
      frames.push({ at: now - age_ms, boxes, alerts });
      if (before) waits.push(now - before.at); // how long a picture just after `before` had to wait for this frame
      if (waits.length > 40) waits.shift();
      if (frames.length > 300) frames.shift();
    };

    let video: HTMLVideoElement | null = null;
    let raf = 0;
    let shown = -1; // media time of the picture last drawn on
    let shownAt = performance.now();
    let end = 0;
    let heldAt = 0;
    const arrivals: number[] = []; // recent (clock - media time) as each piece of video came in

    let onScreen = -1; // media time of the exact picture on screen; currentTime runs on between pictures
    const presented: VideoFrameRequestCallback = (_now, { mediaTime }) => {
      onScreen = mediaTime;
      video?.requestVideoFrameCallback(presented);
    };

    const tick = () => {
      raf = requestAnimationFrame(tick);
      const now = performance.now();
      const found = player.current?.contentDocument?.querySelector("video") ?? null;
      if (found !== video) {
        video = found;
        arrivals.length = 0;
        onScreen = -1;
        if (video && "requestVideoFrameCallback" in video) video.requestVideoFrameCallback(presented);
        const label = player.current?.contentDocument?.querySelector<HTMLElement>(".info");
        if (label) label.style.display = "none"; // go2rtc's own caption, under our badge
      }
      const c = canvas.current;
      if (!video || !c) return;
      video.controls = false;
      const { buffered, currentTime } = video;
      const newest = buffered.length ? buffered.end(buffered.length - 1) : 0;
      if (newest !== end) {
        end = newest;
        arrivals.push(now - newest * 1000);
        if (arrivals.length > 60) arrivals.shift();
      }
      const picture = onScreen >= 0 ? onScreen : currentTime; // Firefox before 132 has no frame callback
      if (picture !== shown && video.readyState >= 2) {
        shown = picture;
        shownAt = now;
      }
      setPlaying(shown > 0 && now - shownAt < STALL_MS);

      const { clientWidth: cw, clientHeight: ch } = c;
      const dpr = window.devicePixelRatio;
      if (c.width !== Math.round(cw * dpr) || c.height !== Math.round(ch * dpr)) {
        c.width = Math.round(cw * dpr);
        c.height = Math.round(ch * dpr);
      }
      const ctx = c.getContext("2d");
      if (!ctx || !video.videoWidth || !arrivals.length) return;
      const scale = Math.min(cw / video.videoWidth, ch / video.videoHeight); // the player letterboxes other shapes
      const [w, h] = [video.videoWidth * scale, video.videoHeight * scale];
      ctx.setTransform(1, 0, 0, 1, 0, 0);
      ctx.clearRect(0, 0, c.width, c.height);
      ctx.setTransform(dpr, 0, 0, dpr, ((cw - w) / 2) * dpr, ((ch - h) / 2) * dpr);
      const arrived = shown * 1000 + Math.min(...arrivals); // the least delayed piece gives the true offset
      // Fall back in one small step when the picture is ahead of its boxes; the player keeps that distance afterwards.
      const sorted = [...waits].sort((a, b) => a - b);
      const wait = Math.min(MAX_WAIT_MS, (sorted[Math.floor(sorted.length * 0.9)] ?? 0) + 50);
      const short = wait - (now - (currentTime * 1000 + Math.min(...arrivals)));
      if (waits.length >= 10 && short > 50 && now - heldAt > 2000 && !video.seeking) {
        heldAt = now;
        video.currentTime = Math.max(buffered.start(buffered.length - 1), currentTime - short / 1000);
      }
      const { boxes, alerts } = boxesAt(frames, arrived);
      draw(ctx, w, h, latestZones.current, boxes, alerts);
    };
    tick();
    return () => {
      cancelAnimationFrame(raf);
      source.close();
    };
  }, [cameraId]);

  return (
    <div className="relative aspect-video overflow-hidden rounded-lg bg-black">
      <iframe
        ref={player}
        title="Live video"
        src={`/api/live/stream.html?src=${cameraId}&mode=mse`}
        className="pointer-events-none absolute inset-0 h-full w-full border-0"
        allow="autoplay"
      />
      <canvas ref={canvas} data-testid="overlay" className="pointer-events-none absolute inset-0 h-full w-full" />
      {!playing && (
        <div className="absolute inset-0">
          <LivePreview cameraId={cameraId} intervalMs={200} />
        </div>
      )}
      <span className="absolute top-2 right-2 flex items-center gap-1.5 rounded bg-black/60 px-2 py-0.5 text-[11px] font-medium text-detect">
        <span className="size-1.5 animate-pulse rounded-full bg-detect" /> AI VIEW
      </span>
    </div>
  );
}
