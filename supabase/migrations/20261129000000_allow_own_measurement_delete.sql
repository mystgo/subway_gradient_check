-- 자기 기기에서 올린 기록만 삭제할 수 있게 한다.
-- 실제로 지우지 않고 deleted_at 을 남겨, 다른 기기도 동기화 때 그 기록을 지운다.
alter table public.measurements add column deleted_at timestamptz;
create index measurements_deleted_at_idx on public.measurements (deleted_at) where deleted_at is not null;

-- 삭제된 기록도 id·deleted_at 은 조회되게 둔다 (다른 기기가 삭제를 알아내는 용도).
-- 앱은 deleted_at 이 있는 기록을 화면에 쓰지 않는다.
grant select (deleted_at) on public.measurements to anon, authenticated;

-- 삭제: 기록 ID와 그 기록을 올린 기기 ID가 둘 다 맞아야 한다.
-- device_id 는 공개 조회가 막혀 있으므로, 올린 기기만 알고 있다.
-- 익명 호출을 의도적으로 허용하는 SECURITY DEFINER 함수다 (Supabase 보안 점검에 경고로 표시됨).
create or replace function public.delete_my_measurement(p_id uuid, p_device_id uuid)
returns boolean
language sql
security definer
set search_path = ''
as $$
  with d as (
    update public.measurements
       set deleted_at = now()
     where id = p_id and device_id = p_device_id and deleted_at is null
    returning 1
  )
  select exists (select 1 from d);
$$;

revoke all on function public.delete_my_measurement(uuid, uuid) from public;
grant execute on function public.delete_my_measurement(uuid, uuid) to anon, authenticated;

comment on function public.delete_my_measurement(uuid, uuid) is
  '익명 호출을 의도적으로 허용한다. 기록 ID와 그 기록을 올린 기기 ID(비공개 열)가 둘 다 맞아야 삭제 표시가 된다.';
