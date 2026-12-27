const PHRASE = { furniture: "chewing or damaging the", surface: "climbing on the", danger: "near the" } as const;

export interface EventRow {
  id: number;
  camera_id: string;
  camera_name: string;
  zone_name: string;
  kind: keyof typeof PHRASE;
  subject: string;
  severity: "warning" | "critical";
  note: string;
  snapshot: string | null;
  attempts: number;
}

export const title = (e: Pick<EventRow, "kind" | "subject" | "zone_name">) =>
  `${e.subject[0]?.toUpperCase()}${e.subject.slice(1)} ${PHRASE[e.kind]} ${e.zone_name}`;

/** Seconds to wait before retry n (1-based): 5, 10, 20, 40 ... capped at 5 minutes. */
export const backoff = (attempt: number) => Math.min(300, 5 * 2 ** (attempt - 1));

export const severityRank = { warning: 0, critical: 1 } as const;
