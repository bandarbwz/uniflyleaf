-- LOCAL ONLY. Apply after guest retention and both export migrations. No scheduler.
begin;
-- No Auth FK: a minimal recovery receipt must survive Auth deletion. No content/email.
create table public.handbook_account_deletions (
 id uuid primary key default gen_random_uuid(), owner_id uuid,
 previous_session uuid, verified_session uuid,
 created_at timestamptz not null default clock_timestamp(),
 expires_at timestamptz not null default clock_timestamp()+interval '5 minutes',
 status text not null default 'verifying' check(status in ('verifying','expired','pending','completed')),
 receipt_hash bytea, confirmed_at timestamptz, completed_at timestamptz,
 lease_id uuid, lease_until timestamptz, attempts integer not null default 0,
 last_result text check(last_result in ('retry','storage_blocked','dependency_blocked')),
 check(status<>'completed' or (owner_id is null and previous_session is null and verified_session is null))
);
create index deletion_owner_time on public.handbook_account_deletions(owner_id,created_at);
create unique index deletion_one_pending on public.handbook_account_deletions(owner_id) where status='pending';
alter table public.handbook_account_deletions enable row level security;
revoke all on public.handbook_account_deletions from public,anon,authenticated;

create function public.begin_account_deletion() returns jsonb
language plpgsql security definer set search_path='' as $$
declare uid uuid:=auth.uid(); sid uuid:=nullif(auth.jwt()->>'session_id','')::uuid; op public.handbook_account_deletions; methods jsonb;
begin
 if uid is null or public.is_guest_user() or not exists(select 1 from auth.sessions where id=sid and user_id=uid) then
  raise sqlstate 'PT401' using message='A current registered session is required'; end if;
 perform pg_advisory_xact_lock(hashtextextended(uid::text,73004));
 if exists(select 1 from public.handbook_account_deletions where owner_id=uid and status='pending') then
  raise sqlstate 'PT409' using message='Deletion already pending; resume the existing operation'; end if;
 if (select count(*) from public.handbook_account_deletions where owner_id=uid and created_at>clock_timestamp()-interval '1 hour')>=3 then
  raise sqlstate 'PT429' using message='Deletion verification limit reached'; end if;
 update public.handbook_account_deletions set status='expired',previous_session=null where owner_id=uid and status='verifying';
 select jsonb_build_object('password',coalesce(encrypted_password,'')<>'','google',exists(select 1 from auth.identities where user_id=uid and provider='google'))
 into methods from auth.users where id=uid;
 if methods is null then raise sqlstate 'PT401' using message='Account unavailable'; end if;
 insert into public.handbook_account_deletions(owner_id,previous_session) values(uid,sid) returning * into op;
 return jsonb_build_object('operation_id',op.id,'expires_at',op.expires_at,'methods',methods);
end; $$;

create function public.confirm_account_deletion(operation_id uuid, receipt text, confirmation text) returns jsonb
language plpgsql security definer set search_path='' as $$
declare uid uuid:=auth.uid(); sid uuid:=nullif(auth.jwt()->>'session_id','')::uuid; op public.handbook_account_deletions; proof boolean;
begin
 if uid is null or public.is_guest_user() then raise sqlstate 'PT401' using message='Registered session required'; end if;
 if receipt is null or receipt !~ '^[0-9a-f]{64}$' or confirmation is distinct from 'DELETE' then
  raise sqlstate 'PT400' using message='Explicit DELETE confirmation and a valid recovery receipt are required'; end if;
 perform pg_advisory_xact_lock(hashtextextended(uid::text,73004));
 select * into op from public.handbook_account_deletions where id=operation_id and owner_id=uid for update;
 if not found then raise sqlstate 'PT403' using message='Deletion verification unavailable'; end if;
 if op.status='pending' and op.verified_session=sid and op.receipt_hash=sha256(convert_to(receipt,'UTF8')) then
  return jsonb_build_object('status','pending'); end if;
 if op.status<>'verifying' or op.expires_at<=clock_timestamp() or sid is null or sid=op.previous_session
  or not exists(select 1 from auth.sessions where id=sid and user_id=uid and created_at>=op.created_at) then
  raise sqlstate 'PT403' using message='Fresh sign-in to the same account is required'; end if;
 select exists(select 1 from jsonb_array_elements(case when jsonb_typeof(auth.jwt()->'amr')='array' then auth.jwt()->'amr' else '[]'::jsonb end) a
  where jsonb_typeof(a->'timestamp')='number' and a->>'timestamp' ~ '^[0-9]{1,12}$'
  and case when a->>'timestamp' ~ '^[0-9]{1,12}$' then (a->>'timestamp')::bigint else 0 end
   between floor(extract(epoch from op.created_at)) and floor(extract(epoch from clock_timestamp()))+5
  and (a->>'method'='password' or (a->>'method'='oauth' and auth.jwt()->'app_metadata'->>'provider'='google'
   and exists(select 1 from auth.identities where user_id=uid and provider='google')))) into proof;
 if not proof then raise sqlstate 'PT403' using message='Recent password or Google authentication required'; end if;
 update public.handbook_account_deletions set status='pending',verified_session=sid,receipt_hash=sha256(convert_to(receipt,'UTF8')),
 confirmed_at=clock_timestamp(),expires_at=clock_timestamp()+interval '24 hours' where id=op.id;
 return jsonb_build_object('status','pending');
end; $$;

-- Serialize every application write against final confirmation, including direct REST/RPC writes.
-- DELETE remains allowed for Auth cascades; user roles have only existing ownership permissions.
create function public.guard_account_deletion_write() returns trigger
language plpgsql security definer set search_path='' as $$
declare row_data jsonb:=to_jsonb(NEW); old_data jsonb; uid uuid; previous_uid uuid;
begin
 if TG_OP='UPDATE' then old_data:=to_jsonb(OLD); end if;
 -- Existing retention may only erase already-expired guest content, even if the owner
 -- has a pending deletion. It cannot restore content, alter completion or reset controls.
 if TG_TABLE_NAME='handbook_guest_trials' and TG_OP='UPDATE' then
  if (old_data->>'completed')::boolean and (old_data->>'completed_at')::timestamptz<=clock_timestamp()-interval '720 hours'
   and row_data->>'question' is null and row_data->>'answer' is null and row_data->>'content_deleted_at' is not null
   and (row_data-array['question','answer','content_deleted_at'])=(old_data-array['question','answer','content_deleted_at']) then return NEW; end if;
 end if;
 if TG_TABLE_SCHEMA='storage' then
  -- Storage service actors remain outside browser JWT policy; authenticated uploads share the write fence.
  uid:=auth.uid();
 elsif TG_TABLE_NAME in ('handbook_turns','chat_feedback') then
  select owner_id into uid from public.handbook_chats where id=(row_data->>'chat_id')::uuid;
  select owner_id into previous_uid from public.handbook_chats where id=(old_data->>'chat_id')::uuid;
 elsif TG_TABLE_NAME='handbook_export_part_receipts' then
  select owner_id into uid from public.handbook_multipart_exports where id=(row_data->>'export_id')::uuid;
  select owner_id into previous_uid from public.handbook_multipart_exports where id=(old_data->>'export_id')::uuid;
 else
  uid:=coalesce(row_data->>'owner_id',row_data->>'student')::uuid;
  previous_uid:=coalesce(old_data->>'owner_id',old_data->>'student')::uuid;
 end if;
 for uid in select distinct x from unnest(array[uid,previous_uid]) x where x is not null order by x loop
  perform pg_advisory_xact_lock(hashtextextended(uid::text,73004));
  if not exists(select 1 from auth.users where id=uid) or exists(select 1 from public.handbook_account_deletions where owner_id=uid and status='pending') then
   raise sqlstate 'PT409' using message='Account deletion is pending or account unavailable'; end if;
 end loop;
 return NEW;
end; $$;
do $$declare name text;begin
 foreach name in array array['handbook_chats','handbook_turns','chat_feedback','student_profiles','university_submissions','handbook_daily_usage','handbook_guest_trials','handbook_export_tickets','handbook_multipart_exports','handbook_export_part_receipts'] loop
 execute format('create trigger account_deletion_write before insert or update on public.%I for each row execute function public.guard_account_deletion_write()',name);
 end loop;
end $$;

create function public.account_identity_exists() returns boolean
language sql stable security definer set search_path='' as $$
 select exists(select 1 from auth.users where id=auth.uid());
$$;

-- Also close direct JWT reads after Auth removal. Existing permissive ownership policies stay intact.
-- A restrictive policy composes with all existing policies rather than granting additional access.
do $$declare name text;begin
 foreach name in array array['handbook_chats','handbook_turns','chat_feedback','student_profiles','university_submissions','handbook_daily_usage','handbook_guest_trials'] loop
 execute format('create policy live_account_required on public.%I as restrictive for all to authenticated using (public.account_identity_exists()) with check (public.account_identity_exists())',name);
 end loop;
end $$;

-- Storage is managed by Supabase. The hosted migration role can attach the write
-- fence with TRIGGER privilege, but CREATE POLICY needs table ownership privileges.
do $$declare storage_table regclass:=to_regclass('storage.objects');begin
 if storage_table is null then return; end if;
 create trigger account_deletion_write before insert or update on storage.objects
  for each row execute function public.guard_account_deletion_write();
 if exists(select 1 from pg_class where oid=storage_table and pg_has_role(relowner,'USAGE')) then
  create policy live_account_required on storage.objects as restrictive for all to authenticated
   using(public.account_identity_exists()) with check(public.account_identity_exists());
 else
  raise notice 'Storage live-account policy requires the Storage owner; account deletion stays unavailable';
 end if;
end; $$;

-- A trigger cannot guard reads. Verify the exact restrictive policy and active
-- write fence before enabling or authorizing deletion. Add no permissive policy.
create function public.account_deletion_storage_ready() returns boolean
language sql stable set search_path='' as $$
 select exists(
  select 1 from pg_catalog.pg_class c
  join pg_catalog.pg_policy p on p.polrelid=c.oid
  join pg_catalog.pg_trigger t on t.tgrelid=c.oid
  where c.oid=to_regclass('storage.objects') and c.relrowsecurity
   and p.polname='live_account_required' and not p.polpermissive and p.polcmd='*'
   and p.polroles=array[to_regrole('authenticated')::oid]
   and pg_get_expr(p.polqual,c.oid)='public.account_identity_exists()'
   and pg_get_expr(p.polwithcheck,c.oid)='public.account_identity_exists()'
   and t.tgname='account_deletion_write' and t.tgenabled in ('O','A') and t.tgqual is null
   and t.tgfoid='public.guard_account_deletion_write()'::regprocedure
   and t.tgtype=(1 | 2 | 4 | 16) -- row-level BEFORE INSERT OR UPDATE
 );
$$;

-- Acquire the same account fence BEFORE any export ticket/version/session row locks.
-- Keep the existing export implementation and proofs unchanged behind private entry wrappers.
create function public.lock_account_for_sensitive_operation() returns void
language plpgsql security definer set search_path='' as $$
declare uid uuid:=auth.uid();
begin
 if uid is null or public.is_guest_user() then raise sqlstate 'PT401' using message='Registered session required'; end if;
 perform pg_advisory_xact_lock(hashtextextended(uid::text,73004));
 if not exists(select 1 from auth.users where id=uid) then raise sqlstate 'PT401' using message='Account unavailable'; end if;
 if exists(select 1 from public.handbook_account_deletions where owner_id=uid and status='pending') then
 raise sqlstate 'PT409' using message='Account deletion is pending'; end if;
end; $$;
alter function public.begin_handbook_export() rename to begin_handbook_export_before_deletion;
alter function public.download_handbook_export(uuid) rename to download_handbook_export_before_deletion;
alter function public.checked_handbook_multipart(uuid) rename to checked_handbook_multipart_before_deletion;
create function public.begin_handbook_export() returns jsonb
language plpgsql security definer set search_path='' as $$begin
 perform public.lock_account_for_sensitive_operation();return public.begin_handbook_export_before_deletion();
end; $$;
create function public.download_handbook_export(challenge_id uuid) returns jsonb
language plpgsql security definer set search_path='' as $$begin
 perform public.lock_account_for_sensitive_operation();return public.download_handbook_export_before_deletion(challenge_id);
end; $$;
create function public.checked_handbook_multipart(export_id uuid) returns public.handbook_multipart_exports
language plpgsql security definer set search_path='' as $$begin
 perform public.lock_account_for_sensitive_operation();return public.checked_handbook_multipart_before_deletion(export_id);
end; $$;
revoke all on function public.lock_account_for_sensitive_operation(),public.begin_handbook_export_before_deletion(),public.download_handbook_export_before_deletion(uuid),public.checked_handbook_multipart_before_deletion(uuid),public.begin_handbook_export(),public.download_handbook_export(uuid),public.checked_handbook_multipart(uuid) from public,anon,authenticated;
grant execute on function public.begin_handbook_export(),public.download_handbook_export(uuid) to authenticated;
do $$begin if exists(select 1 from pg_roles where rolname='service_role') then
 revoke all on function public.lock_account_for_sensitive_operation(),public.begin_handbook_export_before_deletion(),public.download_handbook_export_before_deletion(uuid),public.checked_handbook_multipart_before_deletion(uuid),public.begin_handbook_export(),public.download_handbook_export(uuid),public.checked_handbook_multipart(uuid) from service_role;
end if;end $$;

-- Narrow administrative RPCs. A browser role cannot execute them or read the operation table.
create function public.claim_account_deletion(operation_id uuid, receipt text) returns jsonb
language plpgsql security definer set search_path='' as $$
declare op public.handbook_account_deletions; fence uuid; objects_exist boolean;
begin
 select * into op from public.handbook_account_deletions where id=operation_id for update;
 if not found or receipt is null or receipt !~ '^[0-9a-f]{64}$' or op.receipt_hash is distinct from sha256(convert_to(receipt,'UTF8'))
  or op.expires_at<=clock_timestamp() or op.status not in ('pending','completed') then
  raise sqlstate 'PT403' using message='Recovery receipt unavailable'; end if;
 if op.status='completed' then return jsonb_build_object('status','completed'); end if;
 if op.lease_until>clock_timestamp() then return jsonb_build_object('status','pending'); end if;
 -- App uploads currently live in bytea columns, not Storage. Unexpected objects require review;
 -- never delete shared/unknown objects or mutate Storage metadata with SQL.
 if not public.account_deletion_storage_ready() then
  update public.handbook_account_deletions set last_result='dependency_blocked' where id=op.id;
  return jsonb_build_object('status','blocked','reason','dependency_blocked');
 end if;
 execute 'select exists(select 1 from storage.objects o where coalesce(nullif(to_jsonb(o)->>''owner_id'',''''),to_jsonb(o)->>''owner'')=$1)' into objects_exist using op.owner_id::text;
 if objects_exist then
  update public.handbook_account_deletions set last_result='storage_blocked' where id=op.id;
  return jsonb_build_object('status','blocked','reason','storage_blocked');
 end if;
 fence:=gen_random_uuid();
 update public.handbook_account_deletions set lease_id=fence,lease_until=clock_timestamp()+interval '90 seconds',attempts=attempts+1,last_result=null where id=op.id;
 return jsonb_build_object('status','claimed','owner_id',op.owner_id,'lease_id',fence);
end; $$;

create function public.finish_account_deletion(operation_id uuid, receipt text, fence uuid, failed boolean default false) returns jsonb
language plpgsql security definer set search_path='' as $$
declare op public.handbook_account_deletions; remaining boolean; objects_exist boolean;
begin
 select * into op from public.handbook_account_deletions where id=operation_id for update;
 if not found or receipt is null or op.receipt_hash is distinct from sha256(convert_to(receipt,'UTF8')) or op.expires_at<=clock_timestamp() then
  raise sqlstate 'PT403' using message='Recovery receipt unavailable'; end if;
 if op.status='completed' then return jsonb_build_object('status','completed'); end if;
 if op.status<>'pending' or op.lease_id is distinct from fence then raise sqlstate 'PT409' using message='Deletion lease changed'; end if;
 -- Auth cascades atomically remove FK dependants; verify the known inventory as well.
 remaining:=exists(select 1 from auth.users where id=op.owner_id)
 or exists(select 1 from auth.sessions where user_id=op.owner_id)
 or exists(select 1 from auth.identities where user_id=op.owner_id)
 or exists(select 1 from public.handbook_chats where owner_id=op.owner_id)
 or exists(select 1 from public.student_profiles where owner_id=op.owner_id)
 or exists(select 1 from public.university_submissions where owner_id=op.owner_id)
 or exists(select 1 from public.handbook_daily_usage where student=op.owner_id)
 or exists(select 1 from public.handbook_guest_trials where owner_id=op.owner_id)
 or exists(select 1 from public.handbook_export_tickets where owner_id=op.owner_id)
 or exists(select 1 from public.handbook_multipart_exports where owner_id=op.owner_id)
 or exists(select 1 from public.handbook_export_versions where owner_id=op.owner_id);
 if to_regclass('storage.objects') is null then objects_exist:=true;
 else execute 'select exists(select 1 from storage.objects o where coalesce(nullif(to_jsonb(o)->>''owner_id'',''''),to_jsonb(o)->>''owner'')=$1)' into objects_exist using op.owner_id::text;
 end if;
 if failed or remaining or objects_exist then
  update public.handbook_account_deletions set lease_id=null,lease_until=null,last_result='retry' where id=op.id;
  return jsonb_build_object('status','pending','reason','retry');
 end if;
 update public.handbook_account_deletions set owner_id=null,previous_session=null,verified_session=null where owner_id=op.owner_id;
 update public.handbook_account_deletions set status='completed',completed_at=clock_timestamp(),
 owner_id=null,previous_session=null,verified_session=null,lease_id=null,lease_until=null,last_result=null where id=op.id;
 return jsonb_build_object('status','completed');
end; $$;

create function public.account_deletion_status(operation_id uuid, receipt text) returns jsonb
language plpgsql security definer set search_path='' as $$
declare op public.handbook_account_deletions;
begin
 select * into op from public.handbook_account_deletions where id=operation_id;
 if not found or receipt is null or receipt !~ '^[0-9a-f]{64}$' or op.receipt_hash is distinct from sha256(convert_to(receipt,'UTF8'))
 or op.expires_at<=clock_timestamp() or op.status not in ('pending','completed') then
 raise sqlstate 'PT403' using message='Recovery receipt unavailable'; end if;
 return jsonb_build_object('status',op.status);
end; $$;
revoke all on function public.account_deletion_status(uuid,text),public.account_deletion_storage_ready() from public,anon,authenticated;

revoke all on function public.begin_account_deletion(),public.confirm_account_deletion(uuid,text,text),public.guard_account_deletion_write(),public.account_identity_exists(),public.claim_account_deletion(uuid,text),public.finish_account_deletion(uuid,text,uuid,boolean) from public,anon,authenticated;
-- Keep all deletion RPCs private until 004 commits its disabled guards and grants.
grant execute on function public.account_identity_exists() to authenticated;
do $$begin if exists(select 1 from pg_roles where rolname='service_role') then
 revoke all on public.handbook_account_deletions from service_role;
 revoke all on function public.begin_account_deletion(),public.confirm_account_deletion(uuid,text,text),public.guard_account_deletion_write(),public.account_identity_exists(),public.account_deletion_storage_ready(),public.account_deletion_status(uuid,text),public.claim_account_deletion(uuid,text),public.finish_account_deletion(uuid,text,uuid,boolean) from service_role;
end if;end $$;
commit;
