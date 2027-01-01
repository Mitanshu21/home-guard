# Architecture

```mermaid
flowchart LR
  cam["Tapo / RTSP cameras"] --> go2rtc
  subgraph Docker Compose
    go2rtc["go2rtc<br/>one connection per camera"]
    det["detector (Python)<br/>D-FINE / YOLOX on ONNX Runtime · zones · rules"]
    pg[("PostgreSQL<br/>cameras · zones · events · outbox")]
    api["api (Fastify, TypeScript)<br/>auth · REST · notifier · live proxy"]
    web["web (Next.js)<br/>dashboard"]
    caddy["Caddy<br/>single origin :8080"]
    media[("media volume<br/>snapshots · clips · previews")]
  end
  go2rtc -- RTSP restream --> det
  det -- insert event --> pg
  det -- write --> media
  pg -- LISTEN/NOTIFY --> api
  api -- push with snapshot --> phone["ntfy · Telegram · Discord · Slack · email · signed webhook"]
  api -- SSE event stream --> client["NVR / vendor cloud<br/>(API key)"]
  api -- read --> media
  api -- MSE websocket --> go2rtc
  browser["Browser"] --> caddy
  caddy -- /api --> api
  caddy -- everything else --> web
```

## Services

| Service | Role | Scales by |
|---|---|---|
| **detector** | One thread per enabled camera: read frames, detect pets and people, apply zone rules, optionally ask a vision model, listen for crying on a separate connection that only carries sound, store the event, write a snapshot, a clip and an annotated preview of every analysed frame, and send its boxes to open dashboards, which draw them over the live video. It follows every zone from frame to frame with optical flow, checks its place a few times a second against what the zone looked like when it was drawn (`follow.py`), and stores the new place once it comes to rest. Reloads cameras and zones when `config_revision` changes. | Cameras per process are limited by CPU/GPU; run more detector processes per camera group if needed. |
| **api** | Login, cameras, zones, events, alert channels, stats. Runs migrations on start. The notifier delivers alerts from the events table. Proxies go2rtc's player behind the session check. | Stateless; replicas are safe because the notifier claims rows with `FOR UPDATE SKIP LOCKED`. |
| **web** | Next.js dashboard: overview, AI view, live video, automatic and hand-drawn zones, event timeline with clips, settings. | Stateless. |
| **go2rtc** | Holds the single connection to each camera (Tapo allows only a few) and restreams it to the detector and to browsers. RTSP and RTMP pass through; HTTP MJPEG (phone apps) and phone-browser cameras are transcoded to H.264. Sound is fetched only while someone asks for it. | - |
| **PostgreSQL** | System of record and work queue. | - |
| **Caddy** | One origin for the browser so cookies and websockets just work; add a domain to get automatic HTTPS. | - |

## Phone-browser cameras

The phone opens `/cameras/:id/phone`, captures with `getUserMedia` and sends JPEG frames over a websocket (`/api/push/:id`, session cookie required). The API keeps the newest frame in memory and serves it as multipart MJPEG on `/internal/push/:id.mjpeg`, a path Caddy never exposes. go2rtc pulls that and transcodes it to H.264, so the detector and the live view treat the phone like any other camera. Because the relay is in memory, phone cameras need a single API instance.

## Event lifecycle

1. The rule engine fires (`surface` zone, feet inside for 1 s, say). Cooldown per zone and subject stops repeats.
2. If a confirm model is set, it gets 3 recent crops and answers YES/NO. NO stores the event as `suppressed` (kept for audit, no alert). A failed check fails open: the alert still goes out.
3. The detector inserts the row (`pending`) and a trigger fires `NOTIFY events`.
4. The API's notifier wakes, locks due rows, sends to every enabled channel at or above the event's severity, and records each success in `deliveries`. A retry only re-sends to channels that failed, with backoff 5 s, 10 s, 20 s … up to `NOTIFY_MAX_ATTEMPTS`, then `failed` with the last error shown in the dashboard.
5. A few seconds later the detector attaches the clip (pre- and post-event frames, H.264 MP4).

## Observability

- **Logs:** JSON on stdout from every service (pino in the API, a JSON formatter in the detector). Camera passwords are redacted.
- **Metrics:** `detector:9100/metrics` (frames, inference time histogram, events by kind/status, last-frame time per camera) and `api:4000/metrics` (HTTP latency, notifications by channel/result, Node runtime). Point Prometheus at both.
- **Health:** `detector /healthz` is 503 when any camera has had no frame for 30 s; `api /readyz` checks the database. Docker health checks use them.

## Integration

Other systems authenticate with API keys and receive alerts as `home-guard.event.v1`, by signed webhook or the
server-sent event stream; see [events.md](events.md) and [openapi.yaml](openapi.yaml).

## Security

Threat model and open items: [security.md](security.md).

- Session cookie (HTTP-only, SameSite=Lax, JWT HS256, 7 days); set `COOKIE_SECURE=true` behind HTTPS. Login is rate-limited. API keys are stored as SHA-256 hashes.
- Every `/api` route, media file and live stream needs a session or an API key. Media paths are served from one root with traversal blocked.
- Camera passwords are never returned to the browser; channel tokens are shown as `***`.
- Only Caddy publishes a port. go2rtc, PostgreSQL and the services' metrics stay on the internal network.
- Camera sources (RTSP URLs with passwords) are encrypted at rest with AES-256-GCM. The key (`SECRETS_KEY`) lives only in the environment of the API and detector, never in the database or the repo. Rows written before encryption are encrypted on API start-up and every minute after. The `enc:v1:` prefix leaves room to rotate keys later.
