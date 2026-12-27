import { EventEmitter } from "node:events";
import type { FastifyInstance } from "fastify";
import { WebSocketServer } from "ws";
import { z } from "zod";
import type { Deps } from "./app.js";
import { COOKIE } from "./auth.js";

export const PUSH_SOURCE = "push"; // camera source for "this phone's browser is the camera"
const MAX_FRAME = 2 * 1024 * 1024;
const isJpeg = (b: Buffer) => b.length > 3 && b[0] === 0xff && b[1] === 0xd8;

/** Latest JPEG per camera, pushed by a browser and pulled back as MJPEG by go2rtc or the detector. In memory: one API instance. */
export class PushHub {
  private readonly bus = new EventEmitter().setMaxListeners(0);
  readonly lastSeen = new Map<string, number>();

  publish(id: string, jpeg: Buffer): void {
    this.lastSeen.set(id, Date.now());
    this.bus.emit(id, jpeg);
  }

  subscribe(id: string, fn: (jpeg: Buffer) => void): () => void {
    this.bus.on(id, fn);
    return () => this.bus.off(id, fn);
  }
}

const Params = z.object({ id: z.string().uuid() });

export default async function pushRoutes(app: FastifyInstance, { sql, auth, box, hub }: Deps) {
  // Phone side: a plain `ws` server on the upgrade event, so it can share the server with the live-video proxy.
  const wss = new WebSocketServer({ noServer: true, maxPayload: MAX_FRAME });
  app.server.on("upgrade", async (req, socket, head) => {
    const id = /^\/api\/push\/([0-9a-f-]{36})(?:\?|$)/i.exec(req.url ?? "")?.[1];
    if (!id) return; // not ours: other upgrades (live video) are handled by the proxy
    const user = await auth.verify(app.parseCookie(req.headers.cookie ?? "")[COOKIE]);
    if (!user) return void socket.end("HTTP/1.1 401 Unauthorized\r\n\r\n");
    const [camera] = await sql<{ source: string }[]>`select source from cameras where id = ${id}`;
    wss.handleUpgrade(req, socket, head, (ws) => {
      if (!camera || box.open(camera.source) !== PUSH_SOURCE) return ws.close(4004, "not a phone camera");
      ws.on("message", (data: Buffer, binary) => {
        if (binary && isJpeg(data)) hub.publish(id, data);
      });
    });
  });

  // go2rtc / detector side: multipart MJPEG. Not under /api, so Caddy never exposes it; requests that came through a proxy are refused.
  app.get("/internal/push/:id.mjpeg", (req, reply) => {
    if (req.headers["x-forwarded-for"]) return reply.code(404).send();
    const { id } = Params.parse(req.params);
    reply.hijack();
    reply.raw.writeHead(200, {
      "Content-Type": "multipart/x-mixed-replace; boundary=frame",
      "Cache-Control": "no-store",
      Connection: "close",
    });
    reply.raw.flushHeaders();
    const off = hub.subscribe(id, (jpeg) => {
      reply.raw.write(`--frame\r\nContent-Type: image/jpeg\r\nContent-Length: ${jpeg.length}\r\n\r\n`);
      reply.raw.write(jpeg);
      reply.raw.write("\r\n");
    });
    req.raw.on("close", off);
  });

  app.get("/api/push/:id/status", async (req) => {
    const seen = hub.lastSeen.get(Params.parse(req.params).id);
    return { connected: !!seen && Date.now() - seen < 5_000, last_frame_at: seen ? new Date(seen).toISOString() : null };
  });
}
