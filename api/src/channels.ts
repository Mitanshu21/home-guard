import { createHmac } from "node:crypto";
import { z } from "zod";

export interface Alert {
  id: number;
  title: string;
  message: string;
  severity: "warning" | "critical";
  subject: string;
  url?: string;
  snapshot?: Uint8Array<ArrayBuffer>;
}

export const channelConfigs = {
  ntfy: z.object({ server: z.string().url().default("https://ntfy.sh"), topic: z.string().min(1), token: z.string().optional() }),
  telegram: z.object({ bot_token: z.string().min(1), chat_id: z.string().min(1) }),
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

  async webhook(raw, alert) {
    const c = channelConfigs.webhook.parse(raw);
    const body = JSON.stringify({ ...alert, snapshot: alert.snapshot && Buffer.from(alert.snapshot).toString("base64") });
    const headers: Record<string, string> = { "Content-Type": "application/json" };
    if (c.secret) headers["X-HomeGuard-Signature"] = `sha256=${createHmac("sha256", c.secret).update(body).digest("hex")}`;
    await ok(await fetch(c.url, { method: "POST", body, headers, signal: timeout() }));
  },
};
