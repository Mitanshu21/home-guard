import type { AddressInfo } from "node:net";
import type { FastifyInstance } from "fastify";
import { afterAll, beforeAll, expect, it } from "vitest";
import { WebSocket, WebSocketServer } from "ws";
import type { Sql } from "../src/db.js";
import { app as build, freshDb, loggedIn, testConfig } from "./setup.js";

// A stand-in for go2rtc that refuses, like go2rtc does, any Origin other than its own address.
let upstream: WebSocketServer;
let upstreamUrl: string;
const origins: (string | undefined)[] = [];
let sql: Sql;
let app: FastifyInstance;
let base: string;
let cookie: string;

beforeAll(async () => {
  upstream = new WebSocketServer({
    port: 0,
    verifyClient: ({ origin }: { origin?: string }) => {
      origins.push(origin);
      return origin === upstreamUrl;
    },
  });
  await new Promise((r) => upstream.once("listening", r));
  upstreamUrl = `http://127.0.0.1:${(upstream.address() as AddressInfo).port}`;
  upstream.on("connection", (ws) => ws.send("video"));
  sql = await freshDb();
  app = await build(sql, { ...testConfig(), GO2RTC_URL: upstreamUrl });
  base = (await app.listen({ port: 0, host: "127.0.0.1" })).replace("http", "ws");
  cookie = await loggedIn(app);
});
afterAll(async () => {
  await app.close();
  upstream.close();
  await sql.end();
});

const open = (origin: string) =>
  new Promise<string>((resolve) => {
    const ws = new WebSocket(`${base}/api/live/api/ws?src=cam`, { headers: { cookie }, origin });
    ws.on("message", (m) => {
      resolve(m.toString());
      ws.close();
    });
    ws.on("unexpected-response", (_req, res) => resolve(`HTTP ${res.statusCode}`));
    ws.on("error", (e) => resolve(e.message));
  });

it("lets the dashboard's own live video through and gives go2rtc the origin it expects", async () => {
  expect(await open(base.replace("ws", "http"))).toBe("video");
  expect(origins.at(-1)).toBe(upstreamUrl);
});

it("refuses a live-video websocket opened from another site", async () => {
  const before = origins.length;
  expect(await open("https://evil.example")).toBe("HTTP 403");
  expect(origins.length).toBe(before); // never reached go2rtc
});
