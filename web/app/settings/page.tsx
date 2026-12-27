"use client";

import { useState } from "react";
import useSWR from "swr";
import { api, type Camera, type Channel, fetcher } from "@/lib/api";

const CHANNEL_FIELDS: Record<Channel["kind"], { key: string; label: string; secret?: boolean }[]> = {
  ntfy: [
    { key: "server", label: "Server (default https://ntfy.sh)" },
    { key: "topic", label: "Topic" },
    { key: "token", label: "Access token (optional)", secret: true },
  ],
  telegram: [
    { key: "bot_token", label: "Bot token", secret: true },
    { key: "chat_id", label: "Chat id" },
  ],
  webhook: [
    { key: "url", label: "URL" },
    { key: "secret", label: "Signing secret (optional)", secret: true },
  ],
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
  const add = (form: FormData) =>
    run(async () => {
      await api("/cameras", { method: "POST", json: { name: form.get("name"), source: form.get("source"), fps: Number(form.get("fps")) } });
      await mutate();
    }, "Camera added. The detector picks it up within a few seconds.");

  return (
    <section className="card p-5">
      <h2 className="text-lg font-semibold">Cameras</h2>
      <div className="mt-4 divide-y divide-line">
        {data?.map((c) => (
          <div key={c.id} className="flex items-center gap-3 py-3 text-sm">
            <div className="min-w-0 flex-1">
              <div className="font-medium">{c.name}</div>
              <div className="truncate text-xs text-neutral-500">{c.source}</div>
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
      <form action={add} className="mt-4 grid gap-3 md:grid-cols-[1fr_2fr_90px_auto] md:items-end">
        <label>
          <span className="label">Name</span>
          <input name="name" required placeholder="Living room" className="input" />
        </label>
        <label>
          <span className="label">RTSP URL</span>
          <input name="source" required placeholder="rtsp://user:pass@192.168.1.50:554/stream2" className="input" />
        </label>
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
      const config = Object.fromEntries(CHANNEL_FIELDS[kind].map((f) => [f.key, form.get(f.key)]).filter(([, v]) => v));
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
                {c.name} <span className="text-xs text-neutral-500">{c.kind}</span>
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
            <option value="ntfy">ntfy push</option>
            <option value="telegram">Telegram</option>
            <option value="webhook">Webhook</option>
          </select>
        </label>
        {CHANNEL_FIELDS[kind].map((f) => (
          <label key={f.key}>
            <span className="label">{f.label}</span>
            <input name={f.key} type={f.secret ? "password" : "text"} autoComplete="off" className="input" />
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

export default function Settings() {
  return (
    <div className="space-y-6">
      <h1 className="text-2xl font-semibold tracking-tight">Settings</h1>
      <Cameras />
      <Channels />
    </div>
  );
}
