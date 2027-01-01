# Security and privacy

A short threat model for a home-guard install: what it protects, how, and what is still open. Written for someone
deciding whether to put it in front of real cameras.

## What leaves the building

| Data | Default | Leaves only when |
|---|---|---|
| Video, frames, clips | stays on the box | never; live view goes through the authenticated API |
| Alert snapshot (one JPEG) | stays | an alert channel is on: ntfy, Telegram, Discord, email or a webhook you set. Slack gets the text only |
| Sound | checked for crying in memory and dropped after 30 s; the clip of a crying alert keeps its few seconds. Off with `DETECTOR_CRY_ALERTS=false` | never |
| 3 cropped frames per candidate alert | stays | `DETECTOR_CONFIRM_PROVIDER=claude` |
| Faces | kept | `DETECTOR_BLUR_FACES=true` pixelates them before anything is stored, shown or sent |

Detection, zones, rules and storage all run on the box. With the default settings and no alert channel, nothing is
sent anywhere except the one-time model download from GitHub (skipped in the Docker image, where models are baked in).

## Threats and controls

| Threat | Control | Status |
|---|---|---|
| Stolen database or backup exposes camera passwords | Camera URLs encrypted with AES-256-GCM (`SECRETS_KEY`, kept outside the database); masked in every API response | done, tested |
| Password guessing on the dashboard | bcrypt (cost 12), 10 login tries a minute per IP | done |
| Stolen session | httpOnly, SameSite=Lax cookie, `Secure` with `COOKIE_SECURE=true`; signed JWT, 7-day expiry | done; no server-side revocation before expiry |
| Leaked API key | only a SHA-256 is stored, shown once, revocable at once, cannot mint more keys | done, tested |
| Cross-site requests | SameSite=Lax cookie and JSON-only bodies; no CORS headers, so other sites cannot read responses | done |
| Path traversal to other files through media URLs | served from the media folder only, behind auth | done, tested |
| Forged or replayed webhooks at the receiver | Standard Webhooks HMAC signature over id, timestamp and body | done, tested |
| Direct access to video or the database | go2rtc and PostgreSQL publish no ports; only Caddy does | done |
| Tampered model weights | every downloaded model is checked against a pinned SHA-256 | done, tested |
| Clickjacking, content sniffing | Caddy sends `X-Frame-Options: SAMEORIGIN`, `X-Content-Type-Options`, `Referrer-Policy` | done |
| Unreviewed upstream image changes | third-party images pinned (go2rtc 1.11.0, PostgreSQL 16, Caddy 2) | done; not by digest |
| Secrets in the repository | gitleaks over the full history on every push (one test-only value, marked) | done, in CI |
| Known-vulnerable dependencies | `npm audit` (API, dashboard) and `pip-audit` (detector) on every push, failing on high severity | done, in CI |
| Webhook URL pointing at an internal service (SSRF) | only a signed-in admin can set one | accepted risk for a single-owner install |

## Not done yet

- **One account, no roles.** Every signed-in user and key can do everything. A multi-tenant or installer product needs
  users, roles and per-camera scopes.
- **No MFA, no audit log** of who changed cameras, zones or channels.
- **TLS is optional on the LAN.** `SITE_ADDRESS=https://…` turns it on with Caddy's local CA; plain HTTP is the default
  for a first run.
- **No container image scanning**, no signed images and no generated SBOM; dependencies are audited, images are not.
- **The phone-browser camera** relays frames through the API process memory; frames are not encrypted beyond TLS.

## Reporting

Report a security problem privately to the repository owner through GitHub, not in a public issue.
