begin;
create table public.handbook_daily_usage (
  student uuid not null references auth.users(id) on delete cascade,
  day date not null,
  used integer not null check (used between 1 and 10),
  primary key (student, day)
);
alter table public.handbook_daily_usage enable row level security;
revoke all on public.handbook_daily_usage from public, anon, authenticated;

create function public.handbook_quota() returns jsonb
language sql stable security definer set search_path = '' as $$
  with period as (select (now() at time zone 'Asia/Kuala_Lumpur')::date as day)
  select jsonb_build_object('limit',10,'used',coalesce(u.used,0),'remaining',10-coalesce(u.used,0),
    'resets_at',(p.day+1)::timestamp at time zone 'Asia/Kuala_Lumpur')
  from period p left join public.handbook_daily_usage u on u.day=p.day and u.student=auth.uid()
$$;

-- Called inside the same transaction that saves the turn, including older clients.
create function public.charge_handbook_turn() returns trigger
language plpgsql security definer set search_path = '' as $$
begin
  insert into public.handbook_daily_usage as u(student, day, used)
  values(auth.uid(), (now() at time zone 'Asia/Kuala_Lumpur')::date, 1)
  on conflict(student, day) do update set used=u.used+1 where u.used<10;
  if not found then raise sqlstate 'PT429' using message='Daily student quota reached'; end if;
  return new;
end;
$$;
create trigger handbook_charge after insert on public.handbook_turns
for each row execute function public.charge_handbook_turn();
create function public.save_handbook_turn(cid uuid, expected integer, question text, answer jsonb, last_query text)
returns jsonb language plpgsql security invoker set search_path='' as $$
begin
  perform public.append_handbook_turn(cid,expected,question,answer,last_query);
  return public.handbook_quota();
end;
$$;
revoke all on function public.charge_handbook_turn(), public.handbook_quota(), public.save_handbook_turn(uuid,integer,text,jsonb,text) from public, anon, authenticated;
grant execute on function public.handbook_quota(), public.save_handbook_turn(uuid,integer,text,jsonb,text) to authenticated;
commit;
