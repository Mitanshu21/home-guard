# ADR 0003: go2rtc for camera connections and live view

**Status:** accepted, Dec 2026

**Context.** Tapo cameras accept only a few RTSP sessions, and browsers cannot play RTSP.

**Decision.** go2rtc holds one connection per camera. The detector reads go2rtc's RTSP restream; browsers watch go2rtc's MSE player through the API's authenticated proxy. The API registers cameras with go2rtc from the database, so go2rtc needs no config of its own.

**Consequences.** Live video works without opening extra ports. WebRTC (lower latency) is off by default because it needs a UDP port; enable it in `deploy/go2rtc.yaml` if you want it.
