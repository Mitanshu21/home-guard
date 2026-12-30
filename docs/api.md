# API

Full spec: [docs/openapi.yaml](openapi.yaml) (OpenAPI 3.1, validated in CI, and a test fails if a route is missing from it). All routes under `/api` need a session cookie from `POST /api/auth/login` or an API key.

| Method | Route | |
|---|---|---|
| `GET POST` | `/api/cameras` | List (passwords masked) and add cameras |
| `PATCH DELETE` | `/api/cameras/:id` | Edit, pause, delete |
| `GET POST` | `/api/cameras/:id/zones` | List and add zones |
| `PATCH DELETE` | `/api/zones/:id` | Edit and delete zones |
| `GET` | `/api/events?camera&kind&status&before&limit` | Cursor-paginated events |
| `GET` | `/api/events/stream` | Live alerts as server-sent events |
| `GET POST DELETE` | `/api/keys`, `/api/keys/:id` | API keys (from a signed-in session only) |
| `POST` | `/api/events/:id/ack` | Acknowledge |
| `GET` | `/api/stats` | Last-24-hour counters |
| `GET POST PATCH DELETE` | `/api/channels`, `/api/channels/:id` | Alert channels (secrets masked) |
| `POST` | `/api/channels/:id/test` | Send a test alert |
| `GET` | `/api/media/*`, `/api/live/*` | Snapshots, clips, previews; go2rtc player |

Machine clients use an API key (`Authorization: Bearer hg_…`, Settings → API keys). Alerts reach other systems as a versioned `home-guard.event.v1` JSON object, by signed webhook ([Standard Webhooks](https://www.standardwebhooks.com)) or the live stream `GET /api/events/stream` (server-sent events). Schema, signature check and retry rules: [docs/events.md](events.md).
