-- Demo camera that plays the synthetic sample clip on a loop, with three zones. Safe to run twice.
insert into cameras (id, name, source, fps)
values ('00000000-0000-4000-8000-000000000001', 'Demo living room', '/samples/demo-room.mp4', 5)
on conflict (id) do nothing;

insert into zones (id, camera_id, name, kind, points) values
  ('00000000-0000-4000-8000-0000000000a1', '00000000-0000-4000-8000-000000000001', 'sofa', 'furniture',
   '[[0.031,0.47],[0.4375,0.47],[0.4375,0.96],[0.031,0.96]]'),
  ('00000000-0000-4000-8000-0000000000a2', '00000000-0000-4000-8000-000000000001', 'dining table', 'surface',
   '[[0.594,0.39],[0.922,0.39],[0.922,0.47],[0.594,0.47]]'),
  ('00000000-0000-4000-8000-0000000000a3', '00000000-0000-4000-8000-000000000001', 'stairs', 'danger',
   '[[0.86,0.82],[1.0,0.82],[1.0,1.0],[0.86,1.0]]')
on conflict (id) do nothing;
