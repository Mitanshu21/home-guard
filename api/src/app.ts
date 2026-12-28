import cookie from "@fastify/cookie";
import proxy from "@fastify/http-proxy";
import rateLimit from "@fastify/rate-limit";
import serveStatic from "@fastify/static";
import Fastify, { type FastifyBaseLogger, type FastifyInstance, type FastifyReply, type FastifyRequest } from "fastify";
import { ZodError, z } from "zod";
import { Auth } from "./auth.js";
import type { Config } from "./config.js";
import type { Sql } from "./db.js";
import { httpDuration, registry } from "./metrics.js";
import pushRoutes, { PushHub } from "./push.js";
import authRoutes from "./routes/auth.js";
import cameraRoutes from "./routes/cameras.js";
import channelRoutes from "./routes/channels.js";
import eventRoutes from "./routes/events.js";
import keyRoutes from "./routes/keys.js";
import { SecretBox } from "./secrets.js";

/** Refuse websocket upgrades from other sites (cross-site websocket hijacking); requests without an Origin are not browsers. */
async function sameOriginWebsocket(req: FastifyRequest, reply: FastifyReply) {
  const origin = req.headers.origin;
  if (req.headers.upgrade?.toLowerCase() !== "websocket" || !origin) return;
  if (URL.parse(origin)?.host !== req.headers.host) return reply.code(403).send({ error: "cross-origin websocket refused" });
}

export interface Deps {
  sql: Sql;
  config: Config;
  auth: Auth;
  box: SecretBox;
  hub: PushHub;
  log: FastifyBaseLogger;
}

export async function buildApp(sql: Sql, config: Config, logger: boolean | object = true): Promise<FastifyInstance> {
  const app = Fastify({ logger, trustProxy: true });
  const deps: Deps = {
    sql,
    config,
    auth: new Auth(config.JWT_SECRET, sql),
    box: new SecretBox(config.SECRETS_KEY),
    hub: new PushHub(),
    log: app.log,
  };

  await app.register(cookie);
  await app.register(rateLimit, { global: false });
  app.addHook("onRequest", deps.auth.guard);
  app.addHook("onResponse", async (req, reply) => {
    httpDuration.observe(
      { method: req.method, route: req.routeOptions.url ?? "unmatched", status: reply.statusCode },
      reply.elapsedTime / 1000,
    );
  });
  app.setErrorHandler((err, req, reply) => {
    if (err instanceof ZodError) return reply.code(400).send({ error: "invalid request", issues: z.flattenError(err).fieldErrors });
    const status = (err as { statusCode?: number }).statusCode ?? 500;
    if (status >= 500) req.log.error({ err }, "request failed");
    return reply.code(status).send({ error: status >= 500 ? "internal error" : (err as Error).message });
  });

  app.get("/healthz", { logLevel: "silent" }, async () => ({ ok: true }));
  app.get("/readyz", { logLevel: "silent" }, async (_req, reply) => {
    try {
      await sql`select 1`;
      return { ok: true };
    } catch {
      return reply.code(503).send({ ok: false });
    }
  });
  app.get("/metrics", async (_req, reply) => reply.type(registry.contentType).send(await registry.metrics()));

  // Snapshots, clips and live previews written by the detector. Behind the session guard like all of /api.
  await app.register(serveStatic, { root: config.MEDIA_DIR, prefix: "/api/media/", decorateReply: false, cacheControl: false });
  // Live view: go2rtc's player and its MSE websocket, proxied so the browser needs no direct access to go2rtc.
  // go2rtc only accepts websockets whose Origin is its own address, so the API checks the browser's Origin against
  // this site and then talks to go2rtc as itself.
  if (config.GO2RTC_URL) {
    app.addHook("onRequest", sameOriginWebsocket);
    await app.register(proxy, {
      upstream: config.GO2RTC_URL,
      prefix: "/api/live",
      websocket: true,
      wsClientOptions: { origin: config.GO2RTC_URL },
    });
  }

  for (const routes of [authRoutes, keyRoutes, cameraRoutes, eventRoutes, channelRoutes, pushRoutes]) await app.register(routes, deps);
  return app;
}
