create extension if not exists pgcrypto;

create table users (
  id uuid primary key default gen_random_uuid(),
  email text not null unique,
  password_hash text not null,
  created_at timestamptz not null default now()
);

create table cameras (
  id uuid primary key default gen_random_uuid(),
  name text not null,
  source text not null,                 -- RTSP URL, or a video file path for demos
  fps real not null default 5 check (fps > 0 and fps <= 30),
  enabled boolean not null default true,
  created_at timestamptz not null default now()
);

create table zones (
  id uuid primary key default gen_random_uuid(),
  camera_id uuid not null references cameras on delete cascade,
  name text not null,
  kind text not null check (kind in ('furniture', 'surface', 'danger')),
  points jsonb not null,                -- [[x, y], ...] as fractions of width/height
  subjects text[] not null default '{pet,baby}',
  dwell_s real,                         -- null = default for the kind
  min_overlap real not null default 0.3,
  min_motion real not null default 0.02,
  cooldown_s real not null default 60,
  enabled boolean not null default true
);

create table channels (
  id uuid primary key default gen_random_uuid(),
  name text not null,
  kind text not null check (kind in ('ntfy', 'telegram', 'webhook')),
  config jsonb not null,
  min_severity text not null default 'warning' check (min_severity in ('warning', 'critical')),
  enabled boolean not null default true,
  created_at timestamptz not null default now()
);

create table events (
  id bigserial primary key,
  camera_id uuid not null references cameras on delete cascade,
  zone_id uuid references zones on delete set null,
  zone_name text not null,
  kind text not null,
  subject text not null,
  severity text not null check (severity in ('warning', 'critical')),
  confidence real not null,
  note text not null default '',
  snapshot text,
  clip text,
  status text not null default 'pending' check (status in ('pending', 'sent', 'failed', 'suppressed')),
  attempts int not null default 0,
  next_attempt_at timestamptz not null default now(),
  last_error text,
  acknowledged_at timestamptz,
  created_at timestamptz not null default now()
);
create index events_created_idx on events (created_at desc);
create index events_due_idx on events (next_attempt_at) where status = 'pending';

create table deliveries (
  event_id bigint not null references events on delete cascade,
  channel_id uuid not null references channels on delete cascade,
  sent_at timestamptz not null default now(),
  primary key (event_id, channel_id)    -- a retry never re-sends to a channel that already succeeded
);

-- Wake the notifier the moment an event lands.
create function notify_event() returns trigger language plpgsql as $$
begin perform pg_notify('events', new.id::text); return new; end $$;
create trigger events_notify after insert on events for each row execute function notify_event();

-- Detector reloads cameras and zones when this number changes.
create table config_revision (id boolean primary key default true check (id), revision bigint not null);
insert into config_revision values (true, 1);
create function bump_revision() returns trigger language plpgsql as $$
begin update config_revision set revision = revision + 1; return null; end $$;
create trigger cameras_revision after insert or update or delete on cameras for each statement execute function bump_revision();
create trigger zones_revision after insert or update or delete on zones for each statement execute function bump_revision();
