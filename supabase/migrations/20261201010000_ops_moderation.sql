-- 운영팀 관리 기능: 기록 숨기기/되살리기, 기기 막기/해제.
-- 관리 권한 주기/빼기: update public.invite_codes set can_manage = true|false where label = '그룹 이름';
alter table public.invite_codes add column can_manage boolean not null default false;
update public.invite_codes set can_manage = true where label = '운영팀';

-- 누가(본인/운영팀) 왜 숨겼는지, 언제 바뀌었는지
-- 앱은 updated_at 기준으로 변경분을 받아, 숨김·되살림이 모든 기기에 반영된다.
alter table public.measurements
  add column deleted_by text check (deleted_by in ('self', 'ops')),
  add column hidden_reason text check (char_length(hidden_reason) <= 200),
  add column updated_at timestamptz not null default now();
create index measurements_updated_at_idx on public.measurements (updated_at);
grant select (updated_at) on public.measurements to anon, authenticated;

create or replace function public.touch_updated_at()
returns trigger language plpgsql set search_path = '' as $$
begin new.updated_at := now(); return new; end; $$;
create trigger measurements_touch before update on public.measurements
  for each row execute function public.touch_updated_at();

-- 본인 삭제도 누가 지웠는지 남긴다
create or replace function public.delete_my_measurement(p_id uuid, p_device_id uuid)
returns boolean
language sql
security definer
set search_path = ''
as $$
  with d as (
    update public.measurements
       set deleted_at = now(), deleted_by = 'self'
     where id = p_id and device_id = p_device_id and deleted_at is null
    returning 1
  )
  select exists (select 1 from d);
$$;

-- 막힌 기기 (기기 ID의 해시만 보관)
create table public.blocked_devices (
  device_hash text primary key,
  device_tag  text not null,
  reason      text check (char_length(reason) <= 200),
  created_at  timestamptz not null default now()
);
alter table public.blocked_devices enable row level security;
revoke all on public.blocked_devices from anon, authenticated;

create or replace function public.device_hash(p uuid)
returns text language sql immutable set search_path = '' as $$
  select encode(extensions.digest(p::text, 'sha256'), 'hex');
$$;

-- 막힌 기기에서 오는 새 기록은 거부
create or replace function public.reject_blocked_device()
returns trigger
language plpgsql
security definer
set search_path = ''
as $$
begin
  if new.device_id is not null
     and exists (select 1 from public.blocked_devices b where b.device_hash = public.device_hash(new.device_id)) then
    raise exception 'device blocked' using errcode = '42501', hint = '운영팀에 문의하세요.';
  end if;
  return new;
end;
$$;
revoke all on function public.reject_blocked_device() from public, anon, authenticated;
create trigger measurements_reject_blocked
  before insert on public.measurements
  for each row execute function public.reject_blocked_device();

-- 관리 권한 확인
create or replace function public.ops_can_manage(p_code text)
returns boolean language sql stable security definer set search_path = '' as $$
  select exists (select 1 from public.invite_codes c
                  where c.active and c.can_manage
                    and c.code_hash = encode(extensions.digest(upper(btrim(coalesce(p_code, ''))), 'sha256'), 'hex'));
$$;
revoke all on function public.ops_can_manage(text) from public, anon, authenticated;

-- 기록 숨기기 / 되살리기
create or replace function public.ops_set_hidden(p_code text, p_id uuid, p_hidden boolean, p_reason text default null)
returns boolean
language plpgsql
security definer
set search_path = ''
as $$
declare n int;
begin
  if not public.ops_can_manage(p_code) then raise exception 'not allowed' using errcode = '42501'; end if;
  if p_hidden then
    update public.measurements set deleted_at = now(), deleted_by = 'ops', hidden_reason = left(p_reason, 200)
     where id = p_id and deleted_at is null;
  else
    update public.measurements set deleted_at = null, deleted_by = null, hidden_reason = null
     where id = p_id and deleted_at is not null;
  end if;
  get diagnostics n = row_count;
  return n > 0;
end;
$$;

-- 기기 막기 / 해제 (기기 구분 번호로 지정). p_hide_all 이면 그 기기의 기록도 모두 숨긴다.
create or replace function public.ops_set_device_blocked(p_code text, p_device_tag text, p_blocked boolean,
                                                         p_reason text default null, p_hide_all boolean default false)
returns integer
language plpgsql
security definer
set search_path = ''
as $$
declare n int := 0;
begin
  if not public.ops_can_manage(p_code) then raise exception 'not allowed' using errcode = '42501'; end if;
  if p_blocked then
    insert into public.blocked_devices (device_hash, device_tag, reason)
      select distinct public.device_hash(m.device_id), p_device_tag, left(p_reason, 200)
        from public.measurements m
       where m.device_id is not null and left(public.device_hash(m.device_id), 6) = p_device_tag
      on conflict (device_hash) do nothing;
    get diagnostics n = row_count;
    if p_hide_all then
      update public.measurements m
         set deleted_at = now(), deleted_by = 'ops', hidden_reason = left(coalesce(p_reason, '기기 차단'), 200)
       where m.deleted_at is null and m.device_id is not null and left(public.device_hash(m.device_id), 6) = p_device_tag;
    end if;
  else
    delete from public.blocked_devices where device_tag = p_device_tag;
    get diagnostics n = row_count;
  end if;
  return n;
end;
$$;

revoke all on function public.ops_set_hidden(text, uuid, boolean, text) from public;
revoke all on function public.ops_set_device_blocked(text, text, boolean, text, boolean) from public;
grant execute on function public.ops_set_hidden(text, uuid, boolean, text) to anon, authenticated;
grant execute on function public.ops_set_device_blocked(text, text, boolean, text, boolean) to anon, authenticated;
comment on function public.ops_set_hidden(text, uuid, boolean, text) is
  '익명 호출을 의도적으로 허용한다. 관리 권한(can_manage)이 있는 초대 코드여야 동작한다.';
comment on function public.ops_set_device_blocked(text, text, boolean, text, boolean) is
  '익명 호출을 의도적으로 허용한다. 관리 권한(can_manage)이 있는 초대 코드여야 동작한다.';

-- 전체 보기에 숨김 정보와 기기 차단 여부를 더한다 (반환 형식이 바뀌어 다시 만든다)
drop function public.ops_list_measurements(text);
create function public.ops_list_measurements(p_code text)
returns table (
  id uuid, ramp_id text, operator text, line text, station text, kind text, location text,
  design_slope numeric, max_pct numeric, avg_pct numeric, readings jsonb,
  length_m numeric, width_m numeric, handrail text, memo text,
  lat double precision, lng double precision, loc_accuracy_m numeric, location_note text, photo_path text,
  measured_by text, invite_label text, device_tag text, device_blocked boolean,
  measured_at timestamptz, created_at timestamptz, deleted_at timestamptz, deleted_by text, hidden_reason text,
  app_version text
)
language plpgsql
stable
security definer
set search_path = ''
as $$
begin
  if not exists (
    select 1 from public.invite_codes c
     where c.active and c.can_view_all
       and c.code_hash = encode(extensions.digest(upper(btrim(coalesce(p_code, ''))), 'sha256'), 'hex')
  ) then
    raise exception 'not allowed' using errcode = '42501';
  end if;
  return query
    select m.id, m.ramp_id, m.operator, m.line, m.station, m.kind, m.location,
           m.design_slope, m.max_pct, m.avg_pct, m.readings,
           m.length_m, m.width_m, m.handrail, m.memo,
           m.lat, m.lng, m.loc_accuracy_m, m.location_note, m.photo_path,
           m.measured_by, m.invite_label,
           case when m.device_id is null then null else left(public.device_hash(m.device_id), 6) end,
           (m.device_id is not null and exists (select 1 from public.blocked_devices b where b.device_hash = public.device_hash(m.device_id))),
           m.measured_at, m.created_at, m.deleted_at, m.deleted_by, m.hidden_reason, m.app_version
      from public.measurements m
     order by m.created_at desc
     limit 5000;
end;
$$;
revoke all on function public.ops_list_measurements(text) from public;
grant execute on function public.ops_list_measurements(text) to anon, authenticated;
comment on function public.ops_list_measurements(text) is
  '익명 호출을 의도적으로 허용한다. 전체 보기 권한(can_view_all)이 있는 초대 코드여야 결과를 준다.';

-- invite_info 에 관리 권한도 알려 준다
create or replace function public.invite_info(p_code text)
returns json
language sql
stable
security definer
set search_path = ''
as $$
  select json_build_object('label', label, 'can_view_all', can_view_all, 'can_manage', can_manage)
    from public.invite_codes
   where active and code_hash = encode(extensions.digest(upper(btrim(coalesce(p_code, ''))), 'sha256'), 'hex');
$$;
