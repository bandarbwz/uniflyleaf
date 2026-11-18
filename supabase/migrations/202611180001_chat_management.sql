-- Local candidate only. Apply before deploying the conversation-management API.
begin;
alter table public.handbook_chats add column pinned boolean not null default false;
alter table public.handbook_chats add column title_custom boolean not null default false;

create function public.handbook_chat_title(question text) returns text
language plpgsql immutable set search_path = '' as $title$
declare
  normalized text := trim(regexp_replace(regexp_replace(lower(question), '[^a-z0-9 ]', ' ', 'g'), '\s+', ' ', 'g'));
  topic jsonb;
begin
  for topic in select value from jsonb_array_elements('[{"title": "Late Exam Arrival", "patterns": ["exam", "late|arriv|reached|got to"]}, {"title": "Tuition Refund", "patterns": ["refund|money back|monay back"]}, {"title": "Student Pass Renewal", "patterns": ["visa|student pass", "renew|expir|expair"]}, {"title": "Repeating a Subject", "patterns": ["subject|course|module", "fail|repeat|retake|take.*again"]}, {"title": "Study Deferment", "patterns": ["defer|(pause|stop|break).*(stud|attend|university)|temporar.*(stud|attend|university)"]}, {"title": "Subject Registration", "patterns": ["add|drop|register|registration", "subject|course|module"]}, {"title": "Tuition Payments", "patterns": ["tuition|installment|instalment|payment|pay.*fees"]}, {"title": "Library Books", "patterns": ["(^| )(librar[a-z]*|borrow[a-z]*|books?)( |$)"]}, {"title": "Scholarship Support", "patterns": ["scholarship|loan"]}, {"title": "Student Visa", "patterns": ["visa|passport|student pass"]}, {"title": "Examination Rules", "patterns": ["exam|assessment|reassessment"]}, {"title": "Academic Results", "patterns": ["cgpa|gpa|grade|results"]}, {"title": "Graduation Requirements", "patterns": ["graduat"]}, {"title": "Attendance Requirements", "patterns": ["attend|absen"]}, {"title": "Student Accommodation", "patterns": ["accommodat|hostel"]}, {"title": "University Contacts", "patterns": ["contact|counsellor|counselor|adviser|advisor"]}]'::jsonb) loop
    if not exists (select 1 from jsonb_array_elements_text(topic->'patterns') p(pattern)
                   where normalized !~ pattern) then
      return topic->>'title';
    end if;
  end loop;
  return 'Student Enquiry';
end;
$title$;
revoke all on function public.handbook_chat_title(text) from public, anon;
create or replace function public.append_handbook_turn(cid uuid, expected integer, question text,
                                           answer jsonb, last_query text)
returns void language plpgsql security definer set search_path = '' as $$
begin
  if auth.uid() is null or length(question) not between 1 and 1000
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

create function public.manage_handbook_chat(cid uuid, action text, new_title text default null)
returns jsonb language plpgsql security definer set search_path = '' as $manage$
declare result public.handbook_chats;
begin
  if auth.uid() is null then raise sqlstate 'PT401' using message = 'Sign in again'; end if;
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
commit;
