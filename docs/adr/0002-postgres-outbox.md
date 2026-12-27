# ADR 0002: PostgreSQL as the event store and alert outbox

**Status:** accepted, Dec 2026

**Context.** Alerts must survive restarts and network failures and must not be sent twice. A message broker would add another service to run at home.

**Decision.** The detector only inserts events. The API delivers them using the transactional-outbox pattern: `LISTEN/NOTIFY` for instant wake-up, a 5 s sweep for retries, `FOR UPDATE SKIP LOCKED` for safe concurrency, a `deliveries` table for per-channel idempotency, and exponential backoff.

**Consequences.** One database to back up. Throughput is far beyond what a home needs. If the API is down, events queue and go out when it returns.
