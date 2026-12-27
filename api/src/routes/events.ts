import type { FastifyInstance } from "fastify";
import { z } from "zod";
import { title } from "../alerts.js";
import type { Deps } from "../app.js";

const Query = z.object({
  camera: z.string().uuid().optional(),
  kind: z.enum(["furniture", "surface", "danger"]).optional(),
  status: z.enum(["pending", "sent", "failed", "suppressed"]).optional(),
  before: z.coerce.number().int().optional(), // cursor: events with a smaller id
  limit: z.coerce.number().int().min(1).max(200).default(50),
});

export default async function eventRoutes(app: FastifyInstance, { sql }: Deps) {
  app.get("/api/events", async (req) => {
    const q = Query.parse(req.query);
    const rows = await sql<{ id: number; kind: "furniture"; subject: string; zone_name: string }[]>`
      select e.*, c.name as camera_name,
             (select count(*)::int from deliveries d where d.event_id = e.id) as deliveries
      from events e join cameras c on c.id = e.camera_id
      where true
        ${q.camera ? sql`and e.camera_id = ${q.camera}` : sql``}
        ${q.kind ? sql`and e.kind = ${q.kind}` : sql``}
        ${q.status ? sql`and e.status = ${q.status}` : sql``}
        ${q.before ? sql`and e.id < ${q.before}` : sql``}
      order by e.id desc limit ${q.limit}`;
    const items = rows.map((r) => ({ ...r, title: title(r) }));
    return { items, next: items.length === q.limit ? items.at(-1)?.id : null };
  });

  app.post("/api/events/:id/ack", async (req, reply) => {
    const { id } = z.object({ id: z.coerce.number().int() }).parse(req.params);
    const [row] =
      await sql`update events set acknowledged_at = coalesce(acknowledged_at, now()) where id = ${id} returning id, acknowledged_at`;
    return row ?? reply.code(404).send({ error: "not found" });
  });

  app.get("/api/stats", async () => {
    const [row] = await sql`
      select count(*) filter (where status <> 'suppressed')::int as alerts_24h,
             count(*) filter (where severity = 'critical' and status <> 'suppressed')::int as critical_24h,
             count(*) filter (where status = 'suppressed')::int as suppressed_24h,
             count(*) filter (where status = 'failed')::int as failed_24h,
             count(*) filter (where acknowledged_at is null and status in ('sent', 'pending'))::int as unacknowledged
      from events where created_at > now() - interval '24 hours'`;
    const byKind = await sql`
      select kind, count(*)::int as count from events
      where created_at > now() - interval '24 hours' and status <> 'suppressed' group by kind`;
    return { ...row, by_kind: Object.fromEntries(byKind.map((r) => [r.kind, r.count])) };
  });
}
