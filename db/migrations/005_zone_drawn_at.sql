-- When the still picture a zone was drawn on was taken. The camera may have moved since, so the detector looks up that
-- picture and finds the zone's place in the current one.
alter table zones add column drawn_at timestamptz;
