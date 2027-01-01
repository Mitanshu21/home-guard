import { createHmac } from "node:crypto";
import { type AddressInfo, createServer } from "node:net";
import type { FastifyBaseLogger } from "fastify";
import { afterAll, afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";
import { backoff, type EventRow, eventV1 } from "../src/alerts.js";
import { type Alert, senders } from "../src/channels.js";
import type { Sql } from "../src/db.js";
import { Notifier } from "../src/notifier.js";
import { freshDb, testConfig } from "./setup.js";

let sql: Sql;
let cameraId: string;
const sent: { channel: string; alert: Alert }[] = [];
const failing = new Set<string>();
const quiet = { error() {}, warn() {}, info() {} } as unknown as FastifyBaseLogger;
const fake = (kind: string) => async (config: unknown, alert: Alert) => {
  const name = (config as { name: string }).name;
  if (failing.has(name)) throw new Error("HTTP 503");
  sent.push({ channel: `${kind}:${name}`, alert });
};
const notifier = () =>
  new Notifier(sql, testConfig(), quiet, { ...senders, ntfy: fake("ntfy"), telegram: fake("telegram"), webhook: fake("webhook") });

async function event(severity = "warning", snapshot: string | null = "snapshots/e1.jpg") {
  const [row] = await sql`insert into events (camera_id, zone_name, kind, subject, severity, confidence, note, snapshot)
                          values (${cameraId}, 'dining table', 'surface', 'pet', ${severity}, 0.7, 'YES, on the table', ${snapshot})
                          returning id`;
  return row!.id as number;
}
const status = async (id: number) => (await sql`select status, attempts, last_error from events where id = ${id}`)[0];
const due = (id: number) => sql`update events set next_attempt_at = now() where id = ${id}`;

beforeAll(async () => {
  sql = await freshDb();
  const [camera] = await sql`insert into cameras (name, source) values ('Living room', 'rtsp://x') returning id`;
  cameraId = camera!.id;
});
beforeEach(async () => {
  sent.length = 0;
  failing.clear();
  await sql`delete from events`;
  await sql`delete from channels`;
});
afterAll(() => sql.end());

const channel = (name: string, kind = "ntfy", min_severity = "warning") =>
  sql`insert into channels (name, kind, config, min_severity) values (${name}, ${kind}, ${sql.json({ name })}::jsonb, ${min_severity})`;

describe("notifier", () => {
  it("delivers a snapshot alert to every channel once", async () => {
    await channel("phone");
    await channel("bot", "telegram");
    const id = await event();
    await notifier().drain();
    expect(await status(id)).toMatchObject({ status: "sent", attempts: 1, last_error: null });
    expect(sent.map((s) => s.channel).sort()).toEqual(["ntfy:phone", "telegram:bot"]);
    expect(sent[0]!.alert).toMatchObject({ title: "Pet climbing on the dining table", message: "Living room - YES, on the table" });
    expect(sent[0]!.alert.snapshot?.byteLength).toBeGreaterThan(0);
    await notifier().drain();
    expect(sent).toHaveLength(2); // nothing re-sent
  });

  it("retries only the failed channel with backoff, then gives up", async () => {
    await channel("phone");
    await channel("flaky");
    failing.add("flaky");
    const id = await event();
    const n = notifier();
    await n.drain();
    expect(await status(id)).toMatchObject({ status: "pending", attempts: 1, last_error: "flaky: HTTP 503" });
    await n.drain(); // not due yet
    expect(sent).toHaveLength(1);
    await due(id);
    await n.drain();
    await due(id);
    await n.drain();
    expect(await status(id)).toMatchObject({ status: "failed", attempts: 3 });
    expect(sent.map((s) => s.channel)).toEqual(["ntfy:phone"]); // the working channel got it exactly once
  });

  it("recovers when the failing channel comes back", async () => {
    await channel("flaky");
    failing.add("flaky");
    const id = await event();
    await notifier().drain();
    failing.clear();
    await due(id);
    await notifier().drain();
    expect(await status(id)).toMatchObject({ status: "sent", attempts: 2 });
  });

  it("respects minimum severity and reports when nothing can deliver", async () => {
    await channel("pager", "webhook", "critical");
    const warning = await event("warning");
    const critical = await event("critical", null);
    await notifier().drain();
    expect(await status(warning)).toMatchObject({ status: "failed", last_error: "no alert channel enabled" });
    expect(await status(critical)).toMatchObject({ status: "sent" });
    expect(sent.map((s) => s.channel)).toEqual(["webhook:pager"]);
  });

  it("wakes up on insert via LISTEN/NOTIFY", async () => {
    await channel("phone");
    const n = notifier();
    await n.start();
    const id = await event();
    await expect.poll(async () => (await status(id))?.status, { timeout: 3000 }).toBe("sent");
    n.stop();
  });

  it("backs off exponentially, capped at five minutes", () => {
    expect([1, 2, 3, 4, 10].map(backoff)).toEqual([5, 10, 20, 40, 300]);
  });
});

describe("discord and slack", () => {
  const alert: Alert = {
    id: 7,
    title: "Baby climbing on the chair",
    message: "@everyone <Hall> & stairs",
    severity: "critical",
    subject: "baby",
    url: "https://hg.example/events?id=7",
    snapshot: new Uint8Array([1, 2, 3]),
    event: {} as Alert["event"],
  };
  const discord = { webhook_url: "https://discord.com/api/webhooks/123/abc-DEF_1" };
  const slack = { webhook_url: "https://hooks.slack.com/services/T0/B0/xyz" };
  const calls: [string, RequestInit][] = [];
  const answer = (status: number) =>
    vi.stubGlobal("fetch", async (url: string, init: RequestInit) => {
      calls.push([url, init]);
      return new Response(null, { status });
    });
  beforeEach(() => {
    calls.length = 0;
  });
  afterEach(() => vi.unstubAllGlobals());

  it("sends Discord the text and the picture, and a name can't ping everyone", async () => {
    answer(204);
    await senders.discord(discord, alert);
    const [url, init] = calls[0]!;
    const form = init.body as FormData;
    const payload = JSON.parse(String(form.get("payload_json")));
    expect(url).toBe(discord.webhook_url);
    expect(payload.content).toBe("**Baby climbing on the chair**\n@everyone <Hall> & stairs\nhttps://hg.example/events?id=7");
    expect(payload.allowed_mentions).toEqual({ parse: [] });
    expect((form.get("files[0]") as File).name).toBe("event-7.jpg");
  });

  it("sends Slack escaped text with a link", async () => {
    answer(200);
    await senders.slack(slack, alert);
    expect(JSON.parse(String(calls[0]![1].body)).text).toBe(
      "*Baby climbing on the chair*\n@everyone &lt;Hall&gt; &amp; stairs\n<https://hg.example/events?id=7|Open event>",
    );
  });

  it("reports a refusal without giving the link away", async () => {
    answer(404);
    await expect(senders.discord(discord, alert)).rejects.toThrow(/^HTTP 404$/);
    await expect(senders.slack(slack, alert)).rejects.toThrow(/^HTTP 404$/);
  });
});

describe("email", () => {
  /** Just enough of a mail server to take one message. Offers no encryption. */
  const mailServer = async () => {
    const got: string[] = [];
    const server = createServer((socket) => {
      let data = false;
      socket.write("220 test\r\n");
      socket.on("data", (chunk) => {
        const text = String(chunk);
        got.push(text);
        if (data && !text.endsWith("\r\n.\r\n")) return;
        const start = !data && text.startsWith("DATA");
        socket.write(start ? "354 go\r\n" : text.startsWith("QUIT") ? "221 bye\r\n" : "250 ok\r\n");
        data = start;
      });
      socket.on("error", () => {});
    });
    await new Promise<void>((done) => server.listen(0, "127.0.0.1", done));
    return { got, server, port: (server.address() as AddressInfo).port };
  };
  const alert: Alert = {
    id: 7,
    title: "Baby crying",
    message: "Nursery",
    severity: "critical",
    subject: "baby",
    snapshot: new Uint8Array([1, 2, 3]),
    event: {} as Alert["event"],
  };

  it("sends the alert with its picture, but never a password without encryption", async () => {
    const { got, server, port } = await mailServer();
    try {
      await senders.email({ host: "127.0.0.1", port, to: "mum@example.com" }, alert);
      const mail = got.join("");
      expect(mail).toContain("RCPT TO:<mum@example.com>");
      expect(mail).toContain("Subject: CRITICAL: Baby crying");
      expect(mail).toContain("filename=event-7.jpg");
      got.length = 0;
      const login = { host: "127.0.0.1", port, user: "me@example.com", password: "hunter2", to: "mum@example.com" };
      await expect(senders.email(login, alert)).rejects.toThrow();
      expect(got.join("")).not.toMatch(/AUTH|MAIL FROM/);
    } finally {
      server.close();
    }
  });
});

describe("webhook", () => {
  it("posts the versioned event with Standard Webhooks headers that verify", async () => {
    const calls: { headers: Record<string, string>; body: string }[] = [];
    const realFetch = globalThis.fetch;
    globalThis.fetch = (async (_url: string, init: RequestInit) => {
      calls.push({ headers: init.headers as Record<string, string>, body: String(init.body) });
      return new Response(null, { status: 204 });
    }) as typeof fetch;
    try {
      const id = await event("critical");
      const [row] = await sql<EventRow[]>`
        select e.*, c.name as camera_name from events e join cameras c on c.id = e.camera_id where e.id = ${id}`;
      const alert = {
        id,
        title: "",
        message: "",
        severity: "critical" as const,
        subject: "pet",
        event: eventV1(row!, "https://hg.example"),
      };
      await senders.webhook({ url: "https://receiver.example/hook", secret: "whsec_c2VjcmV0" }, alert);
    } finally {
      globalThis.fetch = realFetch;
    }
    const [{ headers, body }] = calls as [(typeof calls)[0]];
    const payload = JSON.parse(body);
    expect(payload).toMatchObject({
      schema: "home-guard.event.v1",
      type: "climbing",
      severity: "critical",
      subject: "pet",
      camera: { id: cameraId, name: "Living room" },
      zone: { name: "dining table", kind: "surface" },
      snapshot_url: "https://hg.example/api/media/snapshots/e1.jpg",
    });
    expect(headers["webhook-id"]).toBe(payload.id);
    const expected = createHmac("sha256", Buffer.from("secret"))
      .update(`${headers["webhook-id"]}.${headers["webhook-timestamp"]}.${body}`)
      .digest("base64");
    expect(headers["webhook-signature"]).toBe(`v1,${expected}`);
  });
});
