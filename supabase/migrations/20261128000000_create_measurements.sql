-- Supabase 프로젝트 subway-gradient-check (ap-northeast-2)에 적용한 스키마.
-- 현장 측정 기록. 앱(익명 사용자)은 추가와 공개 열 조회만 할 수 있다.
create table public.measurements (
  id            uuid primary key,                       -- 앱에서 만든 기록 ID (중복 전송 방지)
  ramp_id       text not null check (char_length(ramp_id) between 1 and 200),
  operator      text not null check (char_length(operator) <= 50),
  line          text not null check (char_length(line) <= 50),
  station       text not null check (char_length(station) <= 50),
  kind          text not null check (char_length(kind) <= 50),
  location      text not null check (char_length(location) <= 200),
  design_slope  numeric check (design_slope between 0 and 100),
  max_pct       numeric not null check (max_pct between 0 and 100),
  avg_pct       numeric not null check (avg_pct between 0 and 100),
  readings      jsonb not null check (jsonb_typeof(readings) = 'array' and jsonb_array_length(readings) between 1 and 50),
  length_m      numeric check (length_m between 0 and 1000),
  width_m       numeric check (width_m between 0 and 50),
  handrail      text check (handrail in ('both', 'one', 'none')),
  memo          text not null default '' check (char_length(memo) <= 1000),
  measured_by   text not null default '' check (char_length(measured_by) <= 50),   -- 비공개
  device_id     uuid,                                                              -- 비공개
  custom_ramp   jsonb check (custom_ramp is null or (jsonb_typeof(custom_ramp) = 'object' and pg_column_size(custom_ramp) <= 2000)),
  measured_at   timestamptz not null check (measured_at <= now() + interval '1 day'),
  app_version   text not null default '' check (char_length(app_version) <= 20),
  created_at    timestamptz not null default now()
);

create index measurements_created_at_idx on public.measurements (created_at);
create index measurements_ramp_id_idx on public.measurements (ramp_id);

alter table public.measurements enable row level security;

-- Supabase 기본 권한을 걷어내고 필요한 것만 다시 준다.
revoke all on public.measurements from anon, authenticated;

-- 추가: 모든 열 허용
grant insert on public.measurements to anon, authenticated;
create policy "anyone can add measurements" on public.measurements
  for insert to anon, authenticated with check (true);

-- 조회: 측정자 이름·기기 ID를 뺀 열만 허용
grant select (id, ramp_id, operator, line, station, kind, location, design_slope, max_pct, avg_pct,
              readings, length_m, width_m, handrail, memo, custom_ramp, measured_at, app_version, created_at)
  on public.measurements to anon, authenticated;
create policy "anyone can read measurements" on public.measurements
  for select to anon, authenticated using (true);

-- 수정·삭제는 정책이 없으므로 불가 (관리자는 대시보드에서 처리)
