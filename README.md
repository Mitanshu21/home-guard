# home-guard

**Behaviour alerts for home cameras: a pet or toddler climbing furniture, chewing it, or entering a danger zone, detected on the device and delivered as signed events.** Generic person and pet detection floods people with notifications. home-guard watches *zones* (the sofa, the table top, the stairs) and alerts only when a subject does something there for long enough, with a snapshot and a clip.

Built for teams that make cameras, NVRs or monitoring services and want this as a feature:

| | |
|---|---|
| **Licence** | home-guard is AGPL-3.0, with a [commercial licence](#licence) for closed products. The models and runtime it ships are Apache-2.0 / MIT (D-FINE or YOLOX on ONNX Runtime); no third-party AGPL code in the default build. Every component: [THIRD_PARTY.md](THIRD_PARTY.md) |
| **Runs on** | x86-64 and ARM64, natively or in the Docker image (both tested in CI). ONNX Runtime also picks up TensorRT, CUDA, OpenVINO or Core ML when installed (not tested here) |
| **Speed** | 4 to 30 ms per frame on a 4-core x86 server CPU, 13 to 61 ms on a 4-core ARM one; 3 to 48 cameras at 5 fps per detector process. [Details](#speed) |
| **Accuracy** | On 19 labelled stock clips with hand-drawn zones: climbing alerts 78% precision, 73% recall (11 events); danger zones 1 of 2 caught; chewing not yet usable (every chewing alert was false). Small sample, film-style footage: [Accuracy test](#accuracy-test) |
| **Cameras in** | RTSP, RTMP, HTTP MJPEG (old phones with an IP camera app), a phone's browser; one connection per camera through go2rtc |
| **Events out** | Versioned JSON event by [signed webhook](docs/events.md) (Standard Webhooks) or server-sent event stream; REST API with API keys and an [OpenAPI 3.1 spec](docs/openapi.yaml); ntfy and Telegram for consumers |
| **Privacy** | Video stays on the box. Optional face blur before anything is stored or sent. Camera passwords encrypted at rest. [Threat model](docs/security.md) |
| **Operations** | Docker Compose, PostgreSQL outbox with retries, Prometheus metrics, JSON logs, health checks; CI runs tests, image builds, the whole stack, and secret and dependency scans |

**Not there yet:** accuracy is measured on 19 stock clips, not on footage from real wall-mounted cameras, and no clip shows real chewing. "Baby" is a size rule on the person class, not a trained baby detector. There is one account with no roles, no ONVIF discovery and no on-camera (SoC) build. A labelled set from real installs, and fine-tuning on it, is the next step that matters most.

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

<sub>Real output of `homeguard-detector replay` with the default detector (D-FINE-N) on two free Pexels videos, shortened and shrunk: <a href="https://www.pexels.com/video/a-ginger-cat-jumping-up-and-down-a-chair-6853903/">ginger cat on a chair</a> and <a href="https://www.pexels.com/video/a-kid-running-upstairs-4555394/">kid running upstairs</a>, both under the <a href="https://www.pexels.com/license/">Pexels licence</a>. Zones are the ones in <a href="eval/clips.json">eval/clips.json</a>. Measured on 19 such clips: climbing alerts were right 7 times out of 9 and caught 8 of 11 real climbs; danger alerts caught 1 of 2. That sample is small; details in <a href="#accuracy-test">Accuracy test</a>.</sub>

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
Tapo ──RTSP──▶ go2rtc ──restream──▶ detector (ONNX detector → zones → rules → optional vision check)
                  │                        │ events + snapshots + clips
                  │                        ▼
 browser ◀── Caddy ◀── web (Next.js)   PostgreSQL ──NOTIFY──▶ api (Fastify) ──▶ ntfy / Telegram / signed webhook / SSE
                  └──── /api ──────────────────────────────────┘ (auth, REST, live-video proxy)
```

- **detector** (Python): one worker per camera, a shared ONNX model (YOLOX or D-FINE, Apache 2.0) or optionally YOLO26n or RF-DETR, pluggable confirm model, PostgreSQL-driven config with hot reload, H.264 clips, Prometheus metrics, `/healthz`.
- **api** (TypeScript, Fastify): session login, cameras, zones, events, channels, stats; transactional outbox for alerts with per-channel idempotency and exponential backoff; authenticated proxy to go2rtc for live video.
- **web** (Next.js, Tailwind): overview, AI view, live video, automatic zones with keep/off and a click-to-draw editor, event timeline with clips, alert channel settings.
- **go2rtc** keeps one connection per camera (Tapo allows only a few) and serves the browser player.

Details: [architecture](docs/architecture.md) and decision records ([two-stage detection](docs/adr/0001-two-stage-detection.md), [PostgreSQL outbox](docs/adr/0002-postgres-outbox.md), [go2rtc](docs/adr/0003-go2rtc-live-view.md), [ONNX detector](docs/adr/0004-permissive-onnx-detector.md)). Integration: [event schema](docs/events.md), [OpenAPI](docs/openapi.yaml). Security: [threat model](docs/security.md), [licences](THIRD_PARTY.md).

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
3. **Open the camera.** Within a few seconds of the first picture, the detector finds the sofas, beds, chairs and tables it can see, plus stairs and stoves, and adds them as zones marked *auto*. **Keep** the ones you want so later scans leave them alone, switch off the wrong ones, and draw anything it missed, such as a balcony door. Zones follow their things live: when the camera moves or the furniture does, the zone moves along in the AI view, and alerts use its new place. A zone that can't be found is hidden from the AI view, raises no alerts, and comes back when its spot is recognised again. **Find zones again** looks for new furniture; it also re-scans every 24 hours.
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

Docker on macOS cannot use the Apple GPU or Neural Engine. This script keeps everything else in Docker and runs the detector on the Mac through ONNX Runtime's Core ML provider:

```bash
./deploy/detector-mac.sh
```

It needs a filled-in `.env` and Python 3.11 or newer, stops the Docker detector if it runs, and publishes PostgreSQL (5433) and go2rtc (8554) to this Mac only ([docker-compose.mac.yml](docker-compose.mac.yml)). Snapshots and clips go to `data/media`; earlier ones stay in the Docker volume. Ctrl+C stops the detector and leaves the rest running. To go back to Docker: `docker compose up -d`.

Measured on an M5 Pro on Dec 30, 2026, 1080p frames, median ms per frame. "Flat out" is `homeguard-detector bench`; "one camera" sends 10 frames a second, where the GPU slows down between frames, so Core ML mostly saves CPU there rather than time.

| | D-FINE-N | D-FINE-S |
|---|---|---|
| In Docker (6 cores), flat out | 31 | 85 |
| Native CPU, flat out | 20 | 43 |
| Core ML, flat out | 11 | 15 |
| Native CPU, one camera | 28 ms, 129% of a core | 43 ms, 191% of a core |
| Core ML, one camera | 34 ms, 33% of a core | 43 ms, 35% of a core |

### Chewing and climbing without zones

On a Mac with Apple silicon the script also turns on a local vision model (Qwen3.5 9B through MLX, a 6 GB download the first time). While a pet or child is in view and moving, it gets a close-up about once a second and is asked what the pet is biting or what the child is climbing. For a pet, a second question checks that the thing is really in its mouth. Two yes answers within six seconds raise an alert that names the thing, such as "Pet chewing or damaging the shoe" or "Baby climbing on the railing". No zone is needed and no picture leaves the Mac. `DETECTOR_PET_TOYS` lists what a pet may chew. While the model answers, it replaces the furniture zones' own chewing rule, which can't tell chewing from fidgeting.

It needs about 7 GB of memory while running. For a Mac with 16 GB, set `DETECTOR_WATCH_MODEL=mlx-community/Qwen3.5-4B-MLX-4bit` (4 GB); `DETECTOR_WATCH_NATIVE=none` turns it off. Without a Mac, `DETECTOR_WATCH=ollama` asks a model served by [Ollama](https://ollama.com); that route is not measured.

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
| `DETECTOR_DETECTOR` | onnx | `onnx` (ONNX Runtime, Apache/MIT), `yolo` (Ultralytics, AGPL-3.0) or `rfdetr`. See [Choosing a detector](#choosing-a-detector) |
| `DETECTOR_ONNX_MODEL` | dfine-n | `yolox-nano`, `yolox-tiny`, `yolox-s`, `dfine-n`, `dfine-s`, or a path to your own YOLOX- or D-FINE-format `.onnx` |
| `DETECTOR_EXTRAS` | claude | Python extras baked into the detector image: add `yolo`, `rfdetr` or `autozones` (stairs and stoves) to install PyTorch and those options |
| `DETECTOR_RFDETR_SIZE` | nano | `nano`, `small`, `medium` or `large`, the RF-DETR sizes under Apache 2.0 |
| `DETECTOR_AUTO_ZONES` | true | Find zones on a camera that has none, and re-scan every `DETECTOR_RESCAN_HOURS` (24) |
| `DETECTOR_MAX_FPS` | 10 | Frames analysed per second at most, whatever the camera is set to. The AI view stays as smooth as the camera |
| `DETECTOR_FOLLOW_VIEW` | true | Keep zones on their things while the camera or the things move. `false`: zones stay where they were drawn in the picture |
| `DETECTOR_AUTO_DANGER` | true | Also look for stairs and stoves with Grounding DINO; needs the `autozones` extra and downloads about 700 MB from Hugging Face on the first scan. Skipped with a warning without it |
| `DETECTOR_DEVICE` | cpu | ONNX: `cpu`, `cuda`, `tensorrt`, `openvino`, `coreml`; empty picks the fastest installed. PyTorch options: `cpu`, `cuda`, `mps` |
| `DETECTOR_BLUR_FACES` | false | Pixelate faces before anything is stored, shown or sent ([security](docs/security.md)) |
| `DETECTOR_CHILD_CHECK` | true | Tell children from adults, legs and shoes by their looks, with SigLIP 2. `false`: use the size rule below |
| `DETECTOR_WATCH` | none | `ollama` or `mlx`: spot chewing and climbing anywhere, without zones. [deploy/detector-mac.sh](deploy/detector-mac.sh) sets `mlx` |
| `DETECTOR_WATCH_MODEL` | - | mlx: `mlx-community/Qwen3.5-9B-MLX-4bit` (default). Ollama: `qwen3-vl` (default) |
| `DETECTOR_WATCH_NATIVE` | mlx | Only for `deploy/detector-mac.sh`: `none` leaves the vision model out |
| `DETECTOR_PET_TOYS` | ball, toy, bone, treat, food, bowl, stick, leash | Things a pet may have in its mouth without an alert, separated by commas |
| `DETECTOR_CONFIRM_PROVIDER` | none | `none`, `ollama`, `claude` or `mlx` (Mac only) |
| `DETECTOR_CONFIRM_MODEL` | - | Ollama: `moondream` (default) or `qwen3-vl`. Claude: `claude-haiku-5-5` (default) or `claude-opus-5-6` |
| `DETECTOR_BABY_MAX_HEIGHT` | 0.45 | Only with `DETECTOR_CHILD_CHECK=false`: a person box shorter than this fraction of the frame counts as a baby |
| `ANTHROPIC_API_KEY` | - | Only for the Claude confirm model |

Per-zone settings (subjects, wait time, overlap, motion threshold, cooldown) live in the database and are edited in the dashboard or the API.

### Choosing a detector

All options detect the same COCO classes (people, cats, dogs, furniture); the zone rules are the same for each.

| Detector | Licence | COCO AP (published) | Climbs caught, 19-clip test | ms per frame, x86 / ARM |
|---|---|---|---|---|
| **D-FINE-N** (`dfine-n`, default) | Apache-2.0 | 42.8 | 8 of 11 | 30 / 61 |
| YOLOX-tiny (`yolox-tiny`) | Apache-2.0 | 32.8 | 7 of 11 | 15 / 44 |
| YOLOX-nano (`yolox-nano`) | Apache-2.0 | 25.8 | 7 of 11 | 4 / 13 |
| D-FINE-S (`dfine-s`) | Apache-2.0 | 48.5 | 8 of 11 | 72 / 170 |
| YOLO26n (`DETECTOR_DETECTOR=yolo`, opt-in) | **AGPL-3.0** | 40.9 | 8 of 11 | 15 / 68 |

D-FINE-N is the default because it caught as many real climbs as YOLO26n without the AGPL licence and is faster than it on ARM. The difference to YOLOX is one clip, so on a slow box YOLOX-nano is a fair trade: it is 8 times faster on x86 and serves about 48 cameras at 5 fps per 4-core process. Automatic zones use YOLOX-tiny for furniture whatever the live detector, because D-FINE found more false chairs and sofas in the test (`DETECTOR_AUTO_ZONES_ONNX_MODEL`).

Your own model: any YOLOX- or D-FINE-format `.onnx` file loads by path in `DETECTOR_ONNX_MODEL`, so a model fine-tuned on your footage drops in without code changes. D-FINE files come from [the export workflow](.github/workflows/export.yml); YOLOX from its GitHub release. Every download is checked against a pinned SHA-256, and the Docker image ships them pre-loaded.

Ultralytics YOLO (AGPL-3.0) and RF-DETR (Apache-2.0, weights from Roboflow) remain available as opt-in extras for comparison (`DETECTOR_EXTRAS=claude,yolo,rfdetr`); a closed product needs an Ultralytics Enterprise licence for the first. Stairs and stoves for automatic danger zones come from [Grounding DINO](https://huggingface.co/IDEA-Research/grounding-dino-tiny) (Apache-2.0) with the `autozones` extra.

### Speed

`homeguard-detector bench` on GitHub's standard 4-core runners, Dec 28, 2026, CPU only, 640×360 frames from the demo clip. Cameras per process counts how many 5 fps cameras one detector process keeps up with at its 95th-percentile latency. The [bench workflow](.github/workflows/bench.yml) reruns it on every detector change.

| Detector | x86 (AMD EPYC 9V45): ms median / p95 | cameras | ARM (Neoverse-V3): ms median / p95 | cameras |
|---|---|---|---|---|
| D-FINE-N | 29.6 / 30.1 | 6 | 60.7 / 63.9 | 3 |
| YOLOX-tiny | 14.8 / 14.9 | 13 | 44.5 / 47.4 | 4 |
| YOLOX-nano | 3.9 / 4.1 | 48 | 13.2 / 14.3 | 13 |
| D-FINE-S | 71.5 / 72.5 | 2 | 169.7 / 175.7 | 1 |
| YOLO26n (PyTorch) | 15.3 / 16.0 | 12 | 68.0 / 71.6 | 2 |

Inside the default Docker image the numbers match within a few percent; the image is 1.6 GB on x86 and 1.0 GB on ARM, most of it Debian's FFmpeg. Not measured yet: GPUs, Jetson, Raspberry Pi, Hailo or other NPUs, and more than one process per machine. ARM here is a server core; a Raspberry Pi 5 will be several times slower.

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

`homeguard-detector eval` runs the real pipeline on labelled clips and reports, per alert type, precision (the share of alerts that were right), recall (the share of real events that raised an alert) and false alarms per hour of footage. The clips are [free Pexels videos](https://www.pexels.com/license/); [`eval/clips.json`](eval/clips.json) lists each one's source page, zones, labelled spans, and why 14 candidates were left out. Clips are downloaded at test time, never committed. Run it from the Actions tab (workflow "eval"); results land on the `eval-results` branch. Locally: `python eval/fetch.py`, then `homeguard-detector eval eval/clips.json --clips eval/.cache --detectors onnx:dfine-n,onnx:yolox-tiny`.

Real results, Dec 28, 2026, GitHub's standard Linux runner, 19 labelled clips (4.8 minutes) at 5 fps, hand-drawn zones, D-FINE-N:

| Alert | Precision | Recall | Labelled events |
|---|---|---|---|
| Climbing (cats on tables, chairs, shelves, a piano; a baby on a ramp) | 78% (7 of 9) | 73% (8 of 11) | 11 in 9 clips |
| Danger zone (a toddler on stairs, twice) | 50% (1 of 2) | 50% (1 of 2) | 2 |
| Chewing | 0% (0 of 4) | not measured | none: no clip shows real chewing |

All alerts together: 7 false alarms in 4.8 minutes. Eight of the clips are negatives, mostly chosen because they tend to cause false alarms (pets resting on sofas, a kitten being stroked, babies on a bed, on the floor and beside a table), so this is a stress test, not a rate for a quiet living room. The other detectors are compared in [Choosing a detector](#choosing-a-detector); with hand-drawn zones they differ by at most one clip.

What the misses and false alarms were:
- **Chewing is the weak rule.** All four chewing alerts were pets lying on a sofa while their head, a hand or the camera moved. The rule is "overlaps furniture and moves for 3 s", and that can't tell chewing from fidgeting. A confirm model is the intended filter, and its accuracy isn't measured yet; a trained action model would be the real fix. No freely licensed clip of a pet chewing furniture turned up, so recall is unknown.
- **"Baby" was a size rule** when this table was measured. The child check has replaced it: scored again on Dec 30, 2026 with D-FINE-N and hand-drawn zones, climbing found went from 9 to 10 of 11, danger zone from 1 to 2 of 2, and false alarms from 8 to 7. In one clip the detector called a crouching toddler a pet.
- **Other climbing misses:** a cat on a bookshelf in a close shot whose feet leave the frame, and a cat leaving a piano top within the 1 s wait.
- **Other false alarms:** a baby crawling past a sofa read as climbing it, and D-FINE once called a cat on a table a person.

With **automatic zones** instead of drawn ones, the same clips give climbing precision 36% (4 of 11), recall 55% (6 of 11) and 16 false alarms. Most of the extra false alarms come from close shots where a sofa was found as a chair, so a pet resting on it read as climbing. Automatic zones are a starting point to review (each is marked *auto* with Keep and Off), not a replacement for checking them.

This is still a small sample: one clip more or less moves a figure by 10 to 50 points. The clips are stock footage framed like films, not like a wall camera. The next useful step is footage from real installs, labelled the same way.

## What was tested

Real, measured on Dec 27 and 28, 2026, in a Linux cloud machine (Intel Xeon 2.3 GHz, 4 threads, CPU only) and in GitHub Actions:

| Test | Result |
|---|---|
| Detector unit tests (rules, zones, motion gate, cooldown, grace, per-zone settings, subject mapping, RF-DETR output mapping, D-FINE and YOLOX finding the demo dog, model SHA-256 checks, execution-provider choice, face blur, benchmark, automatic zone shapes and naming, eval scoring, overlay, H.264 clip round trip, decrypting what the API encrypted) | 31 pass; ruff and mypy clean |
| API tests against real PostgreSQL 16 (auth, camera URLs encrypted at rest and masked, tamper and wrong-key rejection, encrypting old plain-text rows, zone validation, config revision, cursor paging, media auth and path traversal, stats, channel secrets, notifier delivery, retry only the failed channel, backoff, give-up, recovery, severity routing, LISTEN/NOTIFY wake-up, phone frame relay and its sign-in checks, camera status, refusing a phone app's web page as the address, automatic zones kept apart from the user's, re-scan requests, partial updates that keep other settings, API keys, the versioned event and its Standard Webhooks signature, the live event stream with replay, every route documented in the OpenAPI spec) | 29 pass; type check clean |
| Dashboard | Next.js production build passes; screenshots above from the running stack |
| Full stack in Docker Compose (PostgreSQL, go2rtc, API, web, Caddy) with the detector running natively against it, demo camera through go2rtc | Climbing, danger and chewing alerts all fired; alerts with JPEG snapshots reached a local stand-in ntfy server as urgent pushes with a link; clips attached; media and live video refused without login |
| Live video through the authenticated proxy | go2rtc's MSE stream delivered 131 KB of video in 6 s over the websocket |
| Replay of the 17 s demo clip | Climbing alert at 3.6 s (the dog lands on the table at 2.6 s; wait 1 s), danger alert at 7.2 s, chewing alert at 13.2 s; no alert while the dog only walks past |
| Detector speed, x86 and ARM, natively and in the Docker image | See [Speed](#speed) |
| Face blur on two public test photos (OpenCV samples) | 4 faces found and pixelated; none found again afterwards. Small faces in a crowd behind were missed |
| RF-DETR Nano and Small | Ran only on GitHub's runner, where Roboflow's weight download works (blocked on the test machine): see [Accuracy test](#accuracy-test) |
| Phone-browser camera path, with a script standing in for the phone (it sends the demo clip as JPEG frames over the same websocket and session cookie) | Frames reached go2rtc as H.264, the detector raised chewing, climbing and danger events with clips, live video played through the proxy; sign-in required to publish |
| Automatic zones, run natively against PostgreSQL with a looping clip of a cat on a chair | The detector scanned the first frame, added a chair climbing strip marked auto, restarted the camera with it and recorded a climbing event; a second scan replaced only enabled auto zones and kept a zone the user kept and one they switched off |
| Camera address types | RTSP and RTMP pass through; HTTP (MJPEG), files and phone-browser cameras are converted to H.264 (unit tests) |

CI runs on every push: lint, the tests above, the Next.js build, an OpenAPI check, gitleaks over the whole history, npm audit and pip-audit, and the whole stack started with `docker compose up --wait` using the real images, the detector included.

Not tested: a real phone (the browser page's camera access, HTTPS certificate trust and screen wake lock, and the IP Webcam and IP Camera Lite apps), a real Tapo camera, night or infrared footage, real babies or cats, real ntfy or Telegram delivery, real Claude or Ollama answers (so Haiku 5.5's accuracy on the check is unknown), more than one camera at once, GPUs, NPUs or a Raspberry Pi, and live video playback in a desktop browser (the headless browser used for screenshots has no H.264).

## Limits

- **Latency:** an alert waits for the zone's dwell time (0.5-3 s by default), up to one analysed frame (0.2 s at 5 fps), the optional model check and push delivery. The last two weren't measured.
- **Missed events:** dark rooms and infrared, subjects hidden behind furniture or far from the camera, babies lying down or crawling (often not detected as a person), motion below the threshold.
- **False alarms:** a flat image can't tell "on the table" from "behind the table", and a small adult can pass for a child. Careful zones, a camera mounted high and a confirm model reduce both.
- **Following zones** needs something to recognise. Zones are lost in the dark, when the camera jumps to a view it hasn't seen, or when a thing is turned so far that it looks different; they raise no alerts until they are found again. If one stays lost, delete it and draw it again. A thing carried out of the room leaves its zone behind. So far this has only been measured in simulations made from real and drawn pictures, not on hours of real moving footage.
- **Children are told from adults by a picture model** (SigLIP 2) that looks at each person. It was checked on 170 labelled crops from 21 clips, not on a real nursery camera, and older children may count as adults.

## Project layout

```
detector/   Python service: camera workers, ONNX models, rules, clips, privacy, metrics (homeguard/)
api/        Fastify API: routes, auth, notifier, go2rtc sync (src/), tests (test/)
web/        Next.js dashboard (app/, components/)
db/         SQL migrations and the demo seed
deploy/     Caddyfile, go2rtc.yaml
docs/       architecture, ADRs, event schema, OpenAPI, threat model, demo media
eval/       labelled clip list, download and GIF scripts
samples/    synthetic demo clip
```

## Licence

home-guard is free software under the [GNU Affero General Public License v3.0 only](LICENSE) (AGPL-3.0). You can use, change and redistribute it, including in a product, as long as you publish your changes and the source of anything you build on it under the same licence. That includes software people only use over a network, which is why the dashboard links to its source.

**Commercial licence.** To ship home-guard inside a closed product or service (camera firmware, an NVR, a cloud monitoring service) without the AGPL's source obligations, you can buy a commercial licence from the author. Contact the author through the [GitHub profile](https://github.com/Mitanshu21).

The commercial licence covers home-guard's own code only. Third-party components keep their own licences, listed in [THIRD_PARTY.md](THIRD_PARTY.md); all of the default build's are permissive or LGPL, with two exceptions noted there (Debian's FFmpeg binary and the opt-in Ultralytics extra).

**Contributing.** So that the commercial licence stays possible, contributions are accepted only from people who agree that the author may also license them commercially. Say so in your pull request.

