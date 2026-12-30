const PHRASE = { furniture: "chewing or damaging the", surface: "climbing on the", danger: "near the", crying: "crying" } as const;

export interface EventRow {
  id: number;
  camera_id: string;
  camera_name: string;
  zone_id: string | null;
  zone_name: string;
  kind: keyof typeof PHRASE;
  subject: "pet" | "baby";
  severity: "warning" | "critical";
  confidence: number;
  note: string;
  snapshot: string | null;
  clip?: string | null;
  attempts: number;
  created_at: Date;
}

export const TYPE = { furniture: "chewing", surface: "climbing", danger: "danger_zone", crying: "crying" } as const;

/** The stable, versioned shape sent to webhooks and the live event stream. Documented in docs/events.md. */
export interface EventV1 {
  schema: "home-guard.event.v1";
  id: string;
  type: (typeof TYPE)[keyof typeof TYPE];
  severity: EventRow["severity"];
  subject: EventRow["subject"];
  confidence: number;
  title: string;
  note: string;
  camera: { id: string; name: string };
  zone: { id: string | null; name: string; kind: EventRow["kind"] };
  created_at: string;
  url?: string;
  snapshot_url?: string;
  clip_url?: string;
}

export function eventV1(e: EventRow, publicUrl?: string): EventV1 {
  const media = (path?: string | null) => (publicUrl && path ? `${publicUrl}/api/media/${path}` : undefined);
  return {
    schema: "home-guard.event.v1",
    id: `evt_${e.id}`,
    type: TYPE[e.kind],
    severity: e.severity,
    subject: e.subject,
    confidence: Math.round(e.confidence * 100) / 100,
    title: title(e),
    note: e.note,
    camera: { id: e.camera_id, name: e.camera_name },
    zone: { id: e.zone_id, name: e.zone_name, kind: e.kind },
    created_at: e.created_at.toISOString(),
    ...(publicUrl && { url: `${publicUrl}/events?id=${e.id}` }),
    ...(media(e.snapshot) && { snapshot_url: media(e.snapshot) }),
    ...(media(e.clip) && { clip_url: media(e.clip) }),
  };
}

export const title = (e: Pick<EventRow, "kind" | "subject" | "zone_name">) =>
  `${e.subject[0]?.toUpperCase()}${e.subject.slice(1)} ${PHRASE[e.kind]} ${e.zone_name}`.trimEnd();

/** Seconds to wait before retry n (1-based): 5, 10, 20, 40 ... capped at 5 minutes. */
export const backoff = (attempt: number) => Math.min(300, 5 * 2 ** (attempt - 1));

export const severityRank = { warning: 0, critical: 1 } as const;
