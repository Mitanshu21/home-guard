"""PostgreSQL access: read cameras and zones, write events. Alert delivery is the API's job (outbox pattern)."""

import json
import logging
import threading
from collections.abc import Iterable
from dataclasses import dataclass

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from .autozones import box_iou
from .media import zones_from_json
from .rules import Detection, Event, Zone
from .secrets import open_secret

log = logging.getLogger(__name__)
NOTIFY_BYTES = 7900  # PostgreSQL allows 8000 in one message


@dataclass(frozen=True)
class CameraConfig:
    id: str
    name: str
    source: str
    fps: float
    zones: tuple[Zone, ...]
    any_zones: bool = True  # including disabled ones
    scan_requested: bool = False
    scanned_at: float | None = None  # unix time of the last automatic zone scan
    off: tuple[Zone, ...] = ()  # switched-off zones: followed as well, so they are right when switched on again

    def same_stream(self, other: "CameraConfig") -> bool:
        """Whether the open video connection still fits. Reconnecting can take 10 s, waiting for a full picture."""
        return (self.id, self.name, self.source, self.fps) == (other.id, other.name, other.source, other.fps)


class Store:
    def __init__(self, url: str, secrets_key: str | None = None):
        self._key = secrets_key
        self._conn = psycopg.connect(url, autocommit=True, row_factory=dict_row)
        self._lock = threading.Lock()  # one connection shared by worker threads; volume is a few writes a minute

    def _one(self, sql: str, params: tuple = ()) -> dict | None:
        with self._lock:
            return self._conn.execute(sql, params).fetchone()

    def revision(self) -> int:
        row = self._one("select revision from config_revision")
        return int(row["revision"]) if row else 0

    def cameras(self) -> list[CameraConfig]:
        with self._lock:
            rows = self._conn.execute(
                """select c.id::text, c.name, c.source, c.fps, c.scan_requested,
                          extract(epoch from c.zones_scanned_at)::float as scanned_at, count(z.id) > 0 as any_zones,
                          coalesce(json_agg(json_build_object(
                            'id', z.id::text, 'name', z.name, 'kind', z.kind, 'points', z.points,
                            'subjects', z.subjects, 'dwell_s', z.dwell_s, 'min_overlap', z.min_overlap,
                            'min_motion', z.min_motion, 'cooldown_s', z.cooldown_s,
                            'drawn_at', extract(epoch from z.drawn_at)::float, 'enabled', z.enabled) order by z.name)
                            filter (where z.id is not null), '[]') as zones
                   from cameras c left join zones z on z.camera_id = c.id
                   where c.enabled group by c.id order by c.name"""
            ).fetchall()
        cameras = []
        for r in rows:
            try:
                source = open_secret(r["source"], self._key)
            except Exception as e:  # noqa: BLE001 - wrong or missing key: skip this camera, keep the others running
                log.error(
                    "cannot decrypt camera source", extra={"camera": r["name"], "error": str(e) or type(e).__name__}
                )
                continue
            cameras.append(
                CameraConfig(
                    r["id"],
                    r["name"],
                    source,
                    r["fps"],
                    zones_from_json([z for z in r["zones"] if z["enabled"]]),
                    r["any_zones"],
                    r["scan_requested"],
                    r["scanned_at"],
                    zones_from_json([z for z in r["zones"] if not z["enabled"]]),
                )
            )
        return cameras

    def replace_auto_zones(self, camera_id: str, zones: list[dict], seen_at: float | None = None) -> int:
        """Swap the camera's enabled auto zones for new ones. Skip any that repeat a kept or switched-off zone.

        `seen_at` is the time of the still picture they were found in: by now the camera may look elsewhere.
        """
        with self._lock, self._conn.transaction():
            self._conn.execute("delete from zones where camera_id = %s and source = 'auto' and enabled", (camera_id,))
            kept = self._conn.execute("select kind, points from zones where camera_id = %s", (camera_id,)).fetchall()
            repeat = lambda z: any(k["kind"] == z["kind"] and box_iou(k["points"], z["points"]) > 0.5 for k in kept)  # noqa: E731
            fresh = [z for z in zones if not repeat(z)]
            taken = {r["name"] for r in self._conn.execute("select name from zones where camera_id = %s", (camera_id,))}
            for z in fresh:
                name = z["name"] if z["name"] not in taken else f"{z['name']} (auto)"
                self._conn.execute(
                    "insert into zones (camera_id, name, kind, points, subjects, source, drawn_at) "
                    "values (%s, %s, %s, %s, %s, 'auto', to_timestamp(%s))",
                    (camera_id, name, z["kind"], Jsonb(z["points"]), z["subjects"], seen_at),
                )
            self._conn.execute(
                "update cameras set zones_scanned_at = now(), scan_requested = false where id = %s", (camera_id,)
            )
        return len(fresh)

    def move_zones(self, camera_id: str, moved: dict[str, tuple[tuple, tuple]]) -> dict[str, tuple]:
        """Store where zones came to rest, {id: (stored, new)}. One the user edited meanwhile stays as edited."""
        done = {}
        with self._lock, self._conn.transaction():
            for id_, (before, now) in moved.items():
                row = self._conn.execute(
                    "update zones set points = %s, drawn_at = null where id = %s and camera_id = %s and points = %s "
                    "returning id",
                    (Jsonb(now), id_, camera_id, Jsonb(before)),
                ).fetchone()
                if row:
                    done[id_] = now
        return done

    def set_view_changed(self, camera_id: str, changed: bool) -> None:
        """Show or clear the dashboard's "check the zones" notice."""
        self._one(
            "update cameras set view_changed_at = case when %s then now() end "
            "where id = %s and (view_changed_at is not null) <> %s returning id",
            (changed, camera_id, changed),
        )

    def set_sound(self, camera_id: str, on: bool) -> None:
        """Tell the dashboard whether the camera sends sound."""
        self._one(
            "update cameras set has_sound = %s where id = %s and has_sound is distinct from %s returning id",
            (on, camera_id, on),
        )

    def publish_detections(
        self, camera_id: str, age_s: float, detections: list[Detection], alerts: list[str], zones: Iterable[Zone] = ()
    ) -> None:
        """Send one frame's boxes and zones to open dashboards, which draw them over the live video. Not stored."""
        boxes = [[d.subject, round(d.conf, 2), *(round(float(v), 4) for v in d.box)] for d in detections[:30]]
        data = {"age_ms": round(age_s * 1000), "boxes": boxes, "alerts": [a[:120] for a in alerts[:5]], "zones": []}
        body = json.dumps(data, separators=(",", ":"))
        room = NOTIFY_BYTES - len(camera_id) - len(body)
        items = []
        for z in zones:  # corners in 1/10000 to save space; the dashboard draws a zone left out where it is stored
            item = json.dumps(
                [z.id, int(z.lost), [round(v * 10000) for p in z.points for v in p]], separators=(",", ":")
            )
            room -= len(item) + 1
            if room >= 0:
                items.append(item)
        body = body[:-2] + ",".join(items) + "]}"
        self._one("select pg_notify('detections', %s)", (f"{camera_id} {body}",))

    def insert_event(self, camera_id: str, event: Event, note: str, snapshot: str, suppressed: bool) -> int:
        row = self._one(
            """insert into events (camera_id, zone_id, zone_name, kind, subject, severity, confidence, note,
                                   snapshot, status)
               values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s) returning id""",
            (
                camera_id,
                event.zone.id or None,
                event.zone.name,
                event.kind,
                event.subject,
                event.severity,
                event.conf,
                note,
                snapshot,
                "suppressed" if suppressed else "pending",
            ),
        )
        assert row is not None
        return int(row["id"])

    def attach_clip(self, event_id: int, clip: str) -> None:
        self._one("update events set clip = %s where id = %s returning id", (clip, event_id))
