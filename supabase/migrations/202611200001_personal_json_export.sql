-- LOCAL CANDIDATE ONLY. Depends on migrations through 202611190002.
begin;
create table public.handbook_export_tickets (
 id uuid primary key default gen_random_uuid(),
 owner_id uuid not null references auth.users(id) on delete cascade,
 previous_session uuid not null,
 created_at timestamptz not null default clock_timestamp(),
 expires_at timestamptz not null default clock_timestamp()+interval '5 minutes',
 used_at timestamptz
);
create index handbook_export_tickets_owner_time on public.handbook_export_tickets(owner_id,created_at);
alter table public.handbook_export_tickets enable row level security;
revoke all on public.handbook_export_tickets from public,anon,authenticated;

create function public.begin_handbook_export() returns jsonb
language plpgsql security definer set search_path='' as $$
declare uid uuid:=auth.uid(); sid uuid; ticket public.handbook_export_tickets; methods jsonb;
begin
 if uid is null or public.is_guest_user() then raise sqlstate 'PT401' using message='Registered session required'; end if;
 sid := nullif(auth.jwt()->>'session_id','')::uuid;
 if not exists(select 1 from auth.sessions s where s.id=sid and s.user_id=uid) then
  raise sqlstate 'PT403' using message='A current authenticated session is required';
 end if;
 perform pg_advisory_xact_lock(hashtextextended(uid::text,73003));
 -- Keep only this user's last-hour request receipts; never touch chats or backups.
 delete from public.handbook_export_tickets where owner_id=uid and created_at<clock_timestamp()-interval '1 hour';
 if (select count(*) from public.handbook_export_tickets where owner_id=uid)>=3 then
  raise sqlstate 'PT429' using message='Export verification limit reached; try again in an hour';
 end if;
 select jsonb_build_object('password',coalesce(u.encrypted_password,'')<>'',
  'google',exists(select 1 from auth.identities i where i.user_id=uid and i.provider='google'))
 into methods from auth.users u where u.id=uid;
 if methods is null then raise sqlstate 'PT401' using message='Account unavailable'; end if;
 insert into public.handbook_export_tickets(owner_id,previous_session) values(uid,sid) returning * into ticket;
 return jsonb_build_object('challenge_id',ticket.id,'expires_at',ticket.expires_at,'methods',methods);
end; $$;

-- Only explicit content fields; no raw answer/Auth/identity objects are returned.
create function public.handbook_export_answer(value jsonb) returns jsonb
language sql immutable set search_path='' as $$
 select jsonb_build_object('status',case when jsonb_typeof(value->'status')='string' then value->'status' else null end,
 'text',case when jsonb_typeof(value->'text')='string' then value->'text' else null end,
 'sources',coalesce((select jsonb_agg(jsonb_build_object(
  'id',case when jsonb_typeof(s->'id')='string' then s->'id' else null end,
  'title',case when jsonb_typeof(s->'title')='string' then s->'title' else null end,
  'pdf_page',case when jsonb_typeof(s->'pdf_page')='number' then s->'pdf_page' else null end,
  'quote',case when jsonb_typeof(s->'quote')='string' then s->'quote' else null end,
  'document',case when jsonb_typeof(s->'document')='string' then s->'document' else null end
 ) order by ordinal) from jsonb_array_elements(case when jsonb_typeof(value->'sources')='array' then value->'sources' else '[]'::jsonb end)
 with ordinality as items(s,ordinal)),'[]'::jsonb))
$$;
revoke all on function public.handbook_export_answer(jsonb) from public,anon,authenticated;

-- STABLE gives every read in this builder the same caller-statement snapshot.
create function public.build_handbook_export() returns jsonb
language plpgsql stable security definer set search_path='' as $$
declare uid uuid:=auth.uid(); estimate bigint; result jsonb;
begin
 if uid is null or public.is_guest_user() then raise sqlstate 'PT401' using message='Registered session required'; end if;
 -- Bound before aggregation/base64 expansion. One PDF can be up to 5 MiB.
 select 4096+
 coalesce((select sum(octet_length(title)+512) from public.handbook_chats where owner_id=uid),0)+
 coalesce((select sum(octet_length(t.question)+octet_length(t.last_query)+octet_length(t.answer::text)+512)
  from public.handbook_turns t join public.handbook_chats c on c.id=t.chat_id where c.owner_id=uid),0)+
 coalesce((select sum(octet_length(f.note)+256) from public.chat_feedback f join public.handbook_chats c on c.id=f.chat_id where c.owner_id=uid),0)+
 coalesce((select sum(octet_length(name)+((coalesce(octet_length(photo),0)::bigint+2)/3)*4+1024) from public.student_profiles where owner_id=uid),0)+
 coalesce((select sum(octet_length(name)+((octet_length(handbook)::bigint+2)/3)*4+512) from public.university_submissions where owner_id=uid),0)+
 coalesce((select count(*)*128 from public.handbook_daily_usage where student=uid),0)+
 coalesce((select sum(octet_length(question)+octet_length(answer::text)+512) from public.handbook_guest_trials
  where owner_id=uid and completed and completed_at>statement_timestamp()-interval '720 hours' and content_deleted_at is null),0)
 into estimate;
 if estimate>8388608 then raise sqlstate 'PT413' using message='Complete export exceeds safe size; authenticated multipart JSON export is required'; end if;
 select jsonb_build_object('format','uniflyleaf.personal-data.v1','complete',true,'exported_at',statement_timestamp(),
 'account',(select jsonb_build_object('id',u.id,'email',u.email,'created_at',u.created_at,'email_confirmed_at',u.email_confirmed_at,
  'providers',coalesce((select jsonb_agg(distinct i.provider order by i.provider) from auth.identities i where i.user_id=uid),'[]'::jsonb)) from auth.users u where u.id=uid),
 'profile',(select jsonb_build_object('name',s.name,'university',s.university,
  'photo',case when s.photo is null then null else jsonb_build_object('encoding','base64',
   'media_type',case when substring(s.photo from 1 for 3)=decode('ffd8ff','hex') then 'image/jpeg' else 'image/png' end,
   'data',replace(encode(s.photo,'base64'),chr(10),'')) end) from public.student_profiles s where s.owner_id=uid),
 'conversations',coalesce((select jsonb_agg(jsonb_build_object('id',c.id,'title',c.title,'revision',c.revision,
  'updated_at',c.updated_at,'pinned',c.pinned,'title_custom',c.title_custom) order by c.id) from public.handbook_chats c where c.owner_id=uid),'[]'::jsonb),
 'messages',coalesce((select jsonb_agg(jsonb_build_object('conversation_id',t.chat_id,'turn',t.turn,'question',t.question,
  'context_query',t.last_query,'answer',public.handbook_export_answer(t.answer)) order by t.chat_id,t.turn)
  from public.handbook_turns t join public.handbook_chats c on c.id=t.chat_id where c.owner_id=uid),'[]'::jsonb),
 'feedback',coalesce((select jsonb_agg(jsonb_build_object('id',f.id,'conversation_id',f.chat_id,'note',f.note,'created_at',f.created_at) order by f.id)
  from public.chat_feedback f join public.handbook_chats c on c.id=f.chat_id where c.owner_id=uid),'[]'::jsonb),
 'university_submissions',coalesce((select jsonb_agg(jsonb_build_object('id',s.id,'name',s.name,'status',s.status,'created_at',s.created_at,
  'handbook',jsonb_build_object('encoding','base64','media_type','application/pdf','data',replace(encode(s.handbook,'base64'),chr(10),''))) order by s.id)
  from public.university_submissions s where s.owner_id=uid),'[]'::jsonb),
 'usage',coalesce((select jsonb_agg(jsonb_build_object('day',d.day,'used',d.used) order by d.day) from public.handbook_daily_usage d where d.student=uid),'[]'::jsonb),
 'guest_trial',(select jsonb_build_object('completed_at',g.completed_at,'question',g.question,'answer',public.handbook_export_answer(g.answer))
  from public.handbook_guest_trials g where g.owner_id=uid and g.completed and g.completed_at>statement_timestamp()-interval '720 hours' and g.content_deleted_at is null)
 ) into result;
 if result->'account'='null'::jsonb then raise sqlstate 'PT401' using message='Account unavailable'; end if;
 if octet_length(result::text)>8388608 then raise sqlstate 'PT413' using message='Complete export exceeds safe size; authenticated multipart JSON export is required'; end if;
 return result;
end; $$;
revoke all on function public.build_handbook_export() from public,anon,authenticated;

create function public.download_handbook_export(challenge_id uuid) returns jsonb
language plpgsql security definer set search_path='' as $$
declare uid uuid:=auth.uid(); sid uuid; ticket public.handbook_export_tickets; proof boolean; result jsonb;
begin
 if uid is null or public.is_guest_user() then raise sqlstate 'PT401' using message='Registered session required'; end if;
 select * into ticket from public.handbook_export_tickets where id=challenge_id and owner_id=uid for update;
 if not found or ticket.used_at is not null or ticket.expires_at<=clock_timestamp() then
  raise sqlstate 'PT403' using message='Start a new export verification';
 end if;
 sid := nullif(auth.jwt()->>'session_id','')::uuid;
 if sid is null or sid=ticket.previous_session or not exists(select 1 from auth.sessions s where s.id=sid and s.user_id=uid
  and s.created_at>=ticket.created_at-interval '1 second') then
  raise sqlstate 'PT403' using message='A new sign-in to the same account is required';
 end if;
 -- Supabase validates JWT signatures before PostgREST supplies auth.jwt().
 -- A new iat or token_refresh AMR is never accepted as fresh identity proof.
 select exists(select 1 from jsonb_array_elements(case when jsonb_typeof(auth.jwt()->'amr')='array' then auth.jwt()->'amr' else '[]'::jsonb end) a
  where jsonb_typeof(a->'timestamp')='number' and a->>'timestamp' ~ '^[0-9]{1,12}$'
  and case when a->>'timestamp' ~ '^[0-9]{1,12}$' then (a->>'timestamp')::bigint else 0 end
   between floor(extract(epoch from ticket.created_at)) and floor(extract(epoch from clock_timestamp()))+5
  and (a->>'method'='password' or (a->>'method'='oauth' and auth.jwt()->'app_metadata'->>'provider'='google'
   and exists(select 1 from auth.identities i where i.user_id=uid and i.provider='google')))) into proof;
 if not proof then raise sqlstate 'PT403' using message='Recent password or Google sign-in is required'; end if;
 result := public.build_handbook_export();
 update public.handbook_export_tickets set used_at=clock_timestamp() where id=ticket.id;
 return result;
end; $$;
revoke all on function public.begin_handbook_export(),public.download_handbook_export(uuid) from public,anon;
grant execute on function public.begin_handbook_export(),public.download_handbook_export(uuid) to authenticated;
-- Supabase may grant service_role access by default: this feature needs no admin key.
do $$ begin if exists(select 1 from pg_roles where rolname='service_role') then
 execute 'revoke all on public.handbook_export_tickets from service_role';
 execute 'revoke all on function public.begin_handbook_export(),public.download_handbook_export(uuid),public.build_handbook_export(),public.handbook_export_answer(jsonb) from service_role';
end if; end $$;
notify pgrst,'reload schema';
commit;
