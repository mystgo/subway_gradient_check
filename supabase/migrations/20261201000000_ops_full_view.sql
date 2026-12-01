-- 운영팀 코드로는 비공개 정보(측정자 이름, 그룹, 삭제된 기록, 기기 구분 번호)까지 볼 수 있게 한다.
-- 권한 주기/빼기: update public.invite_codes set can_view_all = true|false where label = '그룹 이름';
alter table public.invite_codes add column can_view_all boolean not null default false;
update public.invite_codes set can_view_all = true where label = '운영팀';

-- 앱이 코드의 권한을 알기 위한 함수: {label, can_view_all} 또는 null
create or replace function public.invite_info(p_code text)
returns json
language sql
stable
security definer
set search_path = ''
as $$
  select json_build_object('label', label, 'can_view_all', can_view_all)
    from public.invite_codes
   where active and code_hash = encode(extensions.digest(upper(btrim(coalesce(p_code, ''))), 'sha256'), 'hex');
$$;
revoke all on function public.invite_info(text) from public;
grant execute on function public.invite_info(text) to anon, authenticated;
comment on function public.invite_info(text) is
  '익명 호출을 의도적으로 허용한다. 초대 코드가 유효하면 그룹 이름과 전체 보기 권한 여부를 돌려준다.';

-- 운영팀 전체 보기: 코드에 can_view_all 권한이 있어야 한다.
-- device_id 원문은 주지 않는다(그 기기인 척 삭제할 수 있으므로). 같은 기기 구분용 짧은 번호만 준다.
create or replace function public.ops_list_measurements(p_code text)
returns table (
  id uuid, ramp_id text, operator text, line text, station text, kind text, location text,
  design_slope numeric, max_pct numeric, avg_pct numeric, readings jsonb,
  length_m numeric, width_m numeric, handrail text, memo text,
  lat double precision, lng double precision, loc_accuracy_m numeric, location_note text, photo_path text,
  measured_by text, invite_label text, device_tag text,
  measured_at timestamptz, created_at timestamptz, deleted_at timestamptz, app_version text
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
           case when m.device_id is null then null
                else left(encode(extensions.digest(m.device_id::text, 'sha256'), 'hex'), 6) end,
           m.measured_at, m.created_at, m.deleted_at, m.app_version
      from public.measurements m
     order by m.created_at desc
     limit 5000;
end;
$$;
revoke all on function public.ops_list_measurements(text) from public;
grant execute on function public.ops_list_measurements(text) to anon, authenticated;
comment on function public.ops_list_measurements(text) is
  '익명 호출을 의도적으로 허용한다. 전체 보기 권한(can_view_all)이 있는 초대 코드여야 결과를 준다.';
