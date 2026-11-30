-- 서버에 기록을 올리려면 초대 코드가 필요하다. (조회는 계속 누구나 가능)
-- 코드는 원문 대신 SHA-256 해시로만 보관한다. 코드 발급은 관리자가 SQL로 한다:
--   insert into public.invite_codes (code_hash, label)
--   values (encode(extensions.digest('XXXX-XXXX-XXXX', 'sha256'), 'hex'), '그룹 이름');
-- 코드 끄기: update public.invite_codes set active = false where label = '그룹 이름';
create table public.invite_codes (
  code_hash  text primary key,
  label      text not null check (char_length(label) <= 50),
  active     boolean not null default true,
  created_at timestamptz not null default now()
);
alter table public.invite_codes enable row level security;
revoke all on public.invite_codes from anon, authenticated;   -- 정책 없음: 앱에서 직접 접근 불가

-- 기록에는 코드 원문이 아니라 어느 그룹 코드로 올렸는지(label)만 남긴다. 비공개 열.
alter table public.measurements add column invite_label text;

create or replace function public.invite_label_for(p_code text)
returns text
language sql
stable
security definer
set search_path = ''
as $$
  select label from public.invite_codes
   where active and code_hash = encode(extensions.digest(upper(btrim(coalesce(p_code, ''))), 'sha256'), 'hex');
$$;
revoke all on function public.invite_label_for(text) from public, anon, authenticated;

-- 앱이 코드를 미리 확인할 때 쓰는 함수: 맞으면 그룹 이름, 틀리면 null
create or replace function public.check_invite(p_code text)
returns text
language sql
stable
security definer
set search_path = ''
as $$ select public.invite_label_for(p_code); $$;
revoke all on function public.check_invite(text) from public;
grant execute on function public.check_invite(text) to anon, authenticated;
comment on function public.check_invite(text) is
  '익명 호출을 의도적으로 허용한다. 초대 코드가 유효하면 그룹 이름을 돌려준다. 코드는 무작위 12자리라 추측이 어렵다.';

-- 앱(anon/authenticated)이 올리는 기록은 요청 헤더 x-invite-code 의 초대 코드가 유효해야 한다.
-- 호출자 권한(SECURITY INVOKER)으로 돌아야 current_user 로 앱 요청을 알아볼 수 있다.
create or replace function public.require_invite_on_insert()
returns trigger
language plpgsql
security invoker
set search_path = ''
as $$
declare
  v_label text;
begin
  if current_user not in ('anon', 'authenticated') then
    return new;                                   -- 관리자 작업은 통과
  end if;
  v_label := public.check_invite(
    (coalesce(nullif(current_setting('request.headers', true), ''), '{}')::json) ->> 'x-invite-code');
  if v_label is null then
    raise exception 'invalid invite code' using errcode = '42501', hint = '초대 코드를 확인하세요.';
  end if;
  new.invite_label := v_label;
  return new;
end;
$$;
grant execute on function public.require_invite_on_insert() to anon, authenticated;

create trigger measurements_require_invite
  before insert on public.measurements
  for each row execute function public.require_invite_on_insert();

-- 사진은 이미 서버에 올라간(=초대 코드가 확인된) 기록의 사진만 올릴 수 있다.
drop policy "anyone can upload ramp photos" on storage.objects;
create policy "photos for invited measurements" on storage.objects
  for insert to anon, authenticated
  with check (
    bucket_id = 'ramp-photos'
    and name ~ '^[0-9a-f-]{36}\.jpg$'
    and exists (
      select 1 from public.measurements m
       where m.photo_path = name and m.deleted_at is null and m.created_at > now() - interval '7 days'
    )
  );
