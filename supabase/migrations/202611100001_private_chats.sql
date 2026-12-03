begin;
create table public.handbook_chats (
  id uuid primary key,
  owner_id uuid not null references auth.users(id) on delete cascade,
  title text not null,
  revision integer not null default 0,
  updated_at timestamptz not null default now()
);
create index handbook_chat_sidebar on public.handbook_chats(owner_id, updated_at desc);
create table public.handbook_turns (
  chat_id uuid references public.handbook_chats(id) on delete cascade,
  turn integer not null,
  question text not null,
  answer jsonb not null,
  last_query text not null,
  primary key (chat_id, turn)
);
alter table public.handbook_chats enable row level security;
alter table public.handbook_turns enable row level security;
revoke all on public.handbook_chats, public.handbook_turns from public, anon, authenticated;
grant select on public.handbook_chats, public.handbook_turns to authenticated;
create policy own_chats on public.handbook_chats for select to authenticated
using (owner_id = (select auth.uid()));
create policy own_turns on public.handbook_turns for select to authenticated
using (exists (select 1 from public.handbook_chats c where c.id = chat_id));

-- Store both sides of the exchange atomically. A stale turn cannot overwrite a later one.
create function public.append_handbook_turn(cid uuid, expected integer, question text,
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
revoke all on function public.append_handbook_turn(uuid,integer,text,jsonb,text) from public, anon;
grant execute on function public.append_handbook_turn(uuid,integer,text,jsonb,text) to authenticated;
commit;
