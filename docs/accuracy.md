# Accuracy, tests and limits

## Alerts without zones: 47 stock clips

Measured on Dec 30, 2026 on an M5 Pro: D-FINE-N through Core ML, the child check, and Qwen3.5 9B looking about once a second. No zones were drawn, and each clip was run up to 30 s. An alert counts as right when the clip shows what it says.

| | Alerted | Should have |
|---|---|---|
| **Pet chewing something that isn't its own** (palm frond in two clips, plant, pumpkin; missed: branch, toothbrush, grass) | 4 | 7 |
| **Child climbing or standing up high** (window sill, climbing frames, wall bars, stairs, high chair; missed: a baby on a ramp) | 9 | 10 |
| **Clips that should stay silent** | 6 | 0 of 27 |

Three more clips were unclear and are left out (children jumping on a bed, climbing onto a bed, hanging from a frame); all three alerted.

The six wrong alerts: a bone called "the object", a toy ring, a harness, a boy peeking round a glass wall, a family beside a window, and two children sitting on a window seat.

How far to trust this: 19 of the 47 clips were also used while building the feature, and all six wrong alerts are in the 28 new ones, so expect results nearer the new ones. The new clips were picked by title and thumbnail and labelled before their results were read. They are Pexels videos (one is from Mixkit), filmed like stock footage and not like a wall camera, and none shows a child at a balcony railing.

New clips, by Pexels id. Pets, should alert: 8056263, 8056277, 11622182, 11622180, 5430716, 4772983, 7367907. Pets, silent: 8731187, 10660961, 7801445, 5481757, 6173829, 7297313, 5229783, 9631749. Children, should alert: 6952582, 8426485, 8426767, 8426779, 8426486, 5600128. Children, silent: 6952258, 6952531, 8439481, Mixkit 25525. Unclear: 4539967, 7218705, 8426493. The other 19 are in [eval/clips.json](../eval/clips.json).

## Crying

Measured on Dec 30, 2026 with YAMNet and the default settings (score 0.2 in at least 5 of the last 10 looks, about 5 s).

| Sound | Alerts |
|---|---|
| **40 recordings of crying babies** ([ESC-50](https://github.com/karolpiczak/ESC-50), 5 s each) | 33 |
| The same, 20 dB quieter | 32 |
| The same, 30 dB quieter | 23 |
| The same, with film speech 10 dB quieter than the crying | 14 |
| The same, with film speech as loud as the crying | 2 |
| **1,960 other sounds** from ESC-50, such as laughing, dogs, cats and sirens | 1 (a cat) |
| **Five films, 136 minutes** (Sintel, Big Buck Bunny, Tears of Steel, His Girl Friday, 11 minutes of Night of the Living Dead) | 0 |

**Loud speech or a TV near the camera hides crying.** With `DETECTOR_CRY_SCORE=0.1` it finds 35 of the 40, and 16 with the quieter speech, but raises 5 wrong alerts on the other sounds, 3 of them cats. The setting was chosen on these same recordings, so expect somewhat worse at home. It was not tested with a real baby and a real camera microphone.

On one CPU thread, 5 s of sound take about 19 ms.

## Accuracy test: alerts from zones

`homeguard-detector eval` runs the real pipeline on labelled clips and reports, per alert type, precision (the share of alerts that were right), recall (the share of real events that raised an alert) and false alarms per hour of footage. The clips are [free Pexels videos](https://www.pexels.com/license/); [`eval/clips.json`](../eval/clips.json) lists each one's source page, zones, labelled spans, and why 14 candidates were left out. Clips are downloaded at test time, never committed. Run it from the Actions tab (workflow "eval"); results land on the `eval-results` branch. Locally: `python eval/fetch.py`, then `homeguard-detector eval eval/clips.json --clips eval/.cache --detectors onnx:dfine-n,onnx:yolox-tiny`.

Real results, Dec 28, 2026, GitHub's standard Linux runner, 19 labelled clips (4.8 minutes) at 5 fps, hand-drawn zones, D-FINE-N:

| Alert | Precision | Recall | Labelled events |
|---|---|---|---|
| Climbing (cats on tables, chairs, shelves, a piano; a baby on a ramp) | 78% (7 of 9) | 73% (8 of 11) | 11 in 9 clips |
| Danger zone (a toddler on stairs, twice) | 50% (1 of 2) | 50% (1 of 2) | 2 |
| Chewing | 0% (0 of 4) | not measured | none: no clip shows real chewing |

All alerts together: 7 false alarms in 4.8 minutes. Eight of the clips are negatives, mostly chosen because they tend to cause false alarms (pets resting on sofas, a kitten being stroked, babies on a bed, on the floor and beside a table), so this is a stress test, not a rate for a quiet living room. The other detectors are compared in [Choosing a detector](detectors.md#choosing-a-detector); with hand-drawn zones they differ by at most one clip.

What the misses and false alarms were:
- **Chewing is the weak zone rule.** All four chewing alerts were pets lying on a sofa while their head, a hand or the camera moved. The rule is "overlaps furniture and moves for 3 s", and that can't tell chewing from fidgeting. The local vision model replaces this rule where it runs ([results above](#alerts-without-zones-47-stock-clips)).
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
| Detector speed, x86 and ARM, natively and in the Docker image | See [Speed](detectors.md#speed) |
| Face blur on two public test photos (OpenCV samples) | 4 faces found and pixelated; none found again afterwards. Small faces in a crowd behind were missed |
| RF-DETR Nano and Small | Ran only on GitHub's runner, where Roboflow's weight download works (blocked on the test machine): see [Accuracy test](#accuracy-test-alerts-from-zones) |
| Phone-browser camera path, with a script standing in for the phone (it sends the demo clip as JPEG frames over the same websocket and session cookie) | Frames reached go2rtc as H.264, the detector raised chewing, climbing and danger events with clips, live video played through the proxy; sign-in required to publish |
| Automatic zones, run natively against PostgreSQL with a looping clip of a cat on a chair | The detector scanned the first frame, added a chair climbing strip marked auto, restarted the camera with it and recorded a climbing event; a second scan replaced only enabled auto zones and kept a zone the user kept and one they switched off |
| Camera address types | RTSP and RTMP pass through; HTTP (MJPEG), files and phone-browser cameras are converted to H.264 (unit tests) |

CI runs on every push: lint, the tests above, the Next.js build, an OpenAPI check, gitleaks over the whole history, npm audit and pip-audit, and the whole stack started with `docker compose up --wait` using the real images, the detector included.

Not tested: a phone's browser as the camera (camera access, HTTPS certificate trust and screen wake lock), the IP Camera Lite app, a real Tapo camera, night or infrared footage, real babies or cats, real ntfy or Telegram delivery, real Claude or Ollama answers (so Haiku 5.5's accuracy on the check is unknown), more than two cameras at once, GPUs other than Apple's, NPUs or a Raspberry Pi, and live video playback in a desktop browser (the headless browser used for screenshots has no H.264).

## Limits

- **Latency:** an alert waits for the zone's dwell time (0.5-3 s by default), up to one analysed frame (0.2 s at 5 fps), the optional model check and push delivery. The last two weren't measured.
- **Missed events:** dark rooms and infrared, subjects hidden behind furniture or far from the camera, babies lying down or crawling (often not detected as a person), motion below the threshold.
- **False alarms:** a flat image can't tell "on the table" from "behind the table", and a small adult can pass for a child. Careful zones, a camera mounted high and a confirm model reduce both.
- **Following zones** needs something to recognise. Zones are lost in the dark, when the camera jumps to a view it hasn't seen, or when a thing is turned so far that it looks different; they raise no alerts until they are found again. If one stays lost, delete it and draw it again. A thing carried out of the room leaves its zone behind. So far this has only been measured in simulations made from real and drawn pictures, not on hours of real moving footage.
- **Crying** is missed behind loud speech or a TV, and a cat can pass for a baby: [numbers](#crying). The browser of a phone sends no sound.
- **Children are told from adults by a picture model** (SigLIP 2) that looks at each person. It was checked on 170 labelled crops from 21 clips, not on a real nursery camera, and older children may count as adults.
