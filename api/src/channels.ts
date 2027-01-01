import { createHmac } from "node:crypto";
import nodemailer from "nodemailer";
import { z } from "zod";
import type { EventV1 } from "./alerts.js";

export interface Alert {
  id: number;
  title: string;
  message: string;
  severity: "warning" | "critical";
  subject: string;
  url?: string;
  snapshot?: Uint8Array<ArrayBuffer>;
  event: EventV1;
}

/** Standard Webhooks (standardwebhooks.com) signature: HMAC-SHA256 over "id.timestamp.body", base64. */
export function signWebhook(secret: string, id: string, timestamp: number, body: string): string {
  const key = secret.startsWith("whsec_") ? Buffer.from(secret.slice(6), "base64") : Buffer.from(secret);
  return `v1,${createHmac("sha256", key).update(`${id}.${timestamp}.${body}`).digest("base64")}`;
}

/** A webhook link of one service. The link itself is the secret, so it is masked like a password. */
const link = (pattern: RegExp, example: string) => z.string().trim().regex(pattern, `Paste the whole webhook link: ${example}`);

export const channelConfigs = {
  ntfy: z.object({ server: z.string().url().default("https://ntfy.sh"), topic: z.string().min(1), token: z.string().optional() }),
  telegram: z.object({ bot_token: z.string().min(1), chat_id: z.string().min(1) }),
  discord: z.object({
    webhook_url: link(
      /^https:\/\/(?:(?:ptb|canary)\.)?discord(?:app)?\.com\/api\/webhooks\/\d+\/[\w-]+$/,
      "https://discord.com/api/webhooks/...",
    ),
  }),
  slack: z.object({
    webhook_url: link(/^https:\/\/hooks\.slack\.com\/services\/[\w/]+$/, "https://hooks.slack.com/services/..."),
  }),
  email: z.object({
    host: z.string().trim().min(1),
    port: z.coerce.number().int().min(1).max(65535).default(465),
    user: z.string().trim().optional(),
    password: z.string().optional(),
    to: z.string().trim().email(),
    from: z.string().trim().email().optional(), // default: the user name, which most providers insist on
  }),
  webhook: z.object({ url: z.string().url(), secret: z.string().optional() }),
};
export type ChannelKind = keyof typeof channelConfigs;
type Sender = (config: unknown, alert: Alert) => Promise<void>;

const timeout = () => AbortSignal.timeout(15_000);
const ascii = (s: string) => s.replace(/[^\x20-\x7e]/g, ""); // HTTP headers must be plain ASCII

async function ok(res: Response): Promise<void> {
  if (!res.ok) throw new Error(`HTTP ${res.status}`); // status only: URLs can hold bot tokens
}

export const senders: Record<ChannelKind, Sender> = {
  async ntfy(raw, alert) {
    const c = channelConfigs.ntfy.parse(raw);
    const headers: Record<string, string> = {
      Title: ascii(alert.title),
      Message: ascii(alert.message).slice(0, 300),
      Priority: alert.severity === "critical" ? "urgent" : "high",
      Tags: `warning,${alert.subject}`,
      ...(alert.url && { Click: alert.url }),
      ...(alert.snapshot && { Filename: `event-${alert.id}.jpg` }),
      ...(c.token && { Authorization: `Bearer ${c.token}` }),
    };
    await ok(await fetch(`${c.server}/${c.topic}`, { method: "PUT", body: alert.snapshot ?? alert.message, headers, signal: timeout() }));
  },

  async telegram(raw, alert) {
    const c = channelConfigs.telegram.parse(raw);
    const caption = [alert.title, alert.message, alert.url].filter(Boolean).join("\n");
    const form = new FormData();
    form.set("chat_id", c.chat_id);
    if (alert.snapshot) {
      form.set("caption", caption);
      form.set("photo", new Blob([alert.snapshot], { type: "image/jpeg" }), `event-${alert.id}.jpg`);
    } else form.set("text", caption);
    const method = alert.snapshot ? "sendPhoto" : "sendMessage";
    await ok(await fetch(`https://api.telegram.org/bot${c.bot_token}/${method}`, { method: "POST", body: form, signal: timeout() }));
  },

  async discord(raw, alert) {
    const c = channelConfigs.discord.parse(raw);
    const content = [`**${alert.title}**`, alert.message, alert.url].filter(Boolean).join("\n").slice(0, 2000);
    const form = new FormData();
    form.set("payload_json", JSON.stringify({ content, allowed_mentions: { parse: [] } })); // a camera called @everyone pings nobody
    if (alert.snapshot) form.set("files[0]", new Blob([alert.snapshot], { type: "image/jpeg" }), `event-${alert.id}.jpg`);
    await ok(await fetch(c.webhook_url, { method: "POST", body: form, signal: timeout() }));
  },

  /** Text only: Slack's incoming webhooks take no files. The link opens the event with its snapshot and clip. */
  async slack(raw, alert) {
    const c = channelConfigs.slack.parse(raw);
    const safe = (s: string) => s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
    const text = [`*${safe(alert.title)}*`, safe(alert.message), alert.url && `<${alert.url}|Open event>`].filter(Boolean).join("\n");
    const headers = { "Content-Type": "application/json" };
    await ok(await fetch(c.webhook_url, { method: "POST", body: JSON.stringify({ text }), headers, signal: timeout() }));
  },

  async email(raw, alert) {
    const c = channelConfigs.email.parse(raw);
    const limit = 15_000;
    const mail = nodemailer.createTransport({
      host: c.host,
      port: c.port,
      secure: c.port === 465,
      requireTLS: Boolean(c.password), // never send a password in the clear
      ...(c.user && { auth: { user: c.user, pass: c.password ?? "" } }),
      connectionTimeout: limit,
      greetingTimeout: limit,
      socketTimeout: limit,
    });
    await mail.sendMail({
      from: { name: "home-guard", address: c.from ?? (c.user?.includes("@") ? c.user : c.to) },
      to: c.to,
      subject: alert.severity === "critical" ? `CRITICAL: ${alert.title}` : alert.title,
      text: [alert.title, alert.message, alert.url].filter(Boolean).join("\n"),
      priority: alert.severity === "critical" ? "high" : "normal",
      attachments: alert.snapshot ? [{ filename: `event-${alert.id}.jpg`, content: Buffer.from(alert.snapshot) }] : [],
    });
  },

  async webhook(raw, alert) {
    const c = channelConfigs.webhook.parse(raw);
    const snapshot = alert.snapshot && Buffer.from(alert.snapshot).toString("base64");
    const body = JSON.stringify({ ...alert.event, ...(snapshot && { snapshot_jpeg_base64: snapshot }) });
    const timestamp = Math.floor(Date.now() / 1000);
    const headers: Record<string, string> = {
      "Content-Type": "application/json",
      "webhook-id": alert.event.id, // the same on every retry, so receivers can drop duplicates
      "webhook-timestamp": String(timestamp),
    };
    if (c.secret) headers["webhook-signature"] = signWebhook(c.secret, alert.event.id, timestamp, body);
    await ok(await fetch(c.url, { method: "POST", body, headers, signal: timeout() }));
  },
};
