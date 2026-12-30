-- Whether the camera sends sound, as the detector last found it. Null: not known yet.
alter table cameras add column has_sound boolean;
