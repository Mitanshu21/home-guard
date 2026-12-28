# home-guard

**Live pet and baby safety monitoring for home cameras.** home-guard watches your camera feeds, understands where your sofa, table and stairs are, and pushes an alert with a snapshot to your phone the moment a pet or a toddler starts chewing furniture, climbs onto a table or chair, or goes somewhere dangerous.

> **A baby alert is a helper, not a replacement for supervision.** It can miss things (see [Limits](#limits)). Never leave a baby unattended because this is running.

<table>
<tr>
<td width="44%"><img src="docs/demo/pexels-cat-chair.gif" alt="A cat on a chair seat raises a climbing alert, then jumps to the floor"></td>
<td><img src="docs/demo/pexels-child-stairs.gif" alt="A young child climbing stairs raises a danger alert"></td>
</tr>
<tr>
<td><sub><b>Climbing:</b> the alert fires once the cat has stood on the chair seat for 1 s. Nothing fires while it walks on the floor.</sub></td>
<td><sub><b>Danger zone:</b> the alert fires at 6.2 s, near the top of the stairs. Most likely the child was too big in the frame to count as a baby before that, the kind of miss the <a href="#accuracy-test">accuracy test</a> found.</sub></td>
</tr>
</table>

<sub>Real output of `homeguard-detector replay` with YOLO26n on two free Pexels videos, shortened and shrunk: <a href="https://www.pexels.com/video/a-ginger-cat-jumping-up-and-down-a-chair-6853903/">ginger cat on a chair</a> and <a href="https://www.pexels.com/video/a-kid-running-upstairs-4555394/">kid running upstairs</a>, both under the <a href="https://www.pexels.com/license/">Pexels licence</a>. Zones are the ones in <a href="eval/clips.json">eval/clips.json</a>. Measured on 11 such clips: climbing alerts were right 4 times out of 5 and caught 5 of 6 real climbs; danger alerts were right 1 of 1 and caught 1 of 2. That sample is small; details in <a href="#accuracy-test">Accuracy test</a>.</sub>

## What it detects

| | Climbing | Chewing and damage | Danger zones |
|---|---|---|---|
| **Risk** | Pets or toddlers on tables, chairs, counters | Pets chewing or scratching sofas, beds, chairs | Stairs, stove, balcony door, open window |
| **How it decides** | The subject's feet are inside a "surface" strip on top of a table or chair for 1 s | The subject overlaps a "furniture" zone **and** keeps moving for 3 s, so a sleeping dog is ignored | The subject's feet enter the zone for 0.5 s |
| **Zones** | Found automatically on chairs and tables | Found automatically on sofas and beds | Stairs and stoves found automatically (less reliable); draw a balcony door or window yourself |
| **Alert** | Critical, urgent push | Warning (critical for babies) | Critical, urgent push |

Works with Tapo and other RTSP cameras, and with old Android phones and iPhones, through a free IP camera app or just the phone's browser. Every alert carries an annotated snapshot. The dashboard keeps the event with an 8-second clip, the model's reasoning (if a confirm model is on) and delivery status. All timings are per-zone settings; the defaults above are my starting values, not measured on a real home.

### All three alerts on a synthetic clip

No free clip of a pet chewing furniture turned up, so chewing is shown on a drawn room:

![Detection demo](docs/demo/detection-demo.gif)

<sub>Real output of home-guard's detector (`homeguard-detector replay`) on a **synthetic clip**: a public-domain dog photo ([darknet `data/dog.jpg`](https://github.com/pjreddie/darknet/blob/master/data/dog.jpg), YOLO licence: "Darknet is public domain") moved over a drawn room. Boxes, zones, confidence and alert banners are drawn by the same code that annotates live cameras.</sub>

## Dashboard

| Overview | Camera: AI view and zone editor |
|---|---|
| ![Overview](docs/demo/overview.png) | ![Camera](docs/demo/camera.png) |
| **Event timeline** | **Event detail with clip** |
| ![Events](docs/demo/events.png) | ![Event detail](docs/demo/event-detail.png) |

<sub>Screenshots of the real dashboard running the bundled demo camera (`docker compose --profile demo up`), which plays the synthetic clip above. Settings page: [docs/demo/settings.png](docs/demo/settings.png).</sub>

## How it works

```
Tapo ──RTSP──▶ go2rtc ──restream──▶ detector (YOLO26n → zones → rules → optional vision check)
                  │                        │ events + snapshots + clips
                  │                        ▼
 browser ◀── Caddy ◀── web (Next.js)   PostgreSQL ──NOTIFY──▶ api (Fastify) ──▶ ntfy / Telegram / webhook
                  └──── /api ──────────────────────────────────┘ (auth, REST, live-video proxy)
```

- **detector** (Python): one worker per camera, a shared YOLO26n or RF-DETR model, pluggable confirm model, PostgreSQL-driven config with hot reload, H.264 clips, Prometheus metrics, `/healthz`.
- **api** (TypeScript, Fastify): session login, cameras, zones, events, channels, stats; transactional outbox for alerts with per-channel idempotency and exponential backoff; authenticated proxy to go2rtc for live video.
- **web** (Next.js, Tailwind): overview, AI view, live video, automatic zones with keep/off and a click-to-draw editor, event timeline with clips, alert channel settings.
- **go2rtc** keeps one connection per camera (Tapo allows only a few) and serves the browser player.

Details: [architecture](docs/architecture.md) and decision records ([two-stage detection](docs/adr/0001-two-stage-detection.md), [PostgreSQL outbox](docs/adr/0002-postgres-outbox.md), [go2rtc](docs/adr/0003-go2rtc-live-view.md)).

## Quick start (Docker)

Needs Docker with Compose v2.

```bash
git clone https://github.com/Mitanshu21/home-guard.git && cd home-guard
cp .env.example .env          # then change every change-me value
docker compose --profile demo up -d --build
```

Open http://localhost:8080 and sign in with `ADMIN_EMAIL` / `ADMIN_PASSWORD` from `.env`. The demo profile adds a camera that plays `samples/demo-room.mp4`; alerts start within a minute. Drop `--profile demo` once you add your own cameras.

## Add your Tapo camera

1. **In the Tapo app** (your step): camera → Settings → Advanced Settings → Camera Account → create a username and password. Note the camera's IP (Settings → Device Info).
2. **In home-guard → Settings → Cameras:** add `rtsp://USER:PASS@IP:554/stream2` (`stream2` is the low-res feed, enough for detection; `stream1` is full resolution).
3. **Open the camera.** Within a few seconds of the first picture, the detector finds the sofas, beds, chairs and tables it can see, plus stairs and stoves, and adds them as zones marked *auto*. **Keep** the ones you want so later scans leave them alone, switch off the wrong ones, and draw anything it missed, such as a balcony door. **Find zones again** after moving the camera; it also re-scans every 24 hours.
4. **Settings → Alert channels:** add [ntfy](https://ntfy.sh) (free, no account: install the app, subscribe to a long random topic and enter the same topic), Telegram (bot token from @BotFather plus your chat id) or a webhook. Press **Send test**.

Anyone who knows an ntfy topic can read it, so treat the topic like a password, or self-host ntfy and set its server URL. ntfy.sh keeps attachments for about 3 hours.

## Use an old phone as a camera

Any phone that can stay plugged in works. Pick one of two ways.

**With a free IP camera app (best for always-on).** The app turns the phone into a normal network camera; home-guard reads it like a Tapo.

| Phone | App | Address to add in Settings → Cameras |
|---|---|---|
| Android | IP Webcam (free) | `http://PHONE-IP:8080/video` (MJPEG) |
| iPhone / iPad | IP Camera Lite (free, with ads and a watermark; iOS 15+) | the RTSP address the app shows |

Any address that serves RTSP, RTMP or HTTP MJPEG works the same way: HTTP sources are converted to H.264 by go2rtc so live view plays in the browser. Give the phone a fixed IP in your router so the address doesn't change.

**With just the phone's browser (no app).** Settings → Cameras → *A phone's browser* → name it → Add. Open that camera's page on the phone, tap **Use this device**, then **Start camera**. The page sends 640-pixel JPEG frames 5 times a second over the same login session and keeps the screen awake.

Browsers share the camera only over HTTPS, so serve home-guard over HTTPS on your network first:

1. In `.env`, set `SITE_ADDRESS=https://192.168.1.20` (your computer's LAN IP), `COOKIE_SECURE=true` and `PUBLIC_URL=https://192.168.1.20`, then `docker compose up -d`. Caddy creates a local certificate for that address.
2. Copy Caddy's root certificate to the phone and trust it: `docker compose cp caddy:/data/caddy/pki/authorities/local/root.crt ./home-guard-root.crt`. iPhone: open the file, install the profile, then turn it on in Settings → General → About → Certificate Trust Settings. Android: Settings → Security → Install a certificate → CA certificate.
3. Open `https://192.168.1.20` on the phone and sign in.

A browser tab stops the camera when the phone locks or you switch apps, so for a camera that runs for days, use an app. Browser frames pass through the API's memory, so run one API instance.

## Run the detector natively on a Mac (GPU)

Docker on macOS cannot use the Apple GPU. For `mps`, keep everything else in Docker and run the detector on the Mac:

```bash
docker compose up -d                      # without the detector: docker compose stop detector
cd detector && python3 -m venv .venv && source .venv/bin/activate
pip install -e ".[claude]"
DATABASE_URL=postgres://homeguard:<POSTGRES_PASSWORD>@localhost:5432/homeguard \
MEDIA_DIR=<path to the media volume> DETECTOR_DEVICE=mps DETECTOR_GO2RTC_RTSP=rtsp://localhost:8554 \
homeguard-detector serve
```

For this, publish `postgres` 5432 and `go2rtc` 8554 in a `docker-compose.override.yml` and bind the `media` volume to a host folder. Not tested on a Mac yet.

## Configuration

All settings are environment variables, validated at start-up (zod in the API, pydantic in the detector).

| Variable | Default | What it does |
|---|---|---|
| `POSTGRES_PASSWORD`, `JWT_SECRET`, `ADMIN_EMAIL`, `ADMIN_PASSWORD` | required | Database password, session signing key (32+ chars), first admin account |
| `SECRETS_KEY` | required | 32 random bytes, base64 (`openssl rand -base64 32`). Encrypts camera URLs (which hold passwords) in the database. Back it up: without it, cameras must be added again |
| `HTTP_PORT`, `HTTPS_PORT` | 8080, 443 | Ports Caddy publishes |
| `SITE_ADDRESS` | `:80` | Set to `https://<LAN IP>` to serve HTTPS on your network (needed for phone-browser cameras) |
| `PUBLIC_URL` | - | Base URL used for "open event" links in alerts |
| `COOKIE_SECURE` | false | Set `true` when served over HTTPS |
| `DETECTOR_DETECTOR` | yolo | `yolo` (YOLO26n) or `rfdetr`. See [Choosing a detector](#choosing-a-detector) |
| `DETECTOR_RFDETR_SIZE` | nano | `nano`, `small`, `medium` or `large`, the RF-DETR sizes under Apache 2.0 |
| `DETECTOR_AUTO_ZONES` | true | Find zones on a camera that has none, and re-scan every `DETECTOR_RESCAN_HOURS` (24) |
| `DETECTOR_AUTO_DANGER` | true | Also look for stairs and stoves with Grounding DINO (downloads about 700 MB from Hugging Face on the first scan) |
| `DETECTOR_DEVICE` | cpu | `cpu`, `mps` (Apple Silicon, native only) or `cuda` |
| `DETECTOR_CONFIRM_PROVIDER` | none | `none`, `ollama` or `claude` |
| `DETECTOR_CONFIRM_MODEL` | - | Ollama: `moondream` (default) or `qwen3-vl`. Claude: `claude-haiku-5-5` (default) or `claude-opus-5-6` |
| `DETECTOR_BABY_MAX_HEIGHT` | 0.45 | A person box shorter than this fraction of the frame counts as a baby |
| `ANTHROPIC_API_KEY` | - | Only for the Claude confirm model |

Per-zone settings (subjects, wait time, overlap, motion threshold, cooldown) live in the database and are edited in the dashboard or the API.

### Choosing a detector

| Detector | Licence | Speed on a CPU (measured) | Alerts on the test set |
|---|---|---|---|
| YOLO26n (default) | AGPL-3.0 | 27 ms per frame | same as the others |
| RF-DETR Nano | Apache 2.0 | 148 ms per frame | same |
| RF-DETR Small | Apache 2.0 | 260 ms per frame | same |

YOLO26n stays the default: on the [accuracy test](#accuracy-test) all three raised exactly the same alerts, and YOLO26n was 5 to 10 times faster. Pick RF-DETR when the licence matters. Ultralytics YOLO is AGPL-3.0, so a closed commercial product that ships it or runs it as a service needs an Ultralytics Enterprise licence; RF-DETR Nano to Large are Apache 2.0 (the larger sizes are under a different licence and aren't offered here). For a closed product, also remove `ultralytics` from `detector/pyproject.toml` and the Dockerfile, since switching the setting alone still ships it. RF-DETR downloads its weights from Roboflow on first start.

Automatic zones follow the same choice: YOLO26m-seg (AGPL-3.0) with `yolo`, RF-DETR Seg (Apache 2.0) with `rfdetr`. Stairs and stoves come from [Grounding DINO](https://huggingface.co/IDEA-Research/grounding-dino-tiny) through Hugging Face transformers, both Apache 2.0.

### Confirm models

| Provider | Footage leaves home? | Setup |
|---|---|---|
| `none` | no | - |
| `ollama` | no | `brew install ollama && ollama pull moondream`; the detector container reaches it at `host.docker.internal:11434` |
| `claude` | yes, 3 cropped frames per candidate | set `ANTHROPIC_API_KEY` (or `ant auth login` when running natively; ant CLI: https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart) |

Haiku 5.5 is the default because the check is a short yes or no on a few frames that runs on every alert, so speed and cost matter more than depth: it is $0.10 / $0.50 per million tokens against $4 / $20 for Opus 5.6. Its accuracy on this check has not been measured yet. Opus 5.6 needs your Anthropic organisation on 30-day data retention; under zero data retention use `claude-opus-5-5`. To add another detector or confirm model, register one function or class in `detector/homeguard/detection.py` or `confirm.py`.

## API

Full spec: [docs/openapi.yaml](docs/openapi.yaml) (OpenAPI 3.1, validated in CI, and a test fails if a route is missing from it). All routes under `/api` need a session cookie from `POST /api/auth/login` or an API key.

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

Machine clients use an API key (`Authorization: Bearer hg_…`, Settings → API keys). Alerts reach other systems as a versioned `home-guard.event.v1` JSON object, by signed webhook ([Standard Webhooks](https://www.standardwebhooks.com)) or the live stream `GET /api/events/stream` (server-sent events). Schema, signature check and retry rules: [docs/events.md](docs/events.md).

## Development

```bash
# detector
cd detector && pip install -e ".[dev,claude]" && ruff check . && mypy homeguard && pytest
# api (needs PostgreSQL; set TEST_DATABASE_URL)
cd api && npm ci && npm run typecheck && npm test
# web
cd web && npm ci && npm run dev        # proxies /api to localhost:4000
# lint and format TypeScript
npx @biomejs/biome ci api web
# offline replay of any clip with your zones
homeguard-detector replay clip.mp4 --zones zones.json --out annotated.mp4
```

CI (GitHub Actions) runs Biome, ruff, mypy, pytest, the API tests against PostgreSQL, type checks, the Next.js build and the Docker image builds on every push and pull request.

## Accuracy test

`homeguard-detector eval` runs the real pipeline on labelled clips and reports, per alert type, precision (the share of alerts that were right) and recall (the share of real events that raised an alert). The clips are [free Pexels videos](https://www.pexels.com/license/); [`eval/clips.json`](eval/clips.json) lists each one's source page, licence, zones, the labelled spans and why three were left out. Clips are downloaded at test time, never committed. Run it from the Actions tab (workflow "eval"); results land on the `eval-results` branch. Locally: `python eval/fetch.py`, then `homeguard-detector eval eval/clips.json --clips eval/.cache --detectors yolo,rfdetr:nano`.

Real results, Dec 27, 2026, GitHub's standard Linux runner, CPU only, 11 labelled clips at 5 fps, YOLO26n. RF-DETR Nano gave the same alerts with hand-drawn zones and one false climbing alert fewer with automatic zones.

| Alert | Hand-drawn zones: precision | recall | Automatic zones: precision | recall |
|---|---|---|---|---|
| Climbing | 80% (4 of 5) | 83% (5 of 6) | 67% (2 of 3) | 50% (3 of 6) |
| Danger zone | 100% (1 of 1) | 50% (1 of 2) | 100% (1 of 1) | 50% (1 of 2) |
| Chewing | 0% (0 of 2) | not measured | 0% (0 of 1) | not measured |

Climbing has 6 labelled spans in 6 clips, danger 2; no clip shows real chewing, 3 show dogs resting on furniture. With automatic zones, alerts count as right when their type matches the labelled span.

What the misses and false alarms were:
- **Both setups:** a toddler on stairs and a baby on a climbing ramp, filmed close up, were missed. Most likely they fill more than 45% of the frame height, so the size rule reads them as adults (not checked box by box). A camera mounted high, as in a home, keeps babies small.
- **Hand-drawn zones only:** one climbing false alarm on a sofa where children sit, most likely a seated child counted as a baby.
- **Automatic zones only:** two cats on tables were missed because the scan didn't recognise the tables in close, film-style shots, and a dog lying on an armchair counted as climbing on a chair.
- **Chewing:** every false alarm is a dog resting on a couch or sofa while its head, a hand or the camera moved. The motion check can't tell chewing from other movement; this is what the confirm model is for.
- **Stairs:** the first automatic run labelled chairs and sofas as stairs in 6 clips. I then dropped any stairs find that overlaps furniture and raised the threshold. That removed all but one false stairs zone (on an outdoor table, where no alert fired), but it also lost the real stairs in one of the two stairs clips. These changes were tuned on these same clips, so the automatic numbers are likely better than on new footage.

This sample is far too small for firm numbers: one clip more or less moves a figure by 12 to 50 points. The clips are stock footage framed like films, not like a wall camera, and none shows real chewing, because no freely licensed clip of a pet chewing furniture turned up. The test measures the whole rule pipeline more than the detector, so it can't yet separate the detectors.

## What was tested

Real, measured in a Linux cloud machine (Intel Xeon 2.3 GHz, 4 threads, CPU only) on Dec 27, 2026:

| Test | Result |
|---|---|
| Detector unit tests (rules, zones, motion gate, cooldown, grace, per-zone settings, subject mapping, RF-DETR output mapping, automatic zone shapes and naming, eval scoring, overlay, H.264 clip round trip, decrypting what the API encrypted) | 24 pass; ruff and mypy clean |
| API tests against real PostgreSQL 16 (auth, camera URLs encrypted at rest and masked, tamper and wrong-key rejection, encrypting old plain-text rows, zone validation, config revision, cursor paging, media auth and path traversal, stats, channel secrets, notifier delivery, retry only the failed channel, backoff, give-up, recovery, severity routing, LISTEN/NOTIFY wake-up, phone frame relay and its sign-in checks, camera status, refusing a phone app's web page as the address, automatic zones kept apart from the user's, re-scan requests, partial updates that keep other settings) | 25 pass; type check clean |
| Dashboard | Next.js production build passes; screenshots above from the running stack |
| Full stack in Docker Compose (PostgreSQL, go2rtc, API, web, Caddy) with the detector running natively against it, demo camera through go2rtc | Climbing, danger and chewing alerts all fired; alerts with JPEG snapshots reached a local stand-in ntfy server as urgent pushes with a link; clips attached; media and live video refused without login |
| Live video through the authenticated proxy | go2rtc's MSE stream delivered 131 KB of video in 6 s over the websocket |
| Replay of the 17 s demo clip | Climbing alert at 3.6 s (the dog lands on the table at 2.6 s; wait 1 s), danger alert at 7.2 s, chewing alert at 13.2 s; no alert while the dog only walks past |
| YOLO26n speed at 640×360 | 19.6 ms per frame on that CPU |
| RF-DETR Nano and Small | Ran only on GitHub's runner, where Roboflow's weight download works (blocked on the test machine): see [Accuracy test](#accuracy-test) |
| Phone-browser camera path, with a script standing in for the phone (it sends the demo clip as JPEG frames over the same websocket and session cookie) | Frames reached go2rtc as H.264, the detector raised chewing, climbing and danger events with clips, live video played through the proxy; sign-in required to publish |
| Automatic zones, run natively against PostgreSQL with a looping clip of a cat on a chair | The detector scanned the first frame, added a chair climbing strip marked auto, restarted the camera with it and recorded a climbing event; a second scan replaced only enabled auto zones and kept a zone the user kept and one they switched off |
| Camera address types | RTSP and RTMP pass through; HTTP (MJPEG), files and phone-browser cameras are converted to H.264 (unit tests) |

The first GitHub Actions run passed every job, including all three Docker image builds.

Not tested: a real phone (the browser page's camera access, HTTPS certificate trust and screen wake lock, and the IP Webcam and IP Camera Lite apps), running the detector as a container (its image builds in CI, but the test machine's network blocked the Debian package mirror, so the detector ran natively against the Docker stack), a real Tapo camera, a Mac or `mps`, night or infrared footage, real babies or cats, real ntfy or Telegram delivery, real Claude or Ollama answers (so Haiku 5.5's accuracy on the check is unknown), more than one camera at once, and live video playback in a desktop browser (the headless browser used for screenshots has no H.264).

## Limits

- **Latency:** an alert waits for the zone's dwell time (0.5-3 s by default), up to one analysed frame (0.2 s at 5 fps), the optional model check and push delivery. The last two weren't measured.
- **Missed events:** dark rooms and infrared, subjects hidden behind furniture or far from the camera, babies lying down or crawling (often not detected as a person), motion below the threshold.
- **False alarms:** a flat image can't tell "on the table" from "behind the table", and a sitting adult can look baby-sized. Careful zones, a camera mounted high and a confirm model reduce both.
- **Baby detection is a size rule**, not a baby detector. Tune `DETECTOR_BABY_MAX_HEIGHT` by watching the AI view.

## Project layout

```
detector/   Python service: camera workers, YOLO, rules, clips, metrics (homeguard/)
api/        Fastify API: routes, auth, notifier, go2rtc sync (src/), tests (test/)
web/        Next.js dashboard (app/, components/)
db/         SQL migrations and the demo seed
deploy/     Caddyfile, go2rtc.yaml
docs/       architecture, ADRs, demo media
samples/    synthetic demo clip
```
