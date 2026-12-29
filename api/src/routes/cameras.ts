import { stat } from "node:fs/promises";
import { join } from "node:path";
import type { FastifyInstance } from "fastify";
import { z } from "zod";
import type { Deps } from "../app.js";
import { removeStream, syncStreams } from "../go2rtc.js";

/** Catch the most common wrong address: a phone camera app's web page instead of its video stream. */
export function sourceProblem(source: string): string | null {
  if (!/^https?:\/\//i.test(source)) return null;
  try {
    if (new URL(source).pathname !== "/") return null;
  } catch {
    return "This address is not valid.";
  }
  return "This is the camera app's web page, not its video. Add the stream path, for IP Webcam: /video";
}

const Id = z.object({ id: z.string().uuid() });
const Camera = z.object({
  name: z.string().trim().min(1).max(80),
  // rtsp://user:pass@ip:554/stream2, http://phone:8080/video, "push" for a phone browser, or a file path for demo cameras
  source: z
    .string()
    .trim()
    .min(1)
    .superRefine((source, ctx) => {
      const problem = sourceProblem(source);
      if (problem) ctx.addIssue({ code: "custom", message: problem });
    }),
  fps: z.number().positive().max(30).default(5),
  enabled: z.boolean().default(true),
});
const Point = z.tuple([z.number().min(0).max(1), z.number().min(0).max(1)]);
const Zone = z.object({
  name: z.string().trim().min(1).max(60),
  kind: z.enum(["furniture", "surface", "danger"]),
  points: z.array(Point).min(3).max(50),
  subjects: z
    .array(z.enum(["pet", "baby"]))
    .min(1)
    .default(["pet", "baby"]),
  dwell_s: z.number().min(0).max(60).nullable().default(null),
  min_overlap: z.number().min(0).max(1).default(0.3),
  min_motion: z.number().min(0).max(1).default(0.02),
  cooldown_s: z.number().min(0).max(3600).default(60),
  enabled: z.boolean().default(true),
  drawn_at: z.iso.datetime().nullable().default(null), // Last-Modified of the still picture it was drawn on
});

/** Parse a PATCH body, keeping only the fields it sent: `.partial()` alone would fill in defaults and reset them. */
function sent<T extends z.ZodRawShape>(schema: z.ZodObject<T>, body: unknown) {
  const parsed = schema.partial().parse(body);
  return Object.fromEntries(Object.entries(parsed).filter(([k]) => k in (body as object))) as typeof parsed;
}

/** Never send camera passwords to the browser. */
export const mask = (source: string) => source.replace(/(\/\/[^:/@]+:)[^@]+@/, "$1***@");

export default async function cameraRoutes(app: FastifyInstance, { sql, config, box, log }: Deps) {
  const sync = () => void syncStreams(sql, box, config.GO2RTC_URL, log, config.PUSH_BASE_URL);
  const cameras = () => sql<{ source: string }[]>`
    select c.*, (select count(*)::int from zones z where z.camera_id = c.id) as zone_count from cameras c order by c.name`;

  app.get("/api/cameras", async () => (await cameras()).map((c) => ({ ...c, source: mask(box.open(c.source)) })));

  /** Why the AI view may be blank: how old the detector's last picture is, and any problem with the address. */
  app.get("/api/cameras/:id/status", async (req, reply) => {
    const { id } = Id.parse(req.params);
    const [cam] = await sql<{ source: string }[]>`select source from cameras where id = ${id}`;
    if (!cam) return reply.code(404).send({ error: "not found" });
    const mtime = await stat(join(config.MEDIA_DIR, "live", `${id}.jpg`)).then(
      (s) => s.mtimeMs,
      () => null,
    );
    return {
      preview_age_s: mtime === null ? null : Math.max(0, Math.round((Date.now() - mtime) / 1000)),
      problem: sourceProblem(box.open(cam.source)),
    };
  });

  /** Server-sent events: the detector's boxes for each analysed frame, to draw over the live video. */
  app.get("/api/cameras/:id/detections", async (req, reply) => {
    const { id } = Id.parse(req.params);
    reply.hijack();
    reply.raw.writeHead(200, { "content-type": "text/event-stream", "cache-control": "no-cache", "x-accel-buffering": "no" });
    reply.raw.write(": open\n\n");
    const ping = setInterval(() => reply.raw.write(": ping\n\n"), 25_000);
    const listening = sql.listen("detections", (message) => {
      // "<camera id> <json>". A slow browser skips frames instead of piling them up here.
      if (message.startsWith(id.toLowerCase()) && !reply.raw.writableNeedDrain)
        reply.raw.write(`data: ${message.slice(id.length + 1)}\n\n`);
    });
    req.raw.on("close", () => {
      clearInterval(ping);
      void listening.then(({ unlisten }) => unlisten());
    });
  });

  /** Find zones again on the next frame; the detector swaps its automatic zones and keeps the user's. */
  app.post("/api/cameras/:id/scan", async (req, reply) => {
    const { id } = Id.parse(req.params);
    const [row] = await sql`update cameras set scan_requested = true where id = ${id} returning id`;
    return row ? reply.code(202).send(row) : reply.code(404).send({ error: "not found" });
  });

  app.post("/api/cameras", async (req, reply) => {
    const c = Camera.parse(req.body);
    const [row] =
      await sql`insert into cameras ${sql({ ...c, source: box.seal(c.source) }, "name", "source", "fps", "enabled")} returning id`;
    sync();
    return reply.code(201).send(row);
  });

  app.patch("/api/cameras/:id", async (req, reply) => {
    const { id } = Id.parse(req.params);
    const patch = sent(Camera, req.body);
    if (patch.source?.includes("***"))
      delete patch.source; // masked value sent back unchanged
    else if (patch.source) patch.source = box.seal(patch.source);
    const keys = Object.keys(patch) as (keyof typeof patch)[];
    if (!keys.length) return { id };
    const [row] = await sql`update cameras set ${sql(patch, keys)} where id = ${id} returning id`;
    sync();
    return row ?? reply.code(404).send({ error: "not found" });
  });

  app.delete("/api/cameras/:id", async (req, reply) => {
    const { id } = Id.parse(req.params);
    await sql`delete from cameras where id = ${id}`;
    await removeStream(config.GO2RTC_URL, id);
    return reply.code(204).send();
  });

  app.get("/api/cameras/:id/zones", async (req) => {
    const { id } = Id.parse(req.params);
    return sql`select * from zones where camera_id = ${id} order by name`;
  });

  app.post("/api/cameras/:id/zones", async (req, reply) => {
    const { id } = Id.parse(req.params);
    const z = Zone.parse(req.body);
    const [row] = await sql`
      insert into zones (camera_id, name, kind, points, subjects, dwell_s, min_overlap, min_motion, cooldown_s, enabled, drawn_at)
      values (${id}, ${z.name}, ${z.kind}, ${sql.json(z.points)}::jsonb, ${z.subjects}::text[], ${z.dwell_s},
              ${z.min_overlap}, ${z.min_motion}, ${z.cooldown_s}, ${z.enabled}, ${z.drawn_at})
      returning *`;
    return reply.code(201).send(row);
  });

  app.patch("/api/zones/:id", async (req, reply) => {
    const { id } = Id.parse(req.params);
    const { points, drawn_at = null, ...rest } = sent(Zone, req.body);
    const keep = (req.body as { keep?: unknown }).keep === true;
    // Keeping or changing an automatic zone makes it the user's: re-scans leave it alone. Switching it off does not.
    const mine = keep || points || Object.keys(rest).some((k) => k !== "enabled");
    const patch = { ...rest, ...(points && { points: sql.json(points), drawn_at }), ...(mine && { source: "manual" }) };
    const keys = Object.keys(patch) as (keyof typeof patch)[];
    if (!keys.length) return reply.code(400).send({ error: "nothing to update" });
    const [row] = await sql`update zones set ${sql(patch, keys)} where id = ${id} returning *`;
    return row ?? reply.code(404).send({ error: "not found" });
  });

  app.delete("/api/zones/:id", async (req, reply) => {
    const { id } = Id.parse(req.params);
    await sql`delete from zones where id = ${id}`;
    return reply.code(204).send();
  });
}
