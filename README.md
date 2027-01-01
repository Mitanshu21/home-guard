# home-guard

**Home cameras that say what is wrong: "Pet chewing or damaging the plant", "Baby climbing on the window sill", "Baby crying".** Ordinary cameras report that something moved. home-guard sends an alert only when a pet or small child does something risky or a baby cries, and says which. It runs on your own computer, with no cloud needed.

<table>
<tr>
<td width="50%"><img src="docs/demo/pet-chewing-plant.gif" alt="A puppy chews a palm frond indoors and an alert names the palm frond"></td>
<td width="50%"><img src="docs/demo/pet-biting-pumpkin.gif" alt="A puppy bites a pumpkin and an alert names the pumpkin"></td>
</tr>
<tr>
<td><b>Chewing the houseplant</b><br><sub>Alert: "Pet chewing or damaging the palm frond"</sub></td>
<td><b>Biting something that isn't its food</b><br><sub>Alert: "Pet chewing or damaging the pumpkin"</sub></td>
</tr>
<tr>
<td align="center"><img src="docs/demo/child-window-sill.gif" height="300" alt="A small girl stands on a high window sill and an alert names the window sill"></td>
<td><img src="docs/demo/child-crying.gif" alt="A newborn cries and the alert Baby crying appears"><br><b>Crying</b>, heard by the camera's microphone<br><sub>Alert: "Baby crying"</sub><br><br><img src="docs/demo/child-stairs.gif" alt="A small child climbs stairs inside a danger zone and two alerts appear"></td>
</tr>
<tr>
<td><b>Up on the window sill</b><br><sub>Alert: "Baby climbing on the window sill"</sub></td>
<td><b>Entering a danger zone</b><br><sub>Alerts: "Baby near the stairs", then "Baby climbing on the stairs". Draw the same kind of zone on a balcony door</sub></td>
</tr>
</table>

<sub>Real output on free [Pexels](https://www.pexels.com/license/) videos, made with [eval/readme_gifs.py](eval/readme_gifs.py) on a Mac. Only the stairs clip has a drawn zone. Sources: [THIRD_PARTY.md](THIRD_PARTY.md#media-in-this-repository).</sub>

> **A helper, not a replacement for supervision.** It misses things and raises false alarms. On 47 stock clips it caught 4 of 7 pets chewing something that wasn't theirs and 9 of 10 climbing children, and gave a wrong alert in 6 of 27 clips that should have stayed silent. Loud speech or a TV near the camera can hide crying. It has not been tested on a real balcony. [Full results](docs/accuracy.md)

## How it works

1. **Find.** A small, fast detector (D-FINE-N, 11 ms a frame on an Apple M5 Pro) finds pets and people in up to 10 frames a second.
2. **Recognise.** A second model (SigLIP 2) tells children from adults, legs and shoes.
3. **Understand.** While a pet or child moves, a vision model on the same computer looks about once a second: what is it chewing or climbing? Two yes answers within six seconds raise an alert that names the thing. A pet's own toys and food are ignored.

**Zones** work alongside this: stairs, a stove, a balcony door. A pet or child stepping in raises an alert after half a second. Sofas, beds, chairs and tables are found automatically, and zones follow their things when the camera moves. A zone that can't be found is hidden and raises no alerts until it is found again.

**Sound** is separate from the video. If the camera sends it, a small model (YAMNet) listens for crying, and 2.4 seconds of it within 5 raise an alert whose clip has the sound. A child in view with no adult makes it critical; otherwise it is a warning. Cameras without sound work the same, minus this alert, and their page says so.

Step 3 needs a Mac with Apple silicon and about 7 GB of free memory (a 4 GB model is an option), or a model served by Ollama, which is not measured yet. Steps 1 and 2, the zones and the crying alert run on any x86-64 or ARM64 machine, in Docker.

Every alert comes with a snapshot and an 8-second clip stored on your computer. Receive alerts by ntfy, Telegram, Discord, Slack or email, a signed webhook or a live event stream. Enabled alert channels can send a snapshot or a link to the destination you choose; Slack gets text and a link only. [Set up alerts](docs/setup.md#alert-channels)

## Quick start

Needs Docker with Compose v2.

```bash
git clone https://github.com/Mitanshu21/home-guard.git && cd home-guard
cp .env.example .env          # then change every change-me value
docker compose --profile demo up -d --build
```

Open http://localhost:8080 and sign in with `ADMIN_EMAIL` / `ADMIN_PASSWORD` from `.env`. The demo camera plays a drawn sample room; alerts start within a minute. Drop `--profile demo` once you add your own cameras.

**On a Mac with Apple silicon**, run this instead of the last line to use the GPU and turn on chewing and climbing alerts (needs Python 3.11 or newer; downloads 6 GB the first time):

```bash
./deploy/detector-mac.sh
```

**Add a camera:** Tapo and other RTSP cameras, or an old phone. Step by step, with every setting: [docs/setup.md](docs/setup.md).

| Overview | Camera: AI view and zone editor |
|---|---|
| ![Overview](docs/demo/overview.png) | ![Camera](docs/demo/camera.png) |
| **Event timeline** | **Event detail with clip** |
| ![Events](docs/demo/events.png) | ![Event detail](docs/demo/event-detail.png) |

<sub>The dashboard, running the demo camera.</sub>

## For camera, NVR and monitoring companies

| | |
|---|---|
| **Licence** | AGPL-3.0, with a [commercial licence](#licence) for closed products. The models it ships are Apache-2.0 or MIT, and the default build links no third-party AGPL or GPL code: [THIRD_PARTY.md](THIRD_PARTY.md) |
| **Cameras in** | RTSP, RTMP, HTTP MJPEG or a phone's browser, with one connection per camera through go2rtc |
| **Events out** | Versioned JSON by [signed webhook](docs/events.md) (Standard Webhooks) or server-sent events; REST API with API keys and an [OpenAPI 3.1 spec](docs/openapi.yaml) |
| **Speed** | Finding pets and people takes 30 ms a frame on a 4-core x86 server and 61 ms on a 4-core ARM one, CPU only; a lighter model takes 4 and 13 ms: [details](docs/detectors.md#speed). The child check and vision model come on top |
| **Your own model** | Any D-FINE- or YOLOX-format `.onnx` file loads by path, without code changes |
| **Privacy** | Detection and recordings stay local by default. Enabled alert channels can send snapshots or links off-device; the optional Claude check sends selected cropped frames off-device. Optional face blur; camera passwords encrypted: [threat model](docs/security.md) |
| **Operations** | Docker Compose, PostgreSQL outbox with retries, Prometheus metrics, health checks; CI runs tests, the whole stack, and secret and dependency scans |

**Not there yet:** results on footage from real homes, more than one account, ONVIF discovery, and a build that runs on the camera itself.

## Documentation

- [Setup and settings](docs/setup.md): Tapo, old phones, running on a Mac, every variable
- [Detectors and speed](docs/detectors.md): choosing a model, benchmarks, confirm models
- [Accuracy, tests and limits](docs/accuracy.md): what was measured, what it misses
- [Architecture](docs/architecture.md), with decision records: [two-stage detection](docs/adr/0001-two-stage-detection.md), [PostgreSQL outbox](docs/adr/0002-postgres-outbox.md), [go2rtc](docs/adr/0003-go2rtc-live-view.md), [ONNX detector](docs/adr/0004-permissive-onnx-detector.md)
- [API](docs/api.md), [events and webhooks](docs/events.md), [OpenAPI spec](docs/openapi.yaml), [threat model](docs/security.md)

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

## Project layout

```
detector/   Python service: camera workers, ONNX models, rules, clips, privacy, metrics (homeguard/)
api/        Fastify API: routes, auth, notifier, go2rtc sync (src/), tests (test/)
web/        Next.js dashboard (app/, components/)
db/         SQL migrations and the demo seed
deploy/     Caddyfile, go2rtc.yaml
docs/       setup, detectors, accuracy, architecture, ADRs, event schema, OpenAPI, threat model, demo media
eval/       labelled clip list, download and GIF scripts
samples/    synthetic demo clip
```

## Licence

home-guard is free software under the [GNU Affero General Public License v3.0 only](LICENSE) (AGPL-3.0). You can use, change and redistribute it, including in a product, as long as you publish your changes and the source of anything you build on it under the same licence. That includes software people only use over a network, which is why the dashboard links to its source.

**Commercial licence.** To ship home-guard inside a closed product or service (camera firmware, an NVR, a cloud monitoring service) without the AGPL's source obligations, you can buy a commercial licence from the author. Contact the author through the [GitHub profile](https://github.com/Mitanshu21).

The commercial licence covers home-guard's own code only. Third-party components keep their own licences, listed in [THIRD_PARTY.md](THIRD_PARTY.md); all of the default build's are permissive or LGPL, with two exceptions noted there (Debian's FFmpeg binary and the opt-in Ultralytics extra).

**Contributing.** So that the commercial licence stays possible, contributions are accepted only from people who agree that the author may also license them commercially. Say so in your pull request.

