import { get } from "node:http";
import type { AddressInfo } from "node:net";
import type { FastifyInstance } from "fastify";
import { afterAll, beforeAll, describe, expect, it } from "vitest";
import type { Sql } from "../src/db.js";
import { streamSources } from "../src/go2rtc.js";
import { app as build, freshDb, loggedIn } from "./setup.js";

let sql: Sql;
let app: FastifyInstance;
let cookie: string;
let base: string;
const jpeg = Buffer.from([0xff, 0xd8, 0xff, 0xe0, 1, 2, 3, 4, 0xff, 0xd9]);

const camera = async (source: string) =>
  (await app.inject({ method: "POST", url: "/api/cameras", payload: { name: source, source }, headers: { cookie } })).json().id as string;

function socket(id: string, withCookie = true): Promise<WebSocket> {
  const ws = new WebSocket(`${base.replace("http", "ws")}/api/push/${id}`, { headers: withCookie ? { cookie } : {} } as never);
  return new Promise((resolve, reject) => {
    ws.onopen = () => resolve(ws);
    ws.onerror = () => reject(new Error("refused"));
  });
}

/** Read the internal MJPEG stream until `needle` shows up. */
function mjpeg(id: string, headers: Record<string, string> = {}): Promise<{ status: number; type?: string; body: Promise<Buffer> }> {
  return new Promise((resolve) => {
    get(`${base}/internal/push/${id}.mjpeg`, { headers }, (res) => {
      const body = new Promise<Buffer>((done) => {
        let buf = Buffer.alloc(0);
        res.on("data", (c: Buffer) => {
          buf = Buffer.concat([buf, c]);
          if (buf.includes(jpeg)) {
            res.destroy();
            done(buf);
          }
        });
      });
      resolve({ status: res.statusCode ?? 0, type: res.headers["content-type"], body });
    });
  });
}

beforeAll(async () => {
  sql = await freshDb();
  app = await build(sql);
  await app.listen({ port: 0, host: "127.0.0.1" });
  base = `http://127.0.0.1:${(app.server.address() as AddressInfo).port}`;
  cookie = await loggedIn(app);
});
afterAll(async () => {
  await app.close();
  await sql.end();
});

describe("phone cameras", () => {
  it("relays frames from a signed-in browser to the MJPEG stream", async () => {
    const id = await camera("push");
    const stream = await mjpeg(id);
    expect(stream.type).toContain("multipart/x-mixed-replace");
    const ws = await socket(id);
    ws.send(Buffer.from("not a jpeg"));
    ws.send(jpeg);
    const body = (await stream.body).toString("latin1");
    expect(body).toContain("--frame\r\nContent-Type: image/jpeg\r\nContent-Length: 10\r\n\r\n");
    expect(body).not.toContain("not a jpeg");
    expect((await app.inject({ url: `/api/push/${id}/status`, headers: { cookie } })).json().connected).toBe(true);
    ws.close();
  });

  it("refuses anonymous publishers, non-phone cameras and proxied stream reads", async () => {
    const id = await camera("push");
    await expect(socket(id, false)).rejects.toThrow();
    const tapo = await camera("rtsp://u:p@10.0.0.5:554/stream2");
    const ws = await socket(tapo);
    const closed = new Promise<number>((r) => {
      ws.onclose = (e) => r(e.code);
    });
    ws.send(jpeg);
    expect(await closed).toBe(4004);
    expect((await mjpeg(id, { "x-forwarded-for": "1.2.3.4" })).status).toBe(404);
  });
});

describe("go2rtc sources", () => {
  it("passes RTSP through and transcodes HTTP, files and phone cameras", () => {
    expect(streamSources("c1", "rtsp://u:p@10.0.0.5:554/stream2", "http://api:4000")).toEqual(["rtsp://u:p@10.0.0.5:554/stream2"]);
    expect(streamSources("c1", "rtmp://10.0.0.6/live/cam", "http://api:4000")).toEqual(["rtmp://10.0.0.6/live/cam"]);
    expect(streamSources("c1", "http://10.0.0.7:8080/video", "http://api:4000")).toEqual([
      "ffmpeg:http://10.0.0.7:8080/video#input=live#video=h264",
      "ffmpeg:http://10.0.0.7:8080/audio.wav#input=sound#audio=opus",
    ]);
    expect(streamSources("c1", "http://10.0.0.8/mjpg/stream", "http://api:4000")).toEqual([
      "ffmpeg:http://10.0.0.8/mjpg/stream#input=live#video=h264",
    ]);
    expect(streamSources("c1", "/samples/demo-room.mp4", "http://api:4000")).toEqual([
      "ffmpeg:/samples/demo-room.mp4#video=h264#audio=opus",
    ]);
    expect(streamSources("c1", "push", "http://api:4000")).toEqual(["ffmpeg:http://api:4000/internal/push/c1.mjpeg#input=live#video=h264"]);
  });
});
