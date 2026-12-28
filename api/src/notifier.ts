import { readFile } from "node:fs/promises";
import { join } from "node:path";
import type { FastifyBaseLogger } from "fastify";
import { backoff, type EventRow, eventV1, severityRank, title } from "./alerts.js";
import { type ChannelKind, senders } from "./channels.js";
import type { Config } from "./config.js";
import type { Sql, Tx } from "./db.js";
import { notifications } from "./metrics.js";

interface ChannelRow {
  id: string;
  name: string;
  kind: ChannelKind;
  config: unknown;
  min_severity: keyof typeof severityRank;
}

/**
 * Transactional outbox: the detector inserts events, this delivers them.
 * Row locks with SKIP LOCKED make it safe to run several API replicas; the deliveries table
 * makes retries idempotent per channel; failures back off exponentially up to NOTIFY_MAX_ATTEMPTS.
 */
export class Notifier {
  private running = false;
  private again = false;
  private timer?: NodeJS.Timeout;

  constructor(
    private sql: Sql,
    private config: Config,
    private log: FastifyBaseLogger,
    private send = senders,
  ) {}

  async start(): Promise<void> {
    await this.sql.listen(
      "events",
      () => void this.drain(),
      () => void this.drain(),
    );
    this.timer = setInterval(() => void this.drain(), 5_000); // retries, and anything missed while disconnected
  }

  stop(): void {
    clearInterval(this.timer);
  }

  /** Process due events until none are left. Concurrent calls coalesce into one extra pass. */
  async drain(): Promise<void> {
    if (this.running) {
      this.again = true;
      return;
    }
    this.running = true;
    try {
      do this.again = false;
      while ((await this.batch()) > 0 || this.again);
    } catch (err) {
      this.log.error({ err }, "notifier pass failed");
    } finally {
      this.running = false;
    }
  }

  private async batch(): Promise<number> {
    return this.sql.begin(async (tx) => {
      const events = await tx<EventRow[]>`
        select e.id, e.camera_id, c.name as camera_name, e.zone_id, e.zone_name, e.kind, e.subject, e.severity,
               e.confidence, e.note, e.snapshot, e.clip, e.attempts, e.created_at
        from events e join cameras c on c.id = e.camera_id
        where e.status = 'pending' and e.next_attempt_at <= now()
        order by e.id limit 10 for update of e skip locked`;
      if (!events.length) return 0;
      const channels = await tx<ChannelRow[]>`select id, name, kind, config, min_severity from channels where enabled`;
      for (const event of events) {
        const delivered = new Set(
          (await tx<{ channel_id: string }[]>`select channel_id from deliveries where event_id = ${event.id}`).map((r) => r.channel_id),
        );
        const targets = channels.filter((c) => severityRank[event.severity] >= severityRank[c.min_severity]);
        const errors = await this.deliver(
          tx,
          event,
          targets.filter((c) => !delivered.has(c.id)),
        );
        const attempts = event.attempts + 1;
        if (!targets.length) {
          await tx`update events set status = 'failed', attempts = ${attempts}, last_error = 'no alert channel enabled' where id = ${event.id}`;
        } else if (!errors.length) {
          await tx`update events set status = 'sent', attempts = ${attempts}, last_error = null where id = ${event.id}`;
        } else {
          const status = attempts >= this.config.NOTIFY_MAX_ATTEMPTS ? "failed" : "pending";
          await tx`update events set status = ${status}, attempts = ${attempts}, last_error = ${errors.join("; ")},
                   next_attempt_at = now() + make_interval(secs => ${backoff(attempts)}) where id = ${event.id}`;
        }
      }
      return events.length;
    });
  }

  private async deliver(tx: Tx, event: EventRow, channels: ChannelRow[]): Promise<string[]> {
    if (!channels.length) return [];
    const snapshot = event.snapshot
      ? await readFile(join(this.config.MEDIA_DIR, event.snapshot)).then(
          (b) => new Uint8Array(b),
          () => undefined,
        )
      : undefined;
    const alert = {
      id: event.id,
      title: title(event),
      message: [event.camera_name, event.note].filter(Boolean).join(" - "),
      severity: event.severity,
      subject: event.subject,
      url: this.config.PUBLIC_URL && `${this.config.PUBLIC_URL}/events?id=${event.id}`,
      snapshot,
      event: eventV1(event, this.config.PUBLIC_URL),
    };
    const errors: string[] = [];
    for (const channel of channels) {
      try {
        await this.send[channel.kind](channel.config, alert);
        await tx`insert into deliveries (event_id, channel_id) values (${event.id}, ${channel.id}) on conflict do nothing`;
        notifications.inc({ channel: channel.kind, result: "sent" });
      } catch (err) {
        const message = err instanceof Error ? err.message : String(err);
        errors.push(`${channel.name}: ${message}`);
        notifications.inc({ channel: channel.kind, result: "error" });
        this.log.warn({ eventId: event.id, channel: channel.name, error: message }, "alert delivery failed");
      }
    }
    return errors;
  }
}
