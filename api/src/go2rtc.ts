import type { FastifyBaseLogger } from "fastify";
import type { Sql } from "./db.js";
import type { SecretBox } from "./secrets.js";

/** Register each camera in go2rtc under its id, so the dashboard and detector share one camera connection. */
export async function syncStreams(sql: Sql, box: SecretBox, base: string | undefined, log: FastifyBaseLogger): Promise<void> {
  if (!base) return;
  const cameras = await sql<{ id: string; source: string }[]>`select id, source from cameras`;
  for (const { id, source: stored } of cameras) {
    const source = box.open(stored);
    const src = source.includes("://") ? source : `ffmpeg:${source}#video=h264`; // files (demo cameras) need transcoding
    const url = `${base}/api/streams?name=${encodeURIComponent(id)}&src=${encodeURIComponent(src)}`;
    const res = await fetch(url, { method: "PUT", signal: AbortSignal.timeout(5_000) }).catch((err: Error) => err);
    if (res instanceof Error || !res.ok)
      log.warn({ camera: id, error: res instanceof Error ? res.message : res.status }, "go2rtc sync failed");
  }
}

export async function removeStream(base: string | undefined, id: string): Promise<void> {
  if (base) await fetch(`${base}/api/streams?src=${encodeURIComponent(id)}`, { method: "DELETE" }).catch(() => undefined);
}
