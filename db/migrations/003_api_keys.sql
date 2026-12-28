-- Keys for machine clients (an NVR, a vendor's cloud). Only a SHA-256 of each key is stored; the key is shown once.
create table api_keys (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references users on delete cascade,
  name text not null,
  prefix text not null,               -- first characters, so a person can tell keys apart
  hash text not null unique,
  created_at timestamptz not null default now(),
  last_used_at timestamptz
);
