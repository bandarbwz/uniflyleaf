-- Local candidate only: do not apply or schedule in production without owner approval.
begin;
alter table public.handbook_guest_trials
 add column completed boolean not null default false,
 add column completed_at timestamptz,
 add column content_deleted_at timestamptz;

-- Preserve legacy consumption, but never invent its completion time from claimed_at.
update public.handbook_guest_trials set completed=true
 where answer is not null and coalesce(answer->>'status','') <> 'unavailable';
alter table public.handbook_guest_trials
 add constraint guest_completion_time_requires_success check(completed_at is null or completed),
 add constraint guest_deleted_content_empty check(content_deleted_at is null or
  (completed and question is null and answer is null));
create index handbook_guest_content_expiry on public.handbook_guest_trials(completed_at,owner_id)
 where completed and completed_at is not null and content_deleted_at is null;

create or replace function public.guest_trial_status() returns jsonb
language plpgsql security definer set search_path='' as $$
declare trial public.handbook_guest_trials; consumed boolean;
begin
 if auth.uid() is null or not public.is_guest_user() then
  raise sqlstate 'PT401' using message='Guest session required';
 end if;
 select * into trial from public.handbook_guest_trials where owner_id=auth.uid();
 consumed := coalesce(trial.completed,false);
 return jsonb_build_object('limit',1,'used',case when consumed then 1 else 0 end,
  'remaining',case when consumed then 0 else 1 end,
  'in_progress',not consumed and coalesce(trial.lease_expires_at>clock_timestamp(),false),
  -- Unknown-age legacy content is hidden pending a separate owner-approved policy.
  'turn',case when consumed and trial.completed_at is not null
    and trial.completed_at>statement_timestamp()-interval '720 hours'
    and trial.content_deleted_at is null and trial.answer is not null
   then jsonb_build_object('question',trial.question,'answer',trial.answer) else null end);
end; $$;

create or replace function public.claim_guest_trial(request_id uuid) returns void
language plpgsql security definer set search_path='' as $$
declare trial public.handbook_guest_trials;
begin
 if auth.uid() is null or not public.is_guest_user() then
  raise sqlstate 'PT401' using message='Guest session required';
 end if;
 if request_id is null then raise sqlstate 'PT400' using message='Request ID required'; end if;
 insert into public.handbook_guest_trials(owner_id) values(auth.uid()) on conflict do nothing;
 select * into trial from public.handbook_guest_trials where owner_id=auth.uid() for update;
 if trial.completed then raise sqlstate 'PT429' using message='Guest trial consumed'; end if;
 if trial.lease_expires_at>clock_timestamp() then
  raise sqlstate 'PT409' using message='Trial request already in progress';
 end if;
 insert into public.handbook_guest_daily as d(day,used)
 values((now() at time zone 'Asia/Kuala_Lumpur')::date,1)
 on conflict(day) do update set used=d.used+1 where d.used<20;
 if not found then raise sqlstate 'PT503' using message='Guest trial capacity reached'; end if;
 update public.handbook_guest_trials set lease_id=request_id,
  lease_expires_at=clock_timestamp()+interval '5 minutes' where owner_id=auth.uid();
end; $$;

create or replace function public.finish_guest_trial(question text,answer jsonb,request_id uuid) returns void
language plpgsql security definer set search_path='' as $$
begin
 if auth.uid() is null or not public.is_guest_user() then
  raise sqlstate 'PT401' using message='Guest session required';
 end if;
 if request_id is null or question is null or answer is null
  or length(question) not between 1 and 1000 or jsonb_typeof(answer)<>'object'
  or coalesce(answer->>'status','') not in ('answered','clarification','unsupported') then
  raise sqlstate 'PT400' using message='A successful answer and request ID are required';
 end if;
 update public.handbook_guest_trials set question=finish_guest_trial.question,
  answer=finish_guest_trial.answer,completed=true,completed_at=clock_timestamp(),
  lease_id=null,lease_expires_at=null
 where owner_id=auth.uid() and lease_id=request_id
  and lease_expires_at>clock_timestamp() and not completed;
 if not found then raise sqlstate 'PT409' using message='Trial reservation changed or unavailable'; end if;
end; $$;

-- Owner-only maintenance; no browser, anonymous, authenticated or service-role RPC access.
create function public.cleanup_guest_content(dry_run boolean default true,batch_size integer default 100)
returns jsonb language plpgsql security definer set search_path='' as $$
declare affected integer;
begin
 if dry_run is null or batch_size is null or batch_size not between 1 and 1000 then
  raise sqlstate 'PT400' using message='Use a dry-run flag and batch size between 1 and 1000';
 end if;
 if dry_run then
  select count(*) into affected from (
   select 1 from public.handbook_guest_trials
   where completed and completed_at<=statement_timestamp()-interval '720 hours'
    and content_deleted_at is null and (question is not null or answer is not null)
   order by completed_at,owner_id limit batch_size
  ) eligible;
 else
  with eligible as (
   select owner_id from public.handbook_guest_trials
   where completed and completed_at<=statement_timestamp()-interval '720 hours'
    and content_deleted_at is null and (question is not null or answer is not null)
   order by completed_at,owner_id limit batch_size for update skip locked
  )
  update public.handbook_guest_trials t set question=null,answer=null,
   content_deleted_at=statement_timestamp()
  from eligible e where t.owner_id=e.owner_id;
  get diagnostics affected = row_count;
 end if;
 return jsonb_build_object('dry_run',dry_run,'batch_count',affected,'batch_size',batch_size);
end; $$;
revoke all on function public.cleanup_guest_content(boolean,integer) from public,anon,authenticated;
-- Supabase default privileges may grant service_role execute on new public functions.
do $$ begin
 if exists(select 1 from pg_roles where rolname='service_role') then
  execute 'revoke all on function public.cleanup_guest_content(boolean,integer) from service_role';
 end if;
end $$;
-- Existing guest RPC signatures and public API shapes are retained.
notify pgrst, 'reload schema';
commit;
