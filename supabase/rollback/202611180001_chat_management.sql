-- Roll back the Phase 2 application first. Back up metadata before dropping columns.
-- Permanent deletions CANNOT be recovered by this rollback; restore from an appropriate backup.
begin;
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
    values(cid, auth.uid(), left(question,80)) on conflict do nothing;
  end if;
  update public.handbook_chats set revision = revision + 1, updated_at = now()
  where id = cid and owner_id = auth.uid() and revision = expected;
  if not found then raise sqlstate 'PT409' using message = 'Conversation changed or unavailable'; end if;
  insert into public.handbook_turns values (cid, expected+1, question, answer, last_query);
end;
$$;
drop function public.manage_handbook_chat(uuid,text,text);
drop function public.handbook_chat_title(text);
alter table public.handbook_chats drop column pinned, drop column title_custom;
commit;
