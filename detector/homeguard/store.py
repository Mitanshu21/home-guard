"""PostgreSQL access: read cameras and zones, write events. Alert delivery is the API's job (outbox pattern)."""

import logging
import threading
from dataclasses import dataclass

import psycopg
from psycopg.rows import dict_row

from .media import zones_from_json
from .rules import Event, Zone
from .secrets import open_secret

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class CameraConfig:
    id: str
    name: str
    source: str
    fps: float
    zones: tuple[Zone, ...]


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
                """select c.id::text, c.name, c.source, c.fps,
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
            cameras.append(CameraConfig(r["id"], r["name"], source, r["fps"], zones_from_json(r["zones"])))
        return cameras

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
