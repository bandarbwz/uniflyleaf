-- Keep successful guest answers and existing data. Failed requests release their lease.
begin;
alter table public.handbook_guest_trials add column lease_id uuid;
alter table public.handbook_guest_trials add column lease_expires_at timestamptz;

create or replace function public.guest_trial_status() returns jsonb
language plpgsql security definer set search_path='' as $$
declare trial public.handbook_guest_trials; completed boolean;
begin
 if auth.uid() is null or not public.is_guest_user() then
  raise sqlstate 'PT401' using message='Guest session required';
 end if;
 select * into trial from public.handbook_guest_trials where owner_id=auth.uid();
 completed := trial.answer is not null and coalesce(trial.answer->>'status','') <> 'unavailable';
 return jsonb_build_object('limit',1,'used',case when completed then 1 else 0 end,
  'remaining',case when completed then 0 else 1 end,
  'in_progress',coalesce(trial.lease_expires_at>now(),false),
  'turn',case when completed then jsonb_build_object('question',trial.question,'answer',trial.answer) else null end);
end; $$;

create function public.claim_guest_trial(request_id uuid) returns void
language plpgsql security definer set search_path='' as $$
declare trial public.handbook_guest_trials;
begin
 if auth.uid() is null or not public.is_guest_user() then
  raise sqlstate 'PT401' using message='Guest session required';
 end if;
 if request_id is null then raise sqlstate 'PT400' using message='Request ID required'; end if;
 insert into public.handbook_guest_trials(owner_id) values(auth.uid()) on conflict do nothing;
 select * into trial from public.handbook_guest_trials where owner_id=auth.uid() for update;
 if trial.answer is not null and coalesce(trial.answer->>'status','') <> 'unavailable' then
  raise sqlstate 'PT429' using message='Guest trial consumed';
 end if;
 if trial.lease_expires_at>now() then
  raise sqlstate 'PT409' using message='Trial request already in progress';
 end if;
 -- This remains an attempt budget, including failures, to bound total provider use.
 insert into public.handbook_guest_daily as d(day,used)
 values((now() at time zone 'Asia/Kuala_Lumpur')::date,1)
 on conflict(day) do update set used=d.used+1 where d.used<20;
 if not found then raise sqlstate 'PT503' using message='Guest trial capacity reached'; end if;
 update public.handbook_guest_trials set lease_id=request_id,
  lease_expires_at=now()+interval '5 minutes' where owner_id=auth.uid();
end; $$;

create function public.release_guest_trial(request_id uuid) returns void
language plpgsql security definer set search_path='' as $$
begin
 if auth.uid() is null or not public.is_guest_user() then
  raise sqlstate 'PT401' using message='Guest session required';
 end if;
 update public.handbook_guest_trials set lease_id=null,lease_expires_at=null
 where owner_id=auth.uid() and lease_id=request_id;
end; $$;

create function public.finish_guest_trial(question text,answer jsonb,request_id uuid) returns void
language plpgsql security definer set search_path='' as $$
begin
 if auth.uid() is null or not public.is_guest_user() then
  raise sqlstate 'PT401' using message='Guest session required';
 end if;
 if request_id is null or question is null or answer is null
  or length(question) not between 1 and 1000 or jsonb_typeof(answer)<>'object'
  or answer->>'status'='unavailable' then
  raise sqlstate 'PT400' using message='A successful answer and request ID are required';
 end if;
 update public.handbook_guest_trials set question=finish_guest_trial.question,
  answer=finish_guest_trial.answer,lease_id=null,lease_expires_at=null
 where owner_id=auth.uid() and lease_id=request_id
  and (handbook_guest_trials.answer is null or handbook_guest_trials.answer->>'status'='unavailable');
 if not found then raise sqlstate 'PT409' using message='Trial reservation changed or unavailable'; end if;
end; $$;

-- Old call shapes must not bypass the lease or persist failed provider responses.
revoke all on function public.claim_guest_trial(),public.finish_guest_trial(text,jsonb) from public,anon,authenticated;
revoke all on function public.claim_guest_trial(uuid),public.release_guest_trial(uuid),
 public.finish_guest_trial(text,jsonb,uuid) from public,anon;
grant execute on function public.claim_guest_trial(uuid),public.release_guest_trial(uuid),
 public.finish_guest_trial(text,jsonb,uuid) to authenticated;
notify pgrst, 'reload schema';
commit;
