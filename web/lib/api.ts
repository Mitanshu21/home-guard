export type Kind = "furniture" | "surface" | "danger";
export type EventKind = Kind | "crying";
export type Subject = "pet" | "baby";

export interface Camera {
  id: string;
  name: string;
  source: string;
  fps: number;
  enabled: boolean;
  zone_count: number;
  zones_scanned_at: string | null;
  scan_requested: boolean;
  view_changed_at: string | null;
  has_sound: boolean | null; // null: not known yet
}
export interface CameraStatus {
  preview_age_s: number | null;
  problem: string | null;
}
export interface Zone {
  id: string;
  camera_id: string;
  name: string;
  kind: Kind;
  points: [number, number][];
  subjects: Subject[];
  dwell_s: number | null;
  min_overlap: number;
  min_motion: number;
  cooldown_s: number;
  enabled: boolean;
  source: "manual" | "auto";
}
export interface HgEvent {
  id: number;
  camera_id: string;
  camera_name: string;
  zone_name: string;
  kind: EventKind;
  subject: Subject;
  title: string;
  severity: "warning" | "critical";
  confidence: number;
  note: string;
  snapshot: string | null;
  clip: string | null;
  status: "pending" | "sent" | "failed" | "suppressed";
  attempts: number;
  last_error: string | null;
  deliveries: number;
  acknowledged_at: string | null;
  created_at: string;
}
export interface Channel {
  id: string;
  name: string;
  kind: "ntfy" | "telegram" | "discord" | "slack" | "email" | "webhook";
  config: Record<string, string>;
  min_severity: "warning" | "critical";
  enabled: boolean;
}
export interface ApiKey {
  id: string;
  name: string;
  prefix: string;
  created_at: string;
  last_used_at: string | null;
  key?: string;
}
export interface Stats {
  alerts_24h: number;
  critical_24h: number;
  suppressed_24h: number;
  failed_24h: number;
  unacknowledged: number;
  by_kind: Partial<Record<EventKind, number>>;
}

export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message);
  }
}

/** Same-origin call to the API; a 401 sends the browser to the login page. */
export async function api<T>(path: string, init: RequestInit & { json?: unknown } = {}): Promise<T> {
  const { json, headers, ...rest } = init;
  const res = await fetch(`/api${path}`, {
    ...rest,
    headers: json === undefined ? headers : { "Content-Type": "application/json", ...headers },
    body: json === undefined ? rest.body : JSON.stringify(json),
  });
  if (res.status === 401 && !location.pathname.startsWith("/login")) location.assign("/login");
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    const issue = Object.values<string[]>(body.issues ?? {}).flat()[0]; // say what was wrong, not just "invalid request"
    throw new ApiError(res.status, issue ?? body.error ?? res.statusText);
  }
  return (res.status === 204 ? undefined : await res.json()) as T;
}

export const fetcher = <T>(path: string) => api<T>(path);
export const media = (path: string) => `/api/media/${path}`;
export const KIND_LABEL: Record<Kind, string> = { furniture: "Chewing / damage", surface: "Climbing", danger: "Danger zone" };
export const EVENT_LABEL: Record<EventKind, string> = { ...KIND_LABEL, crying: "Crying" };
