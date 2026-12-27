"use client";

import { useState } from "react";
import { api } from "@/lib/api";

export default function Login() {
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(form: FormData) {
    setBusy(true);
    setError("");
    try {
      await api("/auth/login", { method: "POST", json: Object.fromEntries(form) });
      location.assign("/");
    } catch (e) {
      setError(e instanceof Error ? e.message : "Sign-in failed");
      setBusy(false);
    }
  }

  return (
    <div className="grid min-h-screen place-items-center p-6">
      <form action={submit} className="card w-full max-w-sm space-y-4 p-6">
        <div>
          <div className="text-lg font-semibold">home-guard</div>
          <p className="text-sm text-neutral-500">Sign in to your cameras.</p>
        </div>
        <label className="block">
          <span className="label">Email</span>
          <input name="email" type="email" autoComplete="username" required className="input" />
        </label>
        <label className="block">
          <span className="label">Password</span>
          <input name="password" type="password" autoComplete="current-password" required className="input" />
        </label>
        {error && <p className="text-sm text-danger">{error}</p>}
        <button type="submit" disabled={busy} className="btn-primary w-full justify-center">
          {busy ? "Signing in…" : "Sign in"}
        </button>
      </form>
    </div>
  );
}
