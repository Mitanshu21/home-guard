"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import useSWR from "swr";
import { api, fetcher } from "@/lib/api";

// AGPL-3.0 section 13: people using the dashboard over a network get a link to its source. Point a modified build at yours.
const SOURCE_URL = process.env.NEXT_PUBLIC_SOURCE_URL ?? "https://github.com/Mitanshu21/home-guard";

const NAV = [
  { href: "/", label: "Overview" },
  { href: "/events", label: "Events" },
  { href: "/settings", label: "Settings" },
];

export function Shell({ children }: { children: React.ReactNode }) {
  const path = usePathname();
  const isLogin = path === "/login";
  const { data: me } = useSWR<{ email: string }>(isLogin ? null : "/auth/me", fetcher);
  if (isLogin) return <>{children}</>;
  if (!me) return <div className="grid min-h-screen place-items-center text-neutral-500">Loading…</div>;

  const logout = async () => {
    await api("/auth/logout", { method: "POST" });
    location.assign("/login");
  };
  return (
    <div className="min-h-screen md:grid md:grid-cols-[220px_1fr]">
      <aside className="flex items-center justify-between gap-4 border-b border-line px-5 py-4 md:flex-col md:items-stretch md:justify-start md:border-r md:border-b-0">
        <Link href="/" className="flex items-center gap-2 text-lg font-semibold tracking-tight">
          <span className="grid size-7 place-items-center rounded-md bg-detect/20 text-detect">◎</span> home-guard
        </Link>
        <nav className="flex gap-1 md:mt-6 md:flex-col">
          {NAV.map((n) => {
            const active = n.href === "/" ? path === "/" || path.startsWith("/cameras") : path.startsWith(n.href);
            return (
              <Link
                key={n.href}
                href={n.href}
                className={`rounded-lg px-3 py-2 text-sm ${active ? "bg-white/10 text-white" : "text-neutral-400 hover:text-white"}`}
              >
                {n.label}
              </Link>
            );
          })}
        </nav>
        <div className="hidden text-xs text-neutral-500 md:mt-auto md:block">
          <div className="truncate">{me.email}</div>
          <button type="button" onClick={logout} className="mt-2 hover:text-white">
            Sign out
          </button>
          <a href={SOURCE_URL} className="mt-3 block hover:text-white">
            Source code (AGPL-3.0)
          </a>
        </div>
      </aside>
      <main className="mx-auto w-full max-w-7xl p-5 md:p-8">{children}</main>
    </div>
  );
}
