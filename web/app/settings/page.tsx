"use client";

import { useState } from "react";
import useSWR from "swr";
import { timeAgo } from "@/components/ui";
import { type ApiKey, api, type Camera, type Channel, fetcher } from "@/lib/api";

type Field = { key: string; label: string; secret?: boolean; optional?: boolean };
const CHANNELS: Record<Channel["kind"], { name: string; help: string; fields: Field[] }> = {
  ntfy: {
    name: "ntfy push",
    help: "Free, no account. Install the ntfy app, subscribe to a long random topic and enter the same topic here.",
    fields: [
      { key: "server", label: "Server (default https://ntfy.sh)", optional: true },
      { key: "topic", label: "Topic" },
      { key: "token", label: "Access token (optional)", secret: true, optional: true },
    ],
  },
  telegram: {
    name: "Telegram",
    help: "Message @BotFather, send /newbot and copy the token. Send your new bot any message, then get your chat id from @userinfobot.",
    fields: [
      { key: "bot_token", label: "Bot token", secret: true },
      { key: "chat_id", label: "Chat id" },
    ],
  },
  discord: {
    name: "Discord",
    help: "In your own server: channel settings (the gear) → Integrations → Webhooks → New Webhook → Copy Webhook URL.",
    fields: [{ key: "webhook_url", label: "Webhook link", secret: true }],
  },
  slack: {
    name: "Slack",
    help: "At api.slack.com/apps: create an app, turn on Incoming Webhooks, add one to a channel and copy its link. Slack gets text and a link, no picture.",
    fields: [{ key: "webhook_url", label: "Webhook link", secret: true }],
  },
  email: {
    name: "Email",
    help: "Gmail: server smtp.gmail.com, your address, and an app password from myaccount.google.com/apppasswords (needs 2-step verification), not your normal password.",
    fields: [
      { key: "to", label: "Send to" },
      { key: "host", label: "Mail server" },
      { key: "port", label: "Port (default 465)", optional: true },
      { key: "user", label: "User name", optional: true },
      { key: "password", label: "App password", secret: true, optional: true },
      { key: "from", label: "From (default: the user name)", optional: true },
    ],
  },
  webhook: {
    name: "Webhook",
    help: "For your own software: sends each event as signed JSON.",
    fields: [
      { key: "url", label: "URL" },
      { key: "secret", label: "Signing secret (optional)", secret: true, optional: true },
    ],
  },
};

function useAction() {
  const [msg, setMsg] = useState("");
  const run = async (fn: () => Promise<unknown>, ok = "") => {
    setMsg("");
    try {
      await fn();
      setMsg(ok);
    } catch (e) {
      setMsg(e instanceof Error ? e.message : "Something went wrong");
    }
  };
  return { msg, run };
}

function Cameras() {
  const { data, mutate } = useSWR<Camera[]>("/cameras", fetcher);
  const { msg, run } = useAction();
  const [phone, setPhone] = useState(false);
  const add = (form: FormData) =>
    run(async () => {
      const source = phone ? "push" : form.get("source");
      const { id } = await api<{ id: string }>("/cameras", {
        method: "POST",
        json: { name: form.get("name"), source, fps: Number(form.get("fps")) },
      });
      await mutate();
      if (phone) location.assign(`/cameras/${id}`);
    }, "Camera added. The detector picks it up within a few seconds.");

  return (
    <section className="card p-5">
      <h2 className="text-lg font-semibold">Cameras</h2>
      <div className="mt-4 divide-y divide-line">
        {data?.map((c) => (
          <div key={c.id} className="flex items-center gap-3 py-3 text-sm">
            <div className="min-w-0 flex-1">
              <div className="font-medium">{c.name}</div>
              <div className="truncate text-xs text-neutral-500">{c.source === "push" ? "Phone browser camera" : c.source}</div>
            </div>
            <button
              type="button"
              className="btn"
              onClick={() =>
                run(async () => {
                  await api(`/cameras/${c.id}`, { method: "PATCH", json: { enabled: !c.enabled } });
                  await mutate();
                })
              }
            >
              {c.enabled ? "Pause" : "Resume"}
            </button>
            <button
              type="button"
              className="btn text-danger"
              onClick={() =>
                confirm(`Delete ${c.name} and its events?`) &&
                run(async () => {
                  await api(`/cameras/${c.id}`, { method: "DELETE" });
                  await mutate();
                })
              }
            >
              Delete
            </button>
          </div>
        ))}
      </div>
      <div className="mt-4 flex gap-1 rounded-lg bg-ink p-1 text-xs md:w-fit">
        <button
          type="button"
          onClick={() => setPhone(false)}
          className={`rounded-md px-3 py-1.5 ${phone ? "text-neutral-500" : "bg-white/10 text-white"}`}
        >
          IP camera or phone app
        </button>
        <button
          type="button"
          onClick={() => setPhone(true)}
          className={`rounded-md px-3 py-1.5 ${phone ? "bg-white/10 text-white" : "text-neutral-500"}`}
        >
          A phone's browser
        </button>
      </div>
      <p className="mt-2 text-xs text-neutral-500">
        {phone
          ? "No app needed: after adding, open the camera's page on the phone and tap Start camera. Needs HTTPS."
          : "Tapo: rtsp://user:pass@IP:554/stream2. Android IP Webcam app: http://PHONE-IP:8080/video. Any RTSP, RTMP or MJPEG address works."}
      </p>
      <form action={add} className="mt-3 grid gap-3 md:grid-cols-[1fr_2fr_90px_auto] md:items-end">
        <label>
          <span className="label">Name</span>
          <input name="name" required placeholder="Living room" className="input" />
        </label>
        {phone ? (
          <div className="text-sm text-neutral-500 md:self-center">Streams from the phone's camera page</div>
        ) : (
          <label>
            <span className="label">Stream URL</span>
            <input name="source" required placeholder="rtsp://user:pass@192.168.1.50:554/stream2" className="input" />
          </label>
        )}
        <label>
          <span className="label">FPS</span>
          <input name="fps" type="number" min={1} max={30} defaultValue={5} className="input" />
        </label>
        <button type="submit" className="btn-primary">
          Add camera
        </button>
      </form>
      {msg && <p className="mt-3 text-sm text-neutral-400">{msg}</p>}
    </section>
  );
}

function Channels() {
  const { data, mutate } = useSWR<Channel[]>("/channels", fetcher);
  const [kind, setKind] = useState<Channel["kind"]>("ntfy");
  const { msg, run } = useAction();
  const add = (form: FormData) =>
    run(async () => {
      const config = Object.fromEntries(CHANNELS[kind].fields.map((f) => [f.key, form.get(f.key)]).filter(([, v]) => v));
      await api("/channels", { method: "POST", json: { name: form.get("name"), kind, min_severity: form.get("min_severity"), config } });
      await mutate();
    }, "Channel added.");

  return (
    <section className="card p-5">
      <h2 className="text-lg font-semibold">Alert channels</h2>
      <p className="text-sm text-neutral-500">
        Every event goes to each enabled channel at or above its severity. Failed sends retry with backoff.
      </p>
      <div className="mt-4 divide-y divide-line">
        {data?.map((c) => (
          <div key={c.id} className="flex items-center gap-3 py-3 text-sm">
            <div className="min-w-0 flex-1">
              <div className="font-medium">
                {c.name} <span className="text-xs text-neutral-500">{CHANNELS[c.kind].name}</span>
              </div>
              <div className="text-xs text-neutral-500">
                {c.min_severity === "critical" ? "Critical only" : "All alerts"} · {c.enabled ? "on" : "off"}
              </div>
            </div>
            <button
              type="button"
              className="btn"
              onClick={() => run(() => api(`/channels/${c.id}/test`, { method: "POST" }), `Test sent to ${c.name}.`)}
            >
              Send test
            </button>
            <button
              type="button"
              className="btn"
              onClick={() =>
                run(async () => {
                  await api(`/channels/${c.id}`, { method: "PATCH", json: { enabled: !c.enabled } });
                  await mutate();
                })
              }
            >
              {c.enabled ? "Turn off" : "Turn on"}
            </button>
            <button
              type="button"
              className="btn text-danger"
              onClick={() =>
                run(async () => {
                  await api(`/channels/${c.id}`, { method: "DELETE" });
                  await mutate();
                })
              }
            >
              Delete
            </button>
          </div>
        ))}
      </div>
      <form action={add} className="mt-4 grid gap-3 md:grid-cols-2">
        <label>
          <span className="label">Name</span>
          <input name="name" required placeholder="My phone" className="input" />
        </label>
        <label>
          <span className="label">Type</span>
          <select value={kind} onChange={(e) => setKind(e.target.value as Channel["kind"])} className="input">
            {(Object.keys(CHANNELS) as Channel["kind"][]).map((k) => (
              <option key={k} value={k}>
                {CHANNELS[k].name}
              </option>
            ))}
          </select>
        </label>
        <p className="text-xs text-neutral-500 md:col-span-2">{CHANNELS[kind].help}</p>
        {CHANNELS[kind].fields.map((f) => (
          <label key={f.key}>
            <span className="label">{f.label}</span>
            <input name={f.key} type={f.secret ? "password" : "text"} required={!f.optional} autoComplete="off" className="input" />
          </label>
        ))}
        <label>
          <span className="label">Send</span>
          <select name="min_severity" className="input">
            <option value="warning">All alerts</option>
            <option value="critical">Critical only (climbing, danger, babies)</option>
          </select>
        </label>
        <div className="md:col-span-2">
          <button type="submit" className="btn-primary">
            Add channel
          </button>
        </div>
      </form>
      {msg && <p className="mt-3 text-sm text-neutral-400">{msg}</p>}
    </section>
  );
}

function Keys() {
  const { data, mutate } = useSWR<ApiKey[]>("/keys", fetcher);
  const [created, setCreated] = useState("");
  const { msg, run } = useAction();
  const add = (form: FormData) =>
    run(async () => {
      const k = await api<ApiKey>("/keys", { method: "POST", json: { name: form.get("name") } });
      setCreated(k.key ?? "");
      await mutate();
    });

  return (
    <section className="card p-5">
      <h2 className="text-lg font-semibold">API keys</h2>
      <p className="mt-1 text-xs text-neutral-500">
        For an NVR, a cloud service or a script: send <code>Authorization: Bearer KEY</code> to any <code>/api</code> route.
      </p>
      <div className="mt-4 divide-y divide-line">
        {data?.map((k) => (
          <div key={k.id} className="flex items-center gap-3 py-3 text-sm">
            <div className="min-w-0 flex-1">
              <div className="font-medium">{k.name}</div>
              <div className="text-xs text-neutral-500">
                {k.prefix}… · {k.last_used_at ? `used ${timeAgo(k.last_used_at)}` : "never used"}
              </div>
            </div>
            <button
              type="button"
              className="btn text-danger"
              onClick={() =>
                confirm(`Revoke ${k.name}? Anything using it stops working.`) &&
                run(async () => {
                  await api(`/keys/${k.id}`, { method: "DELETE" });
                  await mutate();
                })
              }
            >
              Revoke
            </button>
          </div>
        ))}
      </div>
      {created && (
        <p className="mt-3 break-all rounded-md bg-white/5 p-3 font-mono text-xs">
          {created}
          <span className="mt-1 block font-sans text-neutral-500">Copy it now: it is not shown again.</span>
        </p>
      )}
      <form action={add} className="mt-3 flex items-end gap-3">
        <label className="flex-1">
          <span className="label">Name</span>
          <input name="name" required placeholder="Office NVR" className="input" />
        </label>
        <button type="submit" className="btn-primary">
          Create key
        </button>
      </form>
      {msg && <p className="mt-3 text-sm text-neutral-400">{msg}</p>}
    </section>
  );
}

export default function Settings() {
  return (
    <div className="space-y-6">
      <h1 className="text-2xl font-semibold tracking-tight">Settings</h1>
      <Cameras />
      <Channels />
      <Keys />
    </div>
  );
}
