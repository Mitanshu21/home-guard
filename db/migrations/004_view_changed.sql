-- Set while a camera shows a different view from the one its zones were drawn on, and they could not be moved to match.
alter table cameras add column view_changed_at timestamptz;
