-- Zones found by the detector are marked 'auto'; a person's zone, or an auto zone they kept, is 'manual'.
alter table zones add column source text not null default 'manual' check (source in ('manual', 'auto'));
alter table cameras
  add column zones_scanned_at timestamptz,
  add column scan_requested boolean not null default false;
