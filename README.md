# home-guard

Watches a home camera live and pushes an alert with a snapshot to your phone when a pet or a baby:

- **chews or damages furniture** (stays on a sofa or other zone *and* keeps moving for a few seconds),
- **climbs onto a table, chair or counter** (its feet are on a drawn surface),
- **goes somewhere dangerous** (stairs, stove, balcony door, any zone you draw).

> **A baby alert is a helper, not a replacement for supervision.** It can miss things (see [Limits](#limits)). Never leave a baby unattended because this is running.

## How it works

```
Tapo RTSP (stream2) -> YOLO26n (pet / person) -> zones + dwell + motion rules -> optional vision-model check -> ntfy / Telegram push
```

1. A reader thread keeps only the newest camera frame, so alerts never lag behind a backlog.
2. [Ultralytics YOLO26n](https://docs.ultralytics.com/) finds dogs, cats and people about 5 times a second. Dog and cat share one `pet` subject because small models often mix them up.
3. COCO has no "baby" class, so a **person whose box is shorter than `max_height` of the frame counts as a baby**. Tune it for your camera (see Limits).
4. Rules per zone kind:

   | Zone kind | Fires when | Default wait |
   |---|---|---|
   | `furniture` | ≥30% of the subject is in the zone **and** ≥2% of its pixels changed since the last frame | 3 s |
   | `surface` | the bottom-centre of the subject (its feet) is inside the zone | 1 s |
   | `danger` | the subject's feet are inside the zone | 0.5 s |

   Each alert then waits `cooldown` (60 s) before repeating. Brief detection dropouts under `grace` (1 s) don't reset the timer.
5. Optionally a vision model looks at 3 cropped frames and answers YES/NO. If the check itself fails (no network, no key), the alert **still goes out**, marked "not double-checked".
6. The annotated snapshot is saved in `events/` and pushed.

All defaults above are starting values I chose, not measured on your home. Tune them in `config.yaml`.

## Setup on a Mac with a Tapo camera

**1. Turn on the camera's RTSP account** (your step, in the Tapo app): camera → Settings → Advanced Settings → Camera Account → create a username and password. Note the camera's IP (Settings → Device Info). The low-res feed is `rtsp://USER:PASS@IP:554/stream2` (`stream1` is full resolution).

**2. Install**

```bash
git clone https://github.com/Mitanshu21/home-guard.git && cd home-guard
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp config.example.yaml config.yaml
```

**3. Set up phone alerts with [ntfy](https://ntfy.sh)** (free, no account): install the ntfy app on your phone, subscribe to a long random topic name, and use the same name below. Anyone who knows the topic can read the alerts, so treat it like a password. Telegram is supported too: fill `alerts.telegram` with a bot token from @BotFather and your chat id.

```bash
export TAPO_USER=... TAPO_PASS=... NTFY_TOPIC=...   # read by config.yaml
```

**4. Draw your zones** on a live frame. Click the corners, press Enter, then type a name and kind (`furniture`, `surface` or `danger`) in the terminal. Press `q` and paste the printed YAML into `config.yaml`.

```bash
python -m homeguard zones
```

For a **surface**, draw the strip just above the table or chair top, where feet would be when standing on it.

**5. Run**

```bash
python -m homeguard --show          # live view with zones and boxes; q to quit
caffeinate -i python -m homeguard   # headless, keeps the Mac awake
```

Try a recorded clip first with `python -m homeguard --source clip.mp4 --show`.

## Swapping the confirm model

Set `confirm.provider` in `config.yaml`:

| Provider | Model | Footage leaves home? | Setup |
|---|---|---|---|
| `none` (default) | - | no | - |
| `ollama` | `moondream` (default) or `qwen3-vl` | no | `brew install ollama && ollama pull moondream` |
| `claude` | `claude-opus-5-6` (default) or `claude-haiku-5-5` | yes, 3 cropped frames per check | `ant auth login   # or set ANTHROPIC_API_KEY, ant CLI: https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart` |

Claude Opus 5.6 needs your Anthropic organisation on 30-day data retention; under zero data retention use `claude-haiku-5-5` or `claude-opus-5-5`. To add another model, write one function in `homeguard/confirm.py` that takes `(prompt, base64_jpegs, cfg)` and returns the text answer, and add it to `PROVIDERS`.

## Faster on Apple Silicon (optional, untested)

`device: mps` uses the Mac GPU. Ultralytics can also export Core ML: `yolo export model=yolo26n.pt format=coreml`, then set `detector.model: yolo26n.mlpackage`.

## What was tested

Real (measured in a Linux cloud box, Intel Xeon 2.3 GHz, 4 threads, CPU only):

| Test | Result |
|---|---|
| Rule logic unit tests (`pytest`) | 7/7 pass: dwell, motion gate, cooldown, grace, feet-on-surface, danger, baby vs adult size |
| Clip: dog sits on sofa and keeps moving (6 s) | 1 `furniture` alert at 3.4 s |
| Clip: dog lies still on sofa (6 s) | no alert |
| Clip: dog walks past the sofa | no alert |
| Clip: dog jumps onto the table | 1 `surface` alert at 2.4 s (landed at 1.4 s) |
| Clip: dog walks into the stairs zone | 1 `danger` alert at 1.8 s |
| ntfy push (to a local fake server) | snapshot JPEG, title, urgent priority sent |
| Ollama check (local fake server) | YES let the alert through, NO held it back |
| Claude check with no credentials | failed open, alert still sent |
| YOLO26n speed at 640×360 | 19.6 ms per frame on that CPU |

Run the unit tests with `pip install pytest && python -m pytest`.

The clips were **synthetic**: a real dog photo moved over a drawn room, because the cloud box couldn't download real pet videos. Not tested: a real Tapo stream, a Mac, night/infrared footage, real babies or cats, real ntfy/Telegram delivery, real Claude or Ollama answers, push delivery time.

## Limits

- **Latency:** an alert waits for the rule's dwell time (0.5-3 s by default), up to one frame (0.2 s at 5 fps), the optional model check and push delivery. The last two weren't measured.
- **Missed events:** dark rooms and infrared, pets hidden behind furniture, subjects far from the camera, babies lying down or crawling (often not detected as a person), and motion below the threshold.
- **False alarms:** a flat camera image can't tell "on the table" from "behind the table", and an adult sitting low can look baby-sized. Careful zones, a camera mounted high, and the model check reduce both.
- **Baby detection is a size rule**, not a baby detector. Set `max_height` by checking the boxes in `--show` view.
- **ntfy.sh** keeps attachments for about 3 hours. Self-host ntfy or use Telegram if that matters.

## Project layout

```
homeguard/
  camera.py      RTSP / file / webcam frames, newest-frame reader with reconnect
  detector.py    YOLO wrapper and label -> subject mapping
  motion.py      changed-pixel fraction per box
  rules.py       zones, dwell, cooldown -> events (pure, unit-tested)
  confirm.py     optional vision-model check (claude, ollama)
  alerts.py      snapshot save + ntfy / Telegram push
  app.py         main loop
  zones_tool.py  click-to-draw zones
tests/test_rules.py
```
