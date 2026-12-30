import type { FastifyBaseLogger } from "fastify";
import type { Sql } from "./db.js";
import { PUSH_SOURCE } from "./push.js";
import type { SecretBox } from "./secrets.js";

/** Register each camera in go2rtc under its id, so the dashboard and detector share one camera connection. */
/**
 * What go2rtc should pull for a camera. RTSP, RTMP and go2rtc's own schemes pass through untouched; HTTP (MJPEG from phone
 * camera apps), browser-pushed phone cameras and video files are transcoded to H.264 so browsers can play them.
 * IP Webcam on Android sends its sound at an address of its own. go2rtc asks for it only when someone wants sound, so a phone
 * without it still shows video.
 */
export function streamSources(id: string, source: string, pushBase: string): string[] {
  // MJPEG carries no timestamps and FFmpeg then assumes 25 fps: a slower phone stutters, a faster one falls behind.
  // The "live" input in deploy/go2rtc.yaml stamps each picture with the time it arrives.
  if (source === PUSH_SOURCE) return [`ffmpeg:${pushBase}/internal/push/${id}.mjpeg#input=live#video=h264`];
  if (/^https?:\/\//i.test(source)) {
    const sound = /\/video$/.test(source) ? [`ffmpeg:${source.replace(/video$/, "audio.wav")}#input=sound#audio=opus`] : [];
    return [`ffmpeg:${source}#input=live#video=h264`, ...sound];
  }
  if (!source.includes("://")) return [`ffmpeg:${source}#video=h264#audio=opus`];
  return [source];
}

export async function syncStreams(
  sql: Sql,
  box: SecretBox,
  base: string | undefined,
  log: FastifyBaseLogger,
  pushBase: string,
): Promise<void> {
  if (!base) return;
  const cameras = await sql<{ id: string; source: string }[]>`select id, source from cameras`;
  for (const { id, source: stored } of cameras) {
    const source = box.open(stored);
    const src = streamSources(id, source, pushBase).map((s) => `&src=${encodeURIComponent(s)}`);
    const url = `${base}/api/streams?name=${encodeURIComponent(id)}${src.join("")}`;
    const res = await fetch(url, { method: "PUT", signal: AbortSignal.timeout(5_000) }).catch((err: Error) => err);
    if (res instanceof Error) {
      log.warn({ camera: id, error: res.message }, "go2rtc sync failed");
      continue;
    }
    // go2rtc adds the stream, then tries to save it to its config. The config is mounted read-only on purpose,
    // so camera passwords never land on disk; that refusal still means the stream is registered.
    const body = res.ok ? "" : await res.text();
    if (!res.ok && !body.includes("read-only")) log.warn({ camera: id, error: res.status, body: body.slice(0, 200) }, "go2rtc sync failed");
  }
}

export async function removeStream(base: string | undefined, id: string): Promise<void> {
  if (base) await fetch(`${base}/api/streams?src=${encodeURIComponent(id)}`, { method: "DELETE" }).catch(() => undefined);
}
