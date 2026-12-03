-- Review and apply only after explicit production approval. Anonymous Auth must be enabled separately.
begin;
create function public.is_guest_user() returns boolean language sql stable set search_path='' as $$
 select coalesce((auth.jwt()->>'is_anonymous')::boolean,false)
$$;
revoke all on function public.is_guest_user() from public,anon;
grant execute on function public.is_guest_user() to authenticated;
create table public.handbook_guest_trials (
 owner_id uuid primary key references auth.users on delete cascade,
 claimed_at timestamptz not null default now(),
 question text check(question is null or length(question) between 1 and 1000),
 answer jsonb check(answer is null or (jsonb_typeof(answer)='object' and octet_length(answer::text)<=131072))
);
create table public.handbook_guest_daily(day date primary key,used integer not null check(used between 1 and 20));
alter table public.handbook_guest_trials enable row level security;
alter table public.handbook_guest_daily enable row level security;
revoke all on public.handbook_guest_trials,public.handbook_guest_daily from public,anon,authenticated;

create function public.guest_trial_status() returns jsonb language plpgsql security definer set search_path='' as $$
declare trial public.handbook_guest_trials;
begin
 if auth.uid() is null or not public.is_guest_user() then raise sqlstate 'PT401' using message='Guest session required'; end if;
 select * into trial from public.handbook_guest_trials where owner_id=auth.uid();
 return jsonb_build_object('limit',1,'used',case when found then 1 else 0 end,'remaining',case when found then 0 else 1 end,
 'turn',case when trial.answer is not null then jsonb_build_object('question',trial.question,'answer',trial.answer) else null end);
end; $$;
create function public.claim_guest_trial() returns void language plpgsql security definer set search_path='' as $$
begin
 if auth.uid() is null or not public.is_guest_user() then raise sqlstate 'PT401' using message='Guest session required'; end if;
 insert into public.handbook_guest_trials(owner_id) values(auth.uid()) on conflict do nothing;
 if not found then raise sqlstate 'PT429' using message='Guest trial consumed'; end if;
 -- Durable pilot cap across instances/restarts. No shared student-quota rows are touched.
 insert into public.handbook_guest_daily as d(day,used) values((now() at time zone 'Asia/Kuala_Lumpur')::date,1)
 on conflict(day) do update set used=d.used+1 where d.used<20;
 if not found then raise sqlstate 'PT503' using message='Guest trial capacity reached'; end if;
end; $$;
create function public.finish_guest_trial(question text,answer jsonb) returns void language plpgsql security definer set search_path='' as $$
begin
 if auth.uid() is null or not public.is_guest_user() or question is null or answer is null then raise sqlstate 'PT401' using message='Guest session required'; end if;
 update public.handbook_guest_trials set question=finish_guest_trial.question,answer=finish_guest_trial.answer
 where owner_id=auth.uid() and handbook_guest_trials.answer is null;
 if not found then raise sqlstate 'PT409' using message='Guest trial unavailable'; end if;
end; $$;
revoke all on function public.guest_trial_status(),public.claim_guest_trial(),public.finish_guest_trial(text,jsonb) from public,anon;
grant execute on function public.guest_trial_status(),public.claim_guest_trial(),public.finish_guest_trial(text,jsonb) to authenticated;
alter policy own_chats on public.handbook_chats using (not public.is_guest_user() and (owner_id=(select auth.uid())));
alter policy own_turns on public.handbook_turns using (not public.is_guest_user() and (exists(select 1 from public.handbook_chats c where c.id=chat_id)));
alter policy own_profile on public.student_profiles using (not public.is_guest_user() and (owner_id=auth.uid())) with check (not public.is_guest_user() and (owner_id=auth.uid()));
alter policy own_feedback on public.chat_feedback using (not public.is_guest_user() and (exists(select 1 from public.handbook_chats c where c.id=chat_id and c.owner_id=auth.uid()))) with check (not public.is_guest_user() and (exists(select 1 from public.handbook_chats c where c.id=chat_id and c.owner_id=auth.uid())));
alter policy own_submission on public.university_submissions using (not public.is_guest_user() and (owner_id=auth.uid())) with check (not public.is_guest_user() and (owner_id=auth.uid()));
create or replace function public.append_handbook_turn(cid uuid, expected integer, question text,
                                           answer jsonb, last_query text)
returns void language plpgsql security definer set search_path = '' as $$
begin
  if auth.uid() is null or public.is_guest_user() or length(question) not between 1 and 1000
     or expected < 0 or length(last_query) > 800 or jsonb_typeof(answer) <> 'object' then
    raise exception 'Invalid turn';
  end if;
  if expected = 0 then
    insert into public.handbook_chats(id, owner_id, title)
    values(cid, auth.uid(), public.handbook_chat_title(question)) on conflict do nothing;
  end if;
  update public.handbook_chats set revision = revision + 1, updated_at = now()
  where id = cid and owner_id = auth.uid() and revision = expected;
  if not found then raise sqlstate 'PT409' using message = 'Conversation changed or unavailable'; end if;
  insert into public.handbook_turns values (cid, expected+1, question, answer, last_query);
end;
$$;

create or replace function public.manage_handbook_chat(cid uuid, action text, new_title text default null)
returns jsonb language plpgsql security definer set search_path = '' as $manage$
declare result public.handbook_chats;
begin
  if auth.uid() is null or public.is_guest_user() then raise sqlstate 'PT401' using message = 'Sign in again'; end if;
  if action is null or action not in ('pin','unpin','rename','delete') then
    raise sqlstate 'PT400' using message = 'Invalid conversation action';
  end if;
  if action = 'rename' then
    if new_title is null or length(trim(new_title)) not between 1 and 80 or new_title ~ '[[:cntrl:]]' then
      raise sqlstate 'PT400' using message = 'Use a title between 1 and 80 characters';
    end if;
  elsif new_title is not null then
    raise sqlstate 'PT400' using message = 'Unexpected title';
  end if;
  select * into result from public.handbook_chats where id = cid and owner_id = auth.uid() for update;
  if not found then raise sqlstate 'PT404' using message = 'Conversation unavailable'; end if;
  if action = 'delete' then
    -- Existing foreign keys cascade to messages and feedback. Daily usage is retained.
    delete from public.handbook_chats where id = cid and owner_id = auth.uid();
    return jsonb_build_object('deleted', cid);
  elsif action = 'rename' then
    update public.handbook_chats set title = trim(new_title), title_custom = true
    where id = cid and owner_id = auth.uid() returning * into result;
  else
    update public.handbook_chats set pinned = (action = 'pin')
    where id = cid and owner_id = auth.uid() returning * into result;
  end if;
  return jsonb_build_object('conversation', jsonb_build_object('id',result.id,'title',result.title,
    'pinned',result.pinned,'title_custom',result.title_custom,'updated_at',result.updated_at));
end;
$manage$;
revoke all on function public.manage_handbook_chat(uuid,text,text) from public, anon;
grant execute on function public.manage_handbook_chat(uuid,text,text) to authenticated;
create or replace function public.handbook_quota() returns jsonb
language plpgsql stable security definer set search_path = '' as $$
begin
  if public.is_guest_user() then raise sqlstate 'PT401' using message='Student sign-in required'; end if;
  return (with period as (select (now() at time zone 'Asia/Kuala_Lumpur')::date as day)
  select jsonb_build_object('limit',10,'used',coalesce(u.used,0),'remaining',10-coalesce(u.used,0),
    'resets_at',(p.day+1)::timestamp at time zone 'Asia/Kuala_Lumpur')
  from period p left join public.handbook_daily_usage u on u.day=p.day and u.student=auth.uid()
);
end;
$$;


commit;
