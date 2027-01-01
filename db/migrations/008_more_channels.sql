alter table channels drop constraint channels_kind_check;
alter table channels add constraint channels_kind_check
  check (kind in ('ntfy', 'telegram', 'discord', 'slack', 'email', 'webhook'));
