begin;
create table public.student_profiles (
 owner_id uuid primary key default auth.uid() references auth.users on delete cascade,
 name text not null check(length(trim(name)) between 1 and 100),
 university text not null default 'City University Malaysia' check(university='City University Malaysia'),
 photo bytea check(photo is null or (octet_length(photo) between 8 and 524288 and
 (substring(photo from 1 for 8)=decode('89504e470d0a1a0a','hex') or substring(photo from 1 for 3)=decode('ffd8ff','hex'))))
);
create table public.chat_feedback (
 id uuid primary key default gen_random_uuid(),
 chat_id uuid not null references public.handbook_chats on delete cascade,
 note text not null check(length(trim(note)) between 1 and 2000),
 created_at timestamptz not null default now()
);
create table public.university_submissions (
 id uuid primary key default gen_random_uuid(),
 owner_id uuid not null default auth.uid() references auth.users on delete cascade,
 name text not null check(length(trim(name)) between 1 and 160),
 handbook bytea not null check(octet_length(handbook) between 5 and 5242880 and substring(handbook from 1 for 5)=decode('255044462d','hex')),
 status text not null default 'pending_review',
 created_at timestamptz not null default now()
);
alter table public.student_profiles enable row level security;
alter table public.chat_feedback enable row level security;
alter table public.university_submissions enable row level security;
revoke all on public.student_profiles, public.chat_feedback, public.university_submissions from public,anon,authenticated;
grant select,insert(owner_id,name,university,photo),update(owner_id,name,university,photo) on public.student_profiles to authenticated;
grant select,insert(chat_id,note) on public.chat_feedback to authenticated;
grant select,insert(name,handbook) on public.university_submissions to authenticated;
create policy own_profile on public.student_profiles to authenticated using(owner_id=auth.uid()) with check(owner_id=auth.uid());
create policy own_feedback on public.chat_feedback to authenticated using(exists(select 1 from public.handbook_chats c where c.id=chat_id and c.owner_id=auth.uid())) with check(exists(select 1 from public.handbook_chats c where c.id=chat_id and c.owner_id=auth.uid()));
create policy own_submission on public.university_submissions to authenticated using(owner_id=auth.uid()) with check(owner_id=auth.uid());
-- Serialize admissions to the existing pilot storage budget.
create function public.check_handbook_capacity() returns trigger language plpgsql security definer set search_path='' as $$
begin
 perform pg_advisory_xact_lock(7111102);
 if (select count(*)>=100 or coalesce(sum(octet_length(handbook)),0)+octet_length(new.handbook)>104857600 from public.university_submissions) then
 raise sqlstate 'PT503' using message='Submission storage is full';
 end if;
 return new;
end; $$;
revoke all on function public.check_handbook_capacity() from public,anon,authenticated;
create trigger check_handbook_capacity before insert on public.university_submissions for each row execute function public.check_handbook_capacity();
commit;
