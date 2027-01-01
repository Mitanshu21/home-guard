# Setup and settings

Cameras, running on a Mac, and every setting. To try home-guard first, use the [quick start](../README.md#quick-start).

## Add your Tapo camera

1. **In the Tapo app** (your step): camera → Settings → Advanced Settings → Camera Account → create a username and password. Note the camera's IP (Settings → Device Info).
2. **In home-guard → Settings → Cameras:** add `rtsp://USER:PASS@IP:554/stream2` (`stream2` is the low-res feed, enough for detection; `stream1` is full resolution).
3. **Open the camera.** Within a few seconds of the first picture, the detector finds the sofas, beds, chairs and tables it can see, plus stairs and stoves, and adds them as zones marked *auto*. **Keep** the ones you want so later scans leave them alone, switch off the wrong ones, and draw anything it missed, such as a balcony door. Zones follow their things live: when the camera moves or the furniture does, the zone moves along in the AI view, and alerts use its new place. A zone that can't be found is hidden from the AI view, raises no alerts, and comes back when its spot is recognised again. **Find zones again** looks for new furniture; it also re-scans every 24 hours.
4. **Turn on alerts:** see [Alert channels](#alert-channels).

### What a zone does

| Zone | Alerts when | Found automatically |
|---|---|---|
| **Climbing** (table top, chair seat, shelf) | a pet or child has its feet in the zone for 1 s | chairs and tables |
| **Chewing** (sofa, bed) | a pet or child overlaps the zone and keeps moving for 3 s. For pets, the vision model takes over where it runs | sofas and beds, for pets only: a baby moving on a bed is not chewing it |
| **Danger** (stairs, stove, balcony door, open window) | a pet or child has its feet in the zone for 0.5 s | stairs and stoves with the `autozones` extra, less reliably; draw a balcony door or window yourself |

These are starting values, not measured in a real home. Each zone has its own settings.

## Alert channels

Settings → Alert channels: pick a type, fill it in, press **Add channel**, then **Send test**. Add as many as you like; each can take all alerts or only critical ones. All of these are free.

| Channel | What to do | Picture |
|---|---|---|
| **[ntfy](https://ntfy.sh)** (simplest) | Install the app, subscribe to a long random topic, enter the same topic. No account | yes |
| **Telegram** | Message @BotFather, send `/newbot`, copy the token. Send your new bot any message, then get your chat id from @userinfobot | yes |
| **Discord** | In your own server: channel settings → Integrations → Webhooks → New Webhook → Copy Webhook URL | yes |
| **Slack** | At [api.slack.com/apps](https://api.slack.com/apps): create an app, turn on Incoming Webhooks, add one to a channel, copy its link | no, text and a link |
| **Email** | Your provider's mail server, user name and password. Gmail: `smtp.gmail.com`, your address and an [app password](https://myaccount.google.com/apppasswords), not your normal one (needs 2-step verification) | attached |
| **Webhook** | For your own software: [events and webhooks](events.md) | yes |

Anyone who knows an ntfy topic can read it, so treat the topic like a password, or self-host ntfy and set its server URL. ntfy.sh keeps attachments for about 3 hours. A Discord or Slack webhook link lets anyone post to that channel, so home-guard hides it after you save it.

Email uses port 465, or 587 with STARTTLS; a password is never sent unencrypted. Links in alerts need `PUBLIC_URL`.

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

It needs a filled-in `.env` and Python 3.11 or newer, stops the Docker detector if it runs, and publishes PostgreSQL (5433) and go2rtc (8554) to this Mac only ([docker-compose.mac.yml](../docker-compose.mac.yml)). Snapshots and clips go to `data/media`; earlier ones stay in the Docker volume. Ctrl+C stops the detector and leaves the rest running. To go back to Docker: `docker compose up -d`.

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

### Crying

Nothing to set up: if a camera sends sound, home-guard listens for crying. The camera's page says so when it sends none, and everything else works without it. home-guard looks for sound again at least every 5 minutes, so you can turn a microphone on later.

- **RTSP cameras** (Tapo and others): turn the microphone on in the camera's app.
- **IP Webcam on Android**: home-guard reads the phone's sound from `/audio.wav` next to the `/video` address you entered. Sound must be on in the app.
- **A phone's browser** sends pictures only, so it has no crying alerts.

A child in view with no adult makes the alert critical. With an adult there, or with nobody in view, it is a warning, so a channel set to critical alerts only skips it.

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
| `DETECTOR_DETECTOR` | onnx | `onnx` (ONNX Runtime, Apache/MIT), `yolo` (Ultralytics, AGPL-3.0) or `rfdetr`. See [Choosing a detector](detectors.md#choosing-a-detector) |
| `DETECTOR_ONNX_MODEL` | dfine-n | `yolox-nano`, `yolox-tiny`, `yolox-s`, `dfine-n`, `dfine-s`, or a path to your own YOLOX- or D-FINE-format `.onnx` |
| `DETECTOR_EXTRAS` | claude | Python extras baked into the detector image: add `yolo`, `rfdetr` or `autozones` (stairs and stoves) to install PyTorch and those options |
| `DETECTOR_RFDETR_SIZE` | nano | `nano`, `small`, `medium` or `large`, the RF-DETR sizes under Apache 2.0 |
| `DETECTOR_AUTO_ZONES` | true | Find zones on a camera that has none, and re-scan every `DETECTOR_RESCAN_HOURS` (24) |
| `DETECTOR_MAX_FPS` | 10 | Frames analysed per second at most, whatever the camera is set to. The AI view stays as smooth as the camera |
| `DETECTOR_FOLLOW_VIEW` | true | Keep zones on their things while the camera or the things move. `false`: zones stay where they were drawn in the picture |
| `DETECTOR_AUTO_DANGER` | true | Also look for stairs and stoves with Grounding DINO; needs the `autozones` extra and downloads about 700 MB from Hugging Face on the first scan. Skipped with a warning without it |
| `DETECTOR_DEVICE` | cpu | ONNX: `cpu`, `cuda`, `tensorrt`, `openvino`, `coreml`; empty picks the fastest installed. PyTorch options: `cpu`, `cuda`, `mps` |
| `DETECTOR_BLUR_FACES` | false | Pixelate faces before anything is stored, shown or sent ([security](security.md)) |
| `DETECTOR_CRY_ALERTS` | true | Listen for crying on cameras that send sound. `false`: never open the sound |
| `DETECTOR_CRY_SCORE` | 0.2 | How much a second must sound like crying, 0 to 1. Lower finds more crying but also takes more cats for babies: [numbers](accuracy.md#crying) |
| `DETECTOR_CHILD_CHECK` | true | Tell children from adults, legs and shoes by their looks, with SigLIP 2. `false`: use the size rule below |
| `DETECTOR_WATCH` | none | `ollama` or `mlx`: spot chewing and climbing anywhere, without zones. [deploy/detector-mac.sh](../deploy/detector-mac.sh) sets `mlx` |
| `DETECTOR_WATCH_MODEL` | - | mlx: `mlx-community/Qwen3.5-9B-MLX-4bit` (default). Ollama: `qwen3-vl` (default) |
| `DETECTOR_WATCH_NATIVE` | mlx | Only for `deploy/detector-mac.sh`: `none` leaves the vision model out |
| `DETECTOR_PET_TOYS` | ball, toy, bone, treat, food, bowl, stick, leash | Things a pet may have in its mouth without an alert, separated by commas |
| `DETECTOR_CONFIRM_PROVIDER` | none | `none`, `ollama`, `claude` or `mlx` (Mac only) |
| `DETECTOR_CONFIRM_MODEL` | - | Ollama: `moondream` (default) or `qwen3-vl`. Claude: `claude-haiku-5-5` (default) or `claude-opus-5-6` |
| `DETECTOR_BABY_MAX_HEIGHT` | 0.45 | Only with `DETECTOR_CHILD_CHECK=false`: a person box shorter than this fraction of the frame counts as a baby |
| `ANTHROPIC_API_KEY` | - | Only for the Claude confirm model |

Per-zone settings (subjects, wait time, overlap, motion threshold, cooldown) live in the database and are edited in the dashboard or the API.
