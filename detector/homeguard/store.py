"""PostgreSQL access: read cameras and zones, write events. Alert delivery is the API's job (outbox pattern)."""

import logging
import threading
from dataclasses import dataclass

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from .media import zones_from_json
from .rules import Event, Zone
from .secrets import open_secret

log = logging.getLogger(__name__)


def box_iou(a: list, b: list) -> float:
    """Overlap of two polygons' bounding boxes: enough to spot the same sofa found twice."""
    ax, ay = [p[0] for p in a], [p[1] for p in a]
    bx, by = [p[0] for p in b], [p[1] for p in b]
    ax1, ay1, ax2, ay2 = min(ax), min(ay), max(ax), max(ay)
    bx1, by1, bx2, by2 = min(bx), min(by), max(bx), max(by)
    inter = max(0.0, min(ax2, bx2) - max(ax1, bx1)) * max(0.0, min(ay2, by2) - max(ay1, by1))
    union = (ax2 - ax1) * (ay2 - ay1) + (bx2 - bx1) * (by2 - by1) - inter
    return inter / union if union > 0 else 0.0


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
                            'min_motion', z.min_motion, 'cooldown_s', z.cooldown_s) order by z.name)
                            filter (where z.id is not null and z.enabled), '[]') as zones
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
                    zones_from_json(r["zones"]),
                    r["any_zones"],
                    r["scan_requested"],
                    r["scanned_at"],
                )
            )
        return cameras

    def replace_auto_zones(self, camera_id: str, zones: list[dict]) -> int:
        """Swap the camera's enabled auto zones for new ones. Skip any that repeat a kept or switched-off zone."""
        with self._lock, self._conn.transaction():
            self._conn.execute("delete from zones where camera_id = %s and source = 'auto' and enabled", (camera_id,))
            kept = self._conn.execute("select kind, points from zones where camera_id = %s", (camera_id,)).fetchall()
            repeat = lambda z: any(k["kind"] == z["kind"] and box_iou(k["points"], z["points"]) > 0.5 for k in kept)  # noqa: E731
            fresh = [z for z in zones if not repeat(z)]
            taken = {r["name"] for r in self._conn.execute("select name from zones where camera_id = %s", (camera_id,))}
            for z in fresh:
                name = z["name"] if z["name"] not in taken else f"{z['name']} (auto)"
                self._conn.execute(
                    "insert into zones (camera_id, name, kind, points, source) values (%s, %s, %s, %s, 'auto')",
                    (camera_id, name, z["kind"], Jsonb(z["points"])),
                )
            self._conn.execute(
                "update cameras set zones_scanned_at = now(), scan_requested = false where id = %s", (camera_id,)
            )
        return len(fresh)

    def insert_event(self, camera_id: str, event: Event, note: str, snapshot: str, suppressed: bool) -> int:
        row = self._one(
            """insert into events (camera_id, zone_id, zone_name, kind, subject, severity, confidence, note,
                                   snapshot, status)
               values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s) returning id""",
            (
                camera_id,
                event.zone.id,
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
