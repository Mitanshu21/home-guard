# Event schema and integrations

Every alert is published as one JSON object, `home-guard.event.v1`, through three routes. Fields are only ever added
within v1; a breaking change gets a new `schema` value.

```json
{
  "schema": "home-guard.event.v1",
  "id": "evt_1042",
  "type": "climbing",
  "severity": "critical",
  "subject": "baby",
  "confidence": 0.81,
  "title": "Baby climbing on the dining table",
  "note": "",
  "camera": { "id": "6f1c…", "name": "Living room" },
  "zone": { "id": "a2e4…", "name": "dining table", "kind": "surface" },
  "created_at": "2026-12-28T10:15:03.120Z",
  "url": "https://hg.example/events?id=1042",
  "snapshot_url": "https://hg.example/api/media/snapshots/6f1c…/20261228-101503-surface-baby.jpg",
  "clip_url": "https://hg.example/api/media/clips/6f1c…/20261228-101503-surface-baby.mp4"
}
```

| Field | Values |
|---|---|
| `type` | `chewing` (zone kind `furniture`), `climbing` (`surface`), `danger_zone` (`danger`), `crying` (`crying`: heard, so `zone.id` is null and `zone.name` empty) |
| `severity` | `warning`, `critical` |
| `subject` | `pet`, `baby` |
| `confidence` | detector score of the subject, 0 to 1 |
| `note` | the confirm model's answer, empty when none ran. For `crying`, who was in view |
| `url`, `snapshot_url`, `clip_url` | only when `PUBLIC_URL` is set; media URLs need a session or an API key. `clip_url` is sent once the clip exists, so webhooks usually leave it out |

## 1. Webhooks (push)

Add a webhook channel in Settings or `POST /api/channels`. Each alert is a `POST` of the event, plus
`snapshot_jpeg_base64` when a snapshot exists. Headers follow [Standard Webhooks](https://www.standardwebhooks.com):

| Header | |
|---|---|
| `webhook-id` | the event id; identical on retries, so drop duplicates on it |
| `webhook-timestamp` | Unix seconds; reject requests older than 5 minutes |
| `webhook-signature` | `v1,<base64 HMAC-SHA256 of "id.timestamp.body">`, only when the channel has a secret |

A secret starting with `whsec_` is base64-decoded first, as the Standard Webhooks libraries expect; any other secret is
used as plain bytes. Verifying in Node:

```js
import { createHmac, timingSafeEqual } from "node:crypto";

function verify(secret, headers, body) {
  const id = headers["webhook-id"], ts = headers["webhook-timestamp"];
  if (Math.abs(Date.now() / 1000 - Number(ts)) > 300) return false;
  const key = secret.startsWith("whsec_") ? Buffer.from(secret.slice(6), "base64") : Buffer.from(secret);
  const want = Buffer.from(createHmac("sha256", key).update(`${id}.${ts}.${body}`).digest("base64"));
  return headers["webhook-signature"].split(" ").some((s) => {
    const got = Buffer.from(s.replace(/^v1,/, ""));
    return got.length === want.length && timingSafeEqual(got, want);
  });
}
```

Delivery is at least once: the API retries with exponential backoff (5 s doubling, capped at 5 minutes, 6 tries by
default, `NOTIFY_MAX_ATTEMPTS`), and a channel that already accepted an event is never sent it again.

## 2. Live stream (pull, no public endpoint needed)

`GET /api/events/stream` is a [server-sent events](https://html.spec.whatwg.org/multipage/server-sent-events.html)
stream: one `alert` message per event, with the event id as the SSE id and a comment ping every 25 s. After a
disconnect, reconnecting with `Last-Event-ID` replays up to 100 missed events.

```bash
curl -N -H "Authorization: Bearer $HG_KEY" https://hg.example/api/events/stream
```

## 3. REST

`GET /api/events` pages through stored events (dashboard format, newest first, `before` cursor). The full API is in
[openapi.yaml](openapi.yaml).

## Authentication for machines

Create a key in Settings → API keys and send `Authorization: Bearer hg_…`. Only a hash is stored; revoke a key and it
stops working at once. Keys can call every `/api` route except managing keys.
