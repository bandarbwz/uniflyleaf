-- LOCAL ONLY. No jobs, production operations or private export snapshots are created.
begin;
create table public.handbook_export_versions(
 owner_id uuid primary key references auth.users(id) on delete cascade,
 revision bigint not null default 0
);
create table public.handbook_multipart_exports(
 id uuid primary key default gen_random_uuid(), ticket_id uuid unique not null references public.handbook_export_tickets(id) on delete cascade,
 owner_id uuid not null references auth.users(id) on delete cascade, session_id uuid not null,
 revision bigint not null, exported_at timestamptz not null default clock_timestamp(), expires_at timestamptz not null,
 cursor jsonb not null default '{"stage":0,"after":null,"offset":0}', next_number integer not null default 1,
 next_token text not null default gen_random_uuid()::text||gen_random_uuid()::text,
 chain_sha256 text not null default repeat('0',64), finalized boolean not null default false,
 rate_window timestamptz not null default clock_timestamp(), rate_count integer not null default 0
);
create table public.handbook_export_part_receipts(
 export_id uuid not null references public.handbook_multipart_exports(id) on delete cascade,
 part_number integer not null, token text not null, cursor jsonb not null,
 next_token text not null, sha256 text not null, chain_sha256 text not null, data_complete boolean not null,
 primary key(export_id,part_number),unique(export_id,token)
);
alter table public.handbook_export_versions enable row level security;
alter table public.handbook_multipart_exports enable row level security;
alter table public.handbook_export_part_receipts enable row level security;
revoke all on public.handbook_export_versions,public.handbook_multipart_exports,public.handbook_export_part_receipts from public,anon,authenticated;

create function public.bump_handbook_export_version() returns trigger
language plpgsql security definer set search_path='' as $$
declare before_row jsonb; after_row jsonb; uid uuid; old_uid uuid;
begin
 if TG_OP<>'INSERT' then before_row:=to_jsonb(OLD); end if;
 if TG_OP<>'DELETE' then after_row:=to_jsonb(NEW); end if;
 if TG_TABLE_SCHEMA='auth' and TG_TABLE_NAME='users' then
  if (before_row->'email',before_row->'email_confirmed_at',before_row->'created_at') is not distinct from
     (after_row->'email',after_row->'email_confirmed_at',after_row->'created_at') then return null; end if;
  uid:=coalesce(after_row->>'id',before_row->>'id')::uuid;
 elsif TG_TABLE_SCHEMA='auth' then
  if TG_OP='UPDATE' and (before_row->'provider',before_row->'user_id') is not distinct from
   (after_row->'provider',after_row->'user_id') then return null; end if;
  uid:=(after_row->>'user_id')::uuid;old_uid:=(before_row->>'user_id')::uuid;
 elsif TG_TABLE_NAME in ('handbook_turns','chat_feedback') then
  select owner_id into uid from public.handbook_chats where id=(coalesce(after_row,before_row)->>'chat_id')::uuid;
  if TG_OP='UPDATE' then select owner_id into old_uid from public.handbook_chats where id=(before_row->>'chat_id')::uuid; end if;
 else
  uid:=coalesce(after_row->>'owner_id',after_row->>'student')::uuid;
  old_uid:=coalesce(before_row->>'owner_id',before_row->>'student')::uuid;
 end if;
 for uid in select distinct x from unnest(array[uid,old_uid]) x where x is not null loop
  -- Cascaded account deletion must not recreate version rows or block deletion.
  if exists(select 1 from auth.users where id=uid) then
   insert into public.handbook_export_versions(owner_id,revision) values(uid,1)
   on conflict(owner_id) do update set revision=handbook_export_versions.revision+1;
  end if;
 end loop;
 return null;
end; $$;
create trigger export_revision after insert or update or delete on public.handbook_chats for each row execute function public.bump_handbook_export_version();
create trigger export_revision after insert or update or delete on public.handbook_turns for each row execute function public.bump_handbook_export_version();
create trigger export_revision after insert or update or delete on public.chat_feedback for each row execute function public.bump_handbook_export_version();
create trigger export_revision after insert or update or delete on public.student_profiles for each row execute function public.bump_handbook_export_version();
create trigger export_revision after insert or update or delete on public.university_submissions for each row execute function public.bump_handbook_export_version();
create trigger export_revision after insert or update or delete on public.handbook_daily_usage for each row execute function public.bump_handbook_export_version();
create trigger export_revision after insert or update or delete on public.handbook_guest_trials for each row execute function public.bump_handbook_export_version();
create trigger export_revision after update on auth.users for each row execute function public.bump_handbook_export_version();
create trigger export_revision after insert or update or delete on auth.identities for each row execute function public.bump_handbook_export_version();

create function public.authorize_handbook_export(challenge_id uuid) returns public.handbook_export_tickets
language plpgsql security definer set search_path='' as $$
declare uid uuid:=auth.uid(); sid uuid; ticket public.handbook_export_tickets; proof boolean;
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
 return ticket;
end; $$;

create or replace function public.begin_handbook_export() returns jsonb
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
 delete from public.handbook_export_tickets t where owner_id=uid and created_at<clock_timestamp()-interval '1 hour' and not exists(select 1 from public.handbook_multipart_exports e where e.ticket_id=t.id and e.expires_at>clock_timestamp());
 if (select count(*) from public.handbook_export_tickets where owner_id=uid and created_at>=clock_timestamp()-interval '1 hour')>=3 then
  raise sqlstate 'PT429' using message='Export verification limit reached; try again in an hour';
 end if;
 select jsonb_build_object('password',coalesce(u.encrypted_password,'')<>'',
  'google',exists(select 1 from auth.identities i where i.user_id=uid and i.provider='google'))
 into methods from auth.users u where u.id=uid;
 if methods is null then raise sqlstate 'PT401' using message='Account unavailable'; end if;
 insert into public.handbook_export_tickets(owner_id,previous_session) values(uid,sid) returning * into ticket;
 return jsonb_build_object('challenge_id',ticket.id,'expires_at',ticket.expires_at,'methods',methods);
end; $$;

create index handbook_export_chat_order on public.handbook_chats(owner_id,id);
create index handbook_export_feedback_order on public.chat_feedback(chat_id,id);
create index handbook_export_submission_order on public.university_submissions(owner_id,id);

-- One source record or a bounded bytea slice at a time; no account-wide JSON aggregation.
create function public.handbook_export_piece(state jsonb,budget integer) returns jsonb
language plpgsql stable security definer set search_path='' as $$
declare uid uuid:=auth.uid(); stage integer:=(state->>'stage')::integer; last_key jsonb:=state->'after';
 off integer:=(state->>'offset')::integer; key jsonb; rid text; section text; doc jsonb; bytes bytea;
 total integer; amount integer; next_state jsonb; entry jsonb;
begin
 loop
  key:=null;doc:=null;bytes:=null;
  if stage=0 and last_key='null'::jsonb then
   section:='account';key:='"account"';rid:='account';
   select jsonb_build_object('id',u.id,'email',u.email,'created_at',u.created_at,'email_confirmed_at',u.email_confirmed_at,
    'providers',coalesce((select jsonb_agg(distinct provider order by provider) from auth.identities where user_id=uid),'[]'::jsonb)) into doc from auth.users u where u.id=uid;
  elsif stage=1 and last_key='null'::jsonb then
   section:='profile';key:='"profile"';rid:='profile';
   select jsonb_build_object('name',name,'university',university,'photo',case when photo is null then null else
    jsonb_build_object('encoding','base64','media_type',case when substring(photo from 1 for 3)=decode('ffd8ff','hex') then 'image/jpeg' else 'image/png' end,'attachment_id','profile-photo') end)
    into doc from public.student_profiles where owner_id=uid;
   doc:=coalesce(doc,'null'::jsonb);
  elsif stage=2 then
   section:='conversations';
   select to_jsonb(id),id::text,jsonb_build_object('id',id,'title',title,'revision',revision,'updated_at',updated_at,'pinned',pinned,'title_custom',title_custom)
   into key,rid,doc from public.handbook_chats where owner_id=uid and (last_key='null'::jsonb or id>(last_key#>>'{}')::uuid) order by id limit 1;
  elsif stage=3 then
   section:='messages';
   select jsonb_build_array(t.chat_id,t.turn),t.chat_id::text||':'||t.turn,jsonb_build_object('conversation_id',t.chat_id,'turn',t.turn,'question',t.question,'context_query',t.last_query,'answer',public.handbook_export_answer(t.answer))
   into key,rid,doc from public.handbook_turns t join public.handbook_chats c on c.id=t.chat_id
   where c.owner_id=uid and (last_key='null'::jsonb or (t.chat_id,t.turn)>((last_key->>0)::uuid,(last_key->>1)::integer)) order by t.chat_id,t.turn limit 1;
  elsif stage=4 then
   section:='feedback';
   select jsonb_build_array(f.chat_id,f.id),f.id::text,jsonb_build_object('id',f.id,'conversation_id',f.chat_id,'note',f.note,'created_at',f.created_at)
   into key,rid,doc from public.chat_feedback f join public.handbook_chats c on c.id=f.chat_id
   where c.owner_id=uid and (last_key='null'::jsonb or (f.chat_id,f.id)>((last_key->>0)::uuid,(last_key->>1)::uuid)) order by f.chat_id,f.id limit 1;
  elsif stage=5 then
   section:='university_submissions';
   select to_jsonb(id),id::text,jsonb_build_object('id',id,'name',name,'status',status,'created_at',created_at,
    'handbook',jsonb_build_object('encoding','base64','media_type','application/pdf','attachment_id','submission-'||id))
   into key,rid,doc from public.university_submissions where owner_id=uid and (last_key='null'::jsonb or id>(last_key#>>'{}')::uuid) order by id limit 1;
  elsif stage=6 then
   section:='usage';
   select to_jsonb(day),day::text,jsonb_build_object('day',day,'used',used) into key,rid,doc from public.handbook_daily_usage
   where student=uid and (last_key='null'::jsonb or day>(last_key#>>'{}')::date) order by day limit 1;
  elsif stage=7 and last_key='null'::jsonb then
   section:='guest_trial';key:='"guest_trial"';rid:='guest_trial';
   select jsonb_build_object('completed_at',completed_at,'question',question,'answer',public.handbook_export_answer(answer)) into doc
   from public.handbook_guest_trials where owner_id=uid and completed and completed_at>statement_timestamp()-interval '720 hours' and content_deleted_at is null;
   doc:=coalesce(doc,'null'::jsonb);
  elsif stage=8 and last_key='null'::jsonb then
   section:='attachments';key:='"profile-photo"';rid:='profile-photo';
   select octet_length(photo),substring(photo from off+1 for least(budget,131072)) into total,bytes from public.student_profiles where owner_id=uid and photo is not null;
   if bytes is null then key:=null; end if;
  elsif stage=9 then
   section:='attachments';
   select to_jsonb(id),'submission-'||id,octet_length(handbook),substring(handbook from off+1 for least(budget,131072)) into key,rid,total,bytes from public.university_submissions
   where owner_id=uid and (last_key='null'::jsonb or id>(last_key#>>'{}')::uuid) order by id limit 1;
  elsif stage>=10 then return jsonb_build_object('entry',null,'cursor',jsonb_build_object('stage',10,'after',null,'offset',0));
  end if;
  if key is not null then exit; end if;
  stage:=stage+1;last_key:='null'::jsonb;off:=0;
 end loop;
 if stage<8 then
  bytes:=convert_to(doc::text,'UTF8');total:=octet_length(bytes);bytes:=substring(bytes from off+1 for least(budget,131072));
 end if;
 amount:=octet_length(bytes);
 if amount is null or amount<1 then raise sqlstate 'PT409' using message='Export source unavailable'; end if;
 next_state:=jsonb_build_object('stage',stage,'after',case when off+amount>=total then key else last_key end,'offset',case when off+amount>=total then 0 else off+amount end);
 entry:=jsonb_build_object('section',section,'record_id',rid,'encoding',case when stage>=8 then 'base64' else 'utf8-json-base64' end,
  'offset',off,'total_bytes',total,'data',replace(encode(bytes,'base64'),chr(10),''));
 return jsonb_build_object('entry',entry,'cursor',next_state);
end; $$;

create function public.build_handbook_export_part(state jsonb) returns jsonb
language plpgsql stable security definer set search_path='' as $$
declare cursor_state jsonb:=state; item jsonb; entries jsonb:='[]'; used integer:=0; n integer:=0;
begin
 while used<262144 and n<64 loop
  item:=public.handbook_export_piece(cursor_state,262144-used);cursor_state:=item->'cursor';
  exit when item->'entry'='null'::jsonb;
  entries:=entries||jsonb_build_array(item->'entry');
  used:=used+octet_length(decode(item->'entry'->>'data','base64'));n:=n+1;
 end loop;
 -- Probe only for end-of-data; does not consume the next entry or change the cursor.
 item:=public.handbook_export_piece(cursor_state,1);
 return jsonb_build_object('payload_json',entries::text,'cursor',cursor_state,'data_complete',item->'entry'='null'::jsonb);
end; $$;

create function public.checked_handbook_multipart(export_id uuid) returns public.handbook_multipart_exports
language plpgsql security definer set search_path='' as $$
declare s public.handbook_multipart_exports; current_version bigint;
begin
 if auth.uid() is null or public.is_guest_user() then raise sqlstate 'PT401' using message='Registered session required'; end if;
 select * into s from public.handbook_multipart_exports e where e.id=export_id and e.owner_id=auth.uid() for update;
 if not found or s.expires_at<=clock_timestamp() or s.session_id is distinct from nullif(auth.jwt()->>'session_id','')::uuid
  or not exists(select 1 from auth.sessions where id=s.session_id and user_id=auth.uid()) then
  raise sqlstate 'PT403' using message='Export session unavailable or expired';
 end if;
 select revision into current_version from public.handbook_export_versions where owner_id=auth.uid() for share;
 if current_version is distinct from s.revision then raise sqlstate 'PT409' using message='Account data changed; restart export'; end if;
 return s;
end; $$;

create or replace function public.download_handbook_export(challenge_id uuid) returns jsonb
language plpgsql security definer set search_path='' as $$
declare t public.handbook_export_tickets; s public.handbook_multipart_exports; result jsonb; current_version bigint; expiry timestamptz;
begin
 select * into s from public.handbook_multipart_exports where ticket_id=challenge_id and owner_id=auth.uid();
 if found then s:=public.checked_handbook_multipart(s.id);
 else
  t:=public.authorize_handbook_export(challenge_id);
  -- Small exports retain the same one-file schema and snapshot path.
  begin
   result:=public.build_handbook_export();
  exception when sqlstate 'PT413' then result:=null;
  end;
  if result is not null then update public.handbook_export_tickets set used_at=clock_timestamp() where id=t.id;return result;end if;
  insert into public.handbook_export_versions(owner_id) values(auth.uid()) on conflict do nothing;
  select revision into current_version from public.handbook_export_versions where owner_id=auth.uid() for share;
  expiry:=clock_timestamp()+interval '1 hour';
  select least(expiry,completed_at+interval '720 hours') into expiry from public.handbook_guest_trials
   where owner_id=auth.uid() and completed and completed_at>clock_timestamp()-interval '720 hours' and content_deleted_at is null;
  expiry:=coalesce(expiry,clock_timestamp()+interval '1 hour');
  insert into public.handbook_multipart_exports(ticket_id,owner_id,session_id,revision,expires_at)
   values(t.id,auth.uid(),(auth.jwt()->>'session_id')::uuid,current_version,expiry) returning * into s;
  update public.handbook_export_tickets set used_at=clock_timestamp() where id=t.id;
 end if;
 return jsonb_build_object('format','uniflyleaf.personal-data.multipart.v1','complete',false,'export_id',s.id,
  'owner_id',s.owner_id,'expires_at',s.expires_at,'next_token',s.next_token,'next_part',s.next_number,
  'data_complete',(public.handbook_export_piece(s.cursor,1)->'entry'='null'::jsonb),'finalized',s.finalized);
end; $$;

create function public.download_handbook_export_part(export_id uuid,continuation text,requested_part integer default null) returns jsonb
language plpgsql security definer set search_path='' as $$
declare s public.handbook_multipart_exports; receipt public.handbook_export_part_receipts; built jsonb; digest text; token text; chain text;
begin
 s:=public.checked_handbook_multipart(export_id);
 if continuation is null or length(continuation)<>72 then raise sqlstate 'PT403' using message='Invalid export continuation'; end if;
 if s.rate_window<clock_timestamp()-interval '1 minute' then s.rate_window:=clock_timestamp();s.rate_count:=0;end if;
 if s.rate_count>=60 then raise sqlstate 'PT429' using message='Export part rate limit reached';end if;
 update public.handbook_multipart_exports e set rate_window=s.rate_window,rate_count=s.rate_count+1 where e.id=s.id;
 if requested_part is not null then
  if continuation<>s.next_token or requested_part<1 then raise sqlstate 'PT403' using message='Invalid export continuation';end if;
  select * into receipt from public.handbook_export_part_receipts r where r.export_id=s.id and r.part_number=requested_part;
  if not found then raise sqlstate 'PT403' using message='Part is unavailable';end if;
 else
  select * into receipt from public.handbook_export_part_receipts r where r.export_id=s.id and r.token=continuation;
 end if;
 if found then
  built:=public.build_handbook_export_part(receipt.cursor);
  digest:=encode(sha256(convert_to(built->>'payload_json','UTF8')),'hex');
  if digest<>receipt.sha256 then raise sqlstate 'PT409' using message='Export consistency check failed';end if;
 else
  if continuation<>s.next_token or s.finalized then raise sqlstate 'PT403' using message='Invalid export continuation';end if;
  built:=public.build_handbook_export_part(s.cursor);
  if built->>'payload_json'='[]' then raise sqlstate 'PT409' using message='Download manifest after final part';end if;
  digest:=encode(sha256(convert_to(built->>'payload_json','UTF8')),'hex');
  token:=gen_random_uuid()::text||gen_random_uuid()::text;
  chain:=encode(sha256(convert_to(s.chain_sha256||s.next_number::text||':'||digest,'UTF8')),'hex');
  insert into public.handbook_export_part_receipts values(s.id,s.next_number,continuation,s.cursor,token,digest,chain,(built->>'data_complete')::boolean) returning * into receipt;
  update public.handbook_multipart_exports e set cursor=built->'cursor',next_number=s.next_number+1,next_token=token,chain_sha256=chain where e.id=s.id;
 end if;
 return jsonb_build_object('format','uniflyleaf.personal-data.part.v1','export_id',s.id,'part_number',receipt.part_number,
  'payload_json',built->>'payload_json','sha256',receipt.sha256,'chain_sha256',receipt.chain_sha256,
  'next_token',receipt.next_token,'data_complete',receipt.data_complete,'expires_at',s.expires_at);
end; $$;

create function public.download_handbook_export_manifest(export_id uuid,continuation text) returns jsonb
language plpgsql security definer set search_path='' as $$
declare s public.handbook_multipart_exports; counts jsonb;
begin
 s:=public.checked_handbook_multipart(export_id);
 if continuation is null or continuation<>s.next_token then raise sqlstate 'PT403' using message='Invalid export continuation';end if;
 if s.next_number=1 or public.handbook_export_piece(s.cursor,1)->'entry'<>'null'::jsonb then
  raise sqlstate 'PT409' using message='Export is incomplete';end if;
 select jsonb_build_object('account',1,'profile',1,'guest_trial',1,
  'conversations',(select count(*) from public.handbook_chats where owner_id=auth.uid()),
  'messages',(select count(*) from public.handbook_turns t join public.handbook_chats c on c.id=t.chat_id where c.owner_id=auth.uid()),
  'feedback',(select count(*) from public.chat_feedback f join public.handbook_chats c on c.id=f.chat_id where c.owner_id=auth.uid()),
  'university_submissions',(select count(*) from public.university_submissions where owner_id=auth.uid()),
  'usage',(select count(*) from public.handbook_daily_usage where student=auth.uid()),
  'attachments',(select count(*) from public.student_profiles where owner_id=auth.uid() and photo is not null)+(select count(*) from public.university_submissions where owner_id=auth.uid())) into counts;
 update public.handbook_multipart_exports e set finalized=true where e.id=s.id;
 return jsonb_build_object('format','uniflyleaf.personal-data.manifest.v1','complete',true,'export_id',s.id,'exported_at',s.exported_at,
  'part_count',s.next_number-1,'part_format','uniflyleaf.personal-data.part.v1',
  'filename_pattern','uniflyleaf-'||s.id||'-part-{number}.json','chain_sha256',s.chain_sha256,'record_counts',counts,
  'reconstruction','Verify consecutive parts 1..part_count, payload SHA-256 and ordered hash chain; join decoded entry bytes by section/record_id/offset, verify total_bytes and record_counts, parse JSON records and fill referenced Base64 attachments.');
end; $$;
revoke all on function public.bump_handbook_export_version(),public.authorize_handbook_export(uuid),public.handbook_export_piece(jsonb,integer),public.build_handbook_export_part(jsonb),public.checked_handbook_multipart(uuid),public.download_handbook_export_part(uuid,text,integer),public.download_handbook_export_manifest(uuid,text) from public,anon,authenticated;
grant execute on function public.download_handbook_export_part(uuid,text,integer),public.download_handbook_export_manifest(uuid,text) to authenticated;
do $$ begin if exists(select 1 from pg_roles where rolname='service_role') then
execute 'revoke all on public.handbook_export_versions,public.handbook_multipart_exports,public.handbook_export_part_receipts from service_role';
execute 'revoke all on function public.bump_handbook_export_version(),public.authorize_handbook_export(uuid),public.handbook_export_piece(jsonb,integer),public.build_handbook_export_part(jsonb),public.checked_handbook_multipart(uuid),public.download_handbook_export_part(uuid,text,integer),public.download_handbook_export_manifest(uuid,text) from service_role';
end if;end $$;
notify pgrst,'reload schema';
commit;
