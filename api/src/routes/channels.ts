import type { FastifyInstance } from "fastify";
import { z } from "zod";
import { type EventRow, eventV1 } from "../alerts.js";
import type { Deps } from "../app.js";
import { channelConfigs, senders } from "../channels.js";

const Id = z.object({ id: z.string().uuid() });
const Channel = z.discriminatedUnion("kind", [
  z.object({ kind: z.literal("ntfy"), config: channelConfigs.ntfy }),
  z.object({ kind: z.literal("telegram"), config: channelConfigs.telegram }),
  z.object({ kind: z.literal("discord"), config: channelConfigs.discord }),
  z.object({ kind: z.literal("slack"), config: channelConfigs.slack }),
  z.object({ kind: z.literal("email"), config: channelConfigs.email }),
  z.object({ kind: z.literal("webhook"), config: channelConfigs.webhook }),
]);
const Common = z.object({
  name: z.string().trim().min(1).max(80),
  min_severity: z.enum(["warning", "critical"]).default("warning"),
  enabled: z.boolean().default(true),
});
const Patch = Common.partial();
const SAMPLE: EventRow = {
  id: 0,
  camera_id: "test",
  camera_name: "Test camera",
  zone_id: null,
  zone_name: "sofa",
  kind: "furniture",
  subject: "pet",
  severity: "warning",
  confidence: 1,
  note: "Test alert",
  snapshot: null,
  attempts: 0,
  created_at: new Date(0),
};

/** Show which secrets are set without revealing them. */
const redact = (config: Record<string, unknown>) =>
  Object.fromEntries(Object.entries(config).map(([k, v]) => [k, /token|secret|password|webhook_url/.test(k) && v ? "***" : v]));

export default async function channelRoutes(app: FastifyInstance, { sql }: Deps) {
  app.get("/api/channels", async () => {
    const rows = await sql<{ config: Record<string, unknown> }[]>`select * from channels order by created_at`;
    return rows.map((r) => ({ ...r, config: redact(r.config) }));
  });

  app.post("/api/channels", async (req, reply) => {
    const body = req.body as object;
    const { kind, config } = Channel.parse(body);
    const c = Common.parse(body);
    const [row] = await sql`
      insert into channels (name, kind, config, min_severity, enabled)
      values (${c.name}, ${kind}, ${sql.json(config)}::jsonb, ${c.min_severity}, ${c.enabled}) returning id`;
    return reply.code(201).send(row);
  });

  app.patch("/api/channels/:id", async (req, reply) => {
    const { id } = Id.parse(req.params);
    const patch = Patch.parse(req.body);
    const keys = Object.keys(patch) as (keyof typeof patch)[];
    if (!keys.length) return { id };
    const [row] = await sql`update channels set ${sql(patch, keys)} where id = ${id} returning id`;
    return row ?? reply.code(404).send({ error: "not found" });
  });

  app.delete("/api/channels/:id", async (req, reply) => {
    await sql`delete from channels where id = ${Id.parse(req.params).id}`;
    return reply.code(204).send();
  });

  app.post("/api/channels/:id/test", async (req, reply) => {
    const [ch] = await sql<{ kind: keyof typeof senders; config: unknown }[]>`
      select kind, config from channels where id = ${Id.parse(req.params).id}`;
    if (!ch) return reply.code(404).send({ error: "not found" });
    try {
      await senders[ch.kind](ch.config, {
        id: 0,
        title: "home-guard test alert",
        message: "Alerts reach this channel.",
        severity: "warning",
        subject: "pet",
        event: { ...eventV1(SAMPLE), id: "evt_test", created_at: new Date().toISOString() },
      });
      return { ok: true };
    } catch (err) {
      return reply.code(502).send({ ok: false, error: err instanceof Error ? err.message : String(err) });
    }
  });
}
