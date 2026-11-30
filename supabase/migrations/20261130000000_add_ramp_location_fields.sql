-- 측정할 때 경사로의 정확한 위치를 남긴다: GPS 좌표, 정확도, 찾아가는 설명, 사진.
alter table public.measurements
  add column lat double precision check (lat between 33 and 39),
  add column lng double precision check (lng between 124 and 132),
  add column loc_accuracy_m numeric check (loc_accuracy_m between 0 and 10000),
  add column location_note text not null default '' check (char_length(location_note) <= 300),
  add column photo_path text check (photo_path is null or photo_path ~ '^[0-9a-f-]{36}\.jpg$');

grant select (lat, lng, loc_accuracy_m, location_note, photo_path) on public.measurements to anon, authenticated;

-- 사진 저장소: 공개 읽기, JPEG만, 3MB 이하
insert into storage.buckets (id, name, public, file_size_limit, allowed_mime_types)
values ('ramp-photos', 'ramp-photos', true, 3145728, array['image/jpeg'])
on conflict (id) do nothing;

-- 누구나 올릴 수 있지만 파일 이름은 "기록ID.jpg" 형식만 허용. 덮어쓰기·삭제 정책은 두지 않는다.
create policy "anyone can upload ramp photos" on storage.objects
  for insert to anon, authenticated
  with check (bucket_id = 'ramp-photos' and name ~ '^[0-9a-f-]{36}\.jpg$');
