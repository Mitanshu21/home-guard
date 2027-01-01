import { mkdir, readFile, rm, utimes, writeFile } from "node:fs/promises";
import type { FastifyInstance } from "fastify";
import { afterAll, beforeAll, describe, expect, it } from "vitest";
import type { Sql } from "../src/db.js";
import { SecretBox, sealPlaintextSources } from "../src/secrets.js";
import { ADMIN, app as build, freshDb, loggedIn, TEST_SECRETS_KEY } from "./setup.js";

let sql: Sql;
let app: FastifyInstance;
let cookie: string;
const api = (method: "GET" | "POST" | "PATCH" | "DELETE", url: string, payload?: object) =>
  app.inject({ method, url, payload, headers: { cookie } });

beforeAll(async () => {
  sql = await freshDb();
  app = await build(sql);
  cookie = await loggedIn(app);
});
afterAll(async () => {
  await app.close();
  await sql.end();
});

describe("auth", () => {
  it("rejects requests without a session", async () => {
    expect((await app.inject({ url: "/api/cameras" })).statusCode).toBe(401);
    expect((await app.inject({ url: "/api/media/snapshots/e1.jpg" })).statusCode).toBe(401);
  });
  it("rejects a wrong password and accepts the admin", async () => {
    const bad = await app.inject({ method: "POST", url: "/api/auth/login", payload: { ...ADMIN, password: "nope" } });
    expect(bad.statusCode).toBe(401);
    expect((await api("GET", "/api/auth/me")).json()).toMatchObject({ email: ADMIN.email });
  });
  it("keeps health and metrics public", async () => {
    expect((await app.inject({ url: "/readyz" })).json()).toEqual({ ok: true });
    expect((await app.inject({ url: "/metrics" })).body).toContain("homeguard_api_http_request_duration_seconds");
  });
});

describe("cameras and zones", () => {
  let cameraId: string;

  it("creates a camera and never returns its password", async () => {
    const res = await api("POST", "/api/cameras", { name: "Living room", source: "rtsp://tapo:s3cret@10.0.0.5:554/stream2" });
    expect(res.statusCode).toBe(201);
    cameraId = res.json().id;
    const [camera] = (await api("GET", "/api/cameras")).json();
    expect(camera.source).toBe("rtsp://tapo:***@10.0.0.5:554/stream2");
    await api("PATCH", `/api/cameras/${cameraId}`, { source: camera.source, fps: 4 }); // masked value is ignored
    const [row] = await sql<{ source: string; fps: number }[]>`select source, fps from cameras`;
    expect(row?.fps).toBe(4);
    expect(row?.source).toMatch(/^enc:v1:/); // encrypted at rest
    expect(row?.source).not.toContain("s3cret");
    expect(new SecretBox(TEST_SECRETS_KEY).open(row?.source ?? "")).toBe("rtsp://tapo:s3cret@10.0.0.5:554/stream2");
    await api("PATCH", `/api/cameras/${cameraId}`, { source: "rtsp://tapo:n3w@10.0.0.5:554/stream2" });
    expect((await api("GET", "/api/cameras")).json()[0].source).toBe("rtsp://tapo:***@10.0.0.5:554/stream2");
  });

  it("refuses a phone app's web page as the camera address and explains why", async () => {
    const res = await api("POST", "/api/cameras", { name: "Phone", source: "https://10.0.0.7:8080" });
    expect(res.statusCode).toBe(400);
    expect(res.json().issues.source[0]).toContain("/video");
    const ok = await api("POST", "/api/cameras", { name: "Phone", source: "https://10.0.0.7:8080/video" });
    expect(ok.statusCode).toBe(201);
    await api("DELETE", `/api/cameras/${ok.json().id}`);
  });

  it("reports how old the detector's last picture is", async () => {
    expect((await api("GET", `/api/cameras/${cameraId}/status`)).json()).toEqual({ preview_age_s: null, problem: null });
    const live = new URL("./media/live/", import.meta.url);
    await mkdir(live, { recursive: true });
    const file = new URL(`${cameraId}.jpg`, live);
    await writeFile(file, "jpg");
    await utimes(file, new Date(Date.now() - 90_000), new Date(Date.now() - 90_000));
    expect((await api("GET", `/api/cameras/${cameraId}/status`)).json().preview_age_s).toBeGreaterThanOrEqual(89);
    await rm(file);
  });

  it("encrypts rows that were stored before encryption existed", async () => {
    await sql`insert into cameras (name, source) values ('Legacy', 'rtsp://old:pw@10.0.0.9/stream2')`;
    const box = new SecretBox(TEST_SECRETS_KEY);
    expect(await sealPlaintextSources(sql, box)).toBe(1);
    expect(await sealPlaintextSources(sql, box)).toBe(0); // idempotent
    const [legacy] = await sql<{ source: string }[]>`select source from cameras where name = 'Legacy'`;
    expect(box.open(legacy?.source ?? "")).toBe("rtsp://old:pw@10.0.0.9/stream2");
    await sql`delete from cameras where name = 'Legacy'`;
  });

  it("validates and stores zones, bumping the config revision", async () => {
    const revision = async () => Number((await sql`select revision from config_revision`)[0]?.revision);
    const before = await revision();
    expect((await api("POST", `/api/cameras/${cameraId}/zones`, { name: "sofa", kind: "sofa", points: [] })).statusCode).toBe(400);
    const res = await api("POST", `/api/cameras/${cameraId}/zones`, {
      name: "sofa",
      kind: "furniture",
      points: [
        [0, 0.5],
        [0.5, 0.5],
        [0.5, 1],
      ],
    });
    expect(res.statusCode).toBe(201);
    const zone = res.json();
    expect(zone).toMatchObject({
      subjects: ["pet", "baby"],
      dwell_s: null,
      points: [
        [0, 0.5],
        [0.5, 0.5],
        [0.5, 1],
      ],
    });
    const patched = (await api("PATCH", `/api/zones/${zone.id}`, { dwell_s: 5, subjects: ["baby"] })).json();
    expect(patched).toMatchObject({ dwell_s: 5, subjects: ["baby"], name: "sofa" });
    expect(await revision()).toBeGreaterThan(before);
  });

  it("keeps the time of the picture a zone was drawn on, until its corners change", async () => {
    const zone = {
      name: "bed",
      kind: "furniture",
      points: [
        [0, 0],
        [0.5, 0],
        [0.5, 0.5],
      ],
      drawn_at: "2026-12-29T10:00:05.000Z",
    };
    const row = (await api("POST", `/api/cameras/${cameraId}/zones`, zone)).json();
    expect(row.drawn_at).toBe(zone.drawn_at);
    expect((await api("PATCH", `/api/zones/${row.id}`, { dwell_s: 5 })).json().drawn_at).toBe(zone.drawn_at);
    expect((await api("PATCH", `/api/zones/${row.id}`, { points: zone.points })).json().drawn_at).toBeNull();
    expect((await api("POST", `/api/cameras/${cameraId}/zones`, { ...zone, drawn_at: "yesterday" })).statusCode).toBe(400);
    await sql`delete from zones where id = ${row.id}`;
  });

  it("keeps automatic zones apart from the user's and asks the detector to scan again", async () => {
    const [auto] = await sql<{ id: string }[]>`
      insert into zones (camera_id, name, kind, points, source, cooldown_s)
      values (${cameraId}, 'chair', 'surface', '[[0,0],[1,0],[1,1]]', 'auto', 30) returning id`;
    const off = (await api("PATCH", `/api/zones/${auto?.id}`, { enabled: false })).json();
    expect(off).toMatchObject({ enabled: false, source: "auto", cooldown_s: 30 }); // other settings stay as they were
    expect((await api("PATCH", `/api/zones/${auto?.id}`, { keep: true })).json().source).toBe("manual");
    expect((await api("POST", `/api/cameras/${cameraId}/scan`)).statusCode).toBe(202);
    const [cam] = await sql<{ scan_requested: boolean }[]>`select scan_requested from cameras where id = ${cameraId}`;
    expect(cam?.scan_requested).toBe(true);
    await sql`delete from zones where id = ${auto?.id ?? ""}`;
  });

  it("stops automatic sofas and beds stored earlier from watching babies, but leaves the user's zones", async () => {
    await sql`insert into zones (camera_id, name, kind, points, source) values
      (${cameraId}, 'old bed', 'furniture', '[[0,0],[1,0],[1,1]]', 'auto'),
      (${cameraId}, 'old chair', 'surface', '[[0,0],[1,0],[1,1]]', 'auto'),
      (${cameraId}, 'old sofa', 'furniture', '[[0,0],[1,0],[1,1]]', 'manual')`;
    const migration = new URL("../../db/migrations/007_auto_furniture_pets_only.sql", import.meta.url);
    await sql.unsafe(await readFile(migration, "utf8"));
    const rows = await sql`select name, subjects from zones where name like 'old %' order by name`;
    expect(rows.map((r) => [r.name, r.subjects])).toEqual([
      ["old bed", ["pet"]],
      ["old chair", ["pet", "baby"]],
      ["old sofa", ["pet", "baby"]],
    ]);
    await sql`delete from zones where name like 'old %'`;
  });

  it("shows crying, which has no zone, and offers it only for events", async () => {
    await sql`insert into events (camera_id, zone_name, kind, subject, severity, confidence, status)
              values (${cameraId}, '', 'crying', 'baby', 'critical', 0.8, 'sent')`;
    const { items } = (await api("GET", "/api/events?kind=crying")).json();
    expect(items).toMatchObject([{ title: "Baby crying", kind: "crying", zone_id: null, zone_name: "" }]);
    const cot = {
      name: "cot",
      kind: "crying",
      points: [
        [0, 0],
        [1, 0],
        [1, 1],
      ],
    };
    expect((await api("POST", `/api/cameras/${cameraId}/zones`, cot)).statusCode).toBe(400);
    expect((await api("GET", "/api/cameras")).json()[0]).toHaveProperty("has_sound", null);
    await sql`delete from events where kind = 'crying'`;
  });

  it("lists events with a cursor and serves their snapshots", async () => {
    for (let i = 0; i < 3; i++)
      await sql`insert into events (camera_id, zone_name, kind, subject, severity, confidence, snapshot, status)
                values (${cameraId}, 'sofa', 'furniture', 'pet', 'warning', 0.8, 'snapshots/e1.jpg', 'sent')`;
    const page = (await api("GET", "/api/events?limit=2")).json();
    expect(page.items).toHaveLength(2);
    expect(typeof page.items[0].id).toBe("number");
    expect(typeof page.next).toBe("number");
    expect(page.items[0].title).toBe("Pet chewing or damaging the sofa");
    const rest = (await api("GET", `/api/events?limit=2&before=${page.next}`)).json();
    expect(rest.items).toHaveLength(1);
    expect((await api("GET", "/api/media/snapshots/e1.jpg")).statusCode).toBe(200);
    expect((await api("GET", "/api/media/../../package.json")).statusCode).toBe(404);
    expect((await api("POST", `/api/events/${page.items[0].id}/ack`)).json().acknowledged_at).toBeTruthy();
    expect((await api("GET", "/api/stats")).json()).toMatchObject({ alerts_24h: 3, unacknowledged: 2, by_kind: { furniture: 3 } });
  });
});

describe("channels", () => {
  it("validates per kind and hides secrets", async () => {
    expect((await api("POST", "/api/channels", { name: "x", kind: "telegram", config: {} })).statusCode).toBe(400);
    const res = await api("POST", "/api/channels", { name: "Bot", kind: "telegram", config: { bot_token: "123:abc", chat_id: "42" } });
    expect(res.statusCode).toBe(201);
    const [channel] = (await api("GET", "/api/channels")).json();
    expect(channel.config).toEqual({ bot_token: "***", chat_id: "42" });
  });

  it("takes Discord, Slack and email, and hides their links and password", async () => {
    const add = async (kind: string, config: object) =>
      (await api("POST", "/api/channels", { name: `new ${kind}`, kind, config })).statusCode;
    expect(await add("discord", { webhook_url: "https://discord.com/api/webhooks/123/abc" })).toBe(201);
    expect(await add("discord", { webhook_url: "https://discord.com.evil.example/api/webhooks/123/abc" })).toBe(400);
    expect(await add("discord", { webhook_url: "https://discord.com/channels/1/2" })).toBe(400); // the channel, not its webhook
    expect(await add("slack", { webhook_url: "https://hooks.slack.com/services/T0/B0/xyz" })).toBe(201);
    expect(await add("slack", { webhook_url: "https://example.com/services/T0" })).toBe(400);
    expect(await add("email", { host: "smtp.gmail.com", user: "me@example.com", password: "hunter2", to: "me@example.com" })).toBe(201);
    expect(await add("email", { host: "smtp.gmail.com", to: "nobody" })).toBe(400);
    const res = await api("GET", "/api/channels");
    const config = Object.fromEntries(res.json().map((c: { kind: string; config: object }) => [c.kind, c.config]));
    expect(config.discord).toEqual({ webhook_url: "***" });
    expect(config.slack).toEqual({ webhook_url: "***" });
    expect(config.email).toMatchObject({ port: 465, user: "me@example.com", password: "***" });
  });
});

describe("api keys", () => {
  it("lets a machine client use a key, shows it once, stores only a hash, and stops it on delete", async () => {
    const res = await api("POST", "/api/keys", { name: "NVR" });
    expect(res.statusCode).toBe(201);
    const { id, key, prefix } = res.json();
    expect(key).toMatch(/^hg_/);
    expect(key.startsWith(prefix)).toBe(true);
    const bearer = { authorization: `Bearer ${key}` };
    expect((await app.inject({ url: "/api/events", headers: bearer })).statusCode).toBe(200);
    expect((await app.inject({ url: "/api/events", headers: { authorization: "Bearer hg_wrong" } })).statusCode).toBe(401);
    const [row] = await sql<{ hash: string; last_used_at: Date | null }[]>`select hash, last_used_at from api_keys`;
    expect(row?.hash).not.toContain(key.slice(3));
    expect(row?.last_used_at).not.toBeNull();
    expect((await api("GET", "/api/keys")).json()[0]).not.toHaveProperty("key");
    expect((await app.inject({ method: "POST", url: "/api/keys", payload: { name: "x" }, headers: bearer })).statusCode).toBe(403);
    expect((await api("DELETE", `/api/keys/${id}`)).statusCode).toBe(204);
    expect((await app.inject({ url: "/api/events", headers: bearer })).statusCode).toBe(401);
  });
});

describe("live event stream", () => {
  it("streams new alerts as home-guard.event.v1, skips suppressed ones and resumes from Last-Event-ID", async () => {
    const [camera] = await sql`insert into cameras (name, source) values ('Hall', 'rtsp://x') returning id`;
    const insert = async (status: string) => {
      const [row] = await sql`insert into events (camera_id, zone_name, kind, subject, severity, confidence, status)
                              values (${camera!.id}, 'stairs', 'danger', 'baby', 'critical', 0.9, ${status}) returning id`;
      return row!.id as number;
    };
    const before = await insert("sent");
    const url = await app.listen({ port: 0, host: "127.0.0.1" });
    const res = await fetch(`${url}/api/events/stream`, { headers: { cookie, "last-event-id": String(before - 1) } });
    const reader = res.body!.getReader();
    let text = "";
    const until = async (needle: string) => {
      while (!text.includes(needle)) text += new TextDecoder().decode((await reader.read()).value);
    };
    await until(`id: ${before}\n`);
    await new Promise((r) => setTimeout(r, 200)); // the LISTEN is in place before the history is sent
    await insert("suppressed");
    const live = await insert("pending");
    await until(`id: ${live}\n`);
    await reader.cancel();
    const events = text
      .split("\n")
      .filter((l) => l.startsWith("data: "))
      .map((l) => JSON.parse(l.slice(6)));
    expect(events.map((e) => e.id)).toEqual([`evt_${before}`, `evt_${live}`]);
    expect(events[1]).toMatchObject({ schema: "home-guard.event.v1", type: "danger_zone", subject: "baby", camera: { name: "Hall" } });
  });
});

describe("live boxes", () => {
  it("streams one camera's detections and no other's", async () => {
    const [a, b] = ["00000000-0000-4000-8000-00000000000a", "00000000-0000-4000-8000-00000000000b"];
    const { port } = app.server.address() as import("node:net").AddressInfo;
    const url = `http://127.0.0.1:${port}/api/cameras/${a}/detections`;
    expect((await fetch(url)).status).toBe(401);
    const res = await fetch(url, { headers: { cookie } });
    const reader = res.body!.getReader();
    await new Promise((r) => setTimeout(r, 200)); // the LISTEN is in place
    await sql`select pg_notify('detections', ${`${b} {"boxes":["other"]}`})`;
    await sql`select pg_notify('detections', ${`${a} {"boxes":[]}`})`;
    let text = "";
    while (!text.includes("data: ")) text += new TextDecoder().decode((await reader.read()).value);
    await reader.cancel();
    expect(text.match(/data: .*/g)).toEqual(['data: {"boxes":[]}']);
  });
});
