begin;

create schema pilot_private;
revoke all on schema pilot_private from public, anon, authenticated;

create table public.pilot_universities (
    id uuid primary key default gen_random_uuid(),
    slug text not null unique check (slug ~ '^[a-z0-9]+(-[a-z0-9]+)*$' and length(slug) <= 63),
    display_name text not null check (length(btrim(display_name)) between 1 and 160),
    status text not null default 'active' check (status in ('active', 'suspended')),
    created_at timestamptz not null default now(),
    updated_at timestamptz not null default now()
);

-- Single shared lock serializes student seat changes across the entire pilot.
create table pilot_private.platform_student_capacity (
    singleton boolean primary key default true check (singleton),
    rollout_student_cap integer not null default 10 check (rollout_student_cap between 0 and 100)
);
insert into pilot_private.platform_student_capacity default values;

create table public.pilot_entitlements (
    university_id uuid primary key references public.pilot_universities(id),
    rollout_seat_cap integer not null default 10 check (rollout_seat_cap between 0 and 100),
    admin_seat_cap integer not null default 2 check (admin_seat_cap >= 0)
);

create table public.pilot_invitations (
    id uuid primary key default gen_random_uuid(),
    university_id uuid not null references public.pilot_universities(id),
    email text not null check (email = lower(btrim(email)) and length(email) <= 254),
    role text not null check (role in ('student', 'university_admin')),
    token_hash bytea not null unique check (octet_length(token_hash) = 32),
    created_by uuid references auth.users(id) on delete set null,
    issued_by_platform boolean not null,
    created_at timestamptz not null,
    expires_at timestamptz not null check (expires_at > created_at),
    accepted_at timestamptz,
    accepted_by uuid references auth.users(id) on delete set null,
    revoked_at timestamptz,
    revoked_by uuid references auth.users(id) on delete set null,
    unique (university_id, id),
    check (accepted_at is null or revoked_at is null)
);
create index pilot_pending_invites on public.pilot_invitations(university_id, role, expires_at)
    where accepted_at is null and revoked_at is null;

create table public.pilot_memberships (
    university_id uuid not null references public.pilot_universities(id),
    user_id uuid not null references auth.users(id) on delete cascade,
    role text not null check (role in ('student', 'university_admin')),
    status text not null default 'active' check (status in ('active', 'revoked')),
    invitation_id uuid,
    activated_at timestamptz not null default now(),
    expires_at timestamptz,
    revoked_at timestamptz,
    revoked_by uuid references auth.users(id) on delete set null,
    created_at timestamptz not null default now(),
    updated_at timestamptz not null default now(),
    primary key (university_id, user_id),
    foreign key (university_id, invitation_id) references public.pilot_invitations(university_id, id),
    check (expires_at is null or expires_at > activated_at),
    check ((status = 'revoked') = (revoked_at is not null))
);
create index pilot_memberships_user on public.pilot_memberships(user_id, university_id);
create index pilot_active_seats on public.pilot_memberships(university_id, role, expires_at)
    where status = 'active';

alter table public.pilot_universities enable row level security;
alter table public.pilot_entitlements enable row level security;
alter table public.pilot_invitations enable row level security;
alter table public.pilot_memberships enable row level security;

create function pilot_private.touch_updated_at() returns trigger
language plpgsql set search_path = '' as $$
begin
    new.updated_at := pg_catalog.clock_timestamp();
    return new;
end;
$$;

create trigger pilot_university_updated before update on public.pilot_universities
for each row execute function pilot_private.touch_updated_at();
create trigger pilot_membership_updated before update on public.pilot_memberships
for each row execute function pilot_private.touch_updated_at();

-- No caller can supply the identity. Owner execution avoids recursion in membership RLS.
create function pilot_private.active_role(p_university uuid) returns text
language sql security definer set search_path = '' as $$
    select m.role
    from public.pilot_memberships m join public.pilot_universities u on u.id = m.university_id
    where m.university_id = p_university and m.user_id = auth.uid()
      and coalesce(auth.jwt()->>'is_anonymous', 'false') = 'false'
      and u.status = 'active' and m.status = 'active'
      and (m.expires_at is null or m.expires_at > pg_catalog.clock_timestamp())
$$;

create policy pilot_read_university on public.pilot_universities for select to authenticated
    using (pilot_private.active_role(id) is not null);
create policy pilot_read_own_membership on public.pilot_memberships for select to authenticated
    using (user_id = (select auth.uid()) and pilot_private.active_role(university_id) is not null);

-- All application writes that can add or remove seats lock the same university entitlement.
create function pilot_private.lock_capacity(p_university uuid) returns public.pilot_entitlements
language plpgsql set search_path = '' as $$
declare
    limits public.pilot_entitlements;
begin
    -- A new tuple version forces stale repeatable-read snapshots to abort.
    update pilot_private.platform_student_capacity set singleton = true where singleton;
    if not found then
        raise exception 'Pilot seat lock unavailable';
    end if;
    select e.* into limits from public.pilot_entitlements e join public.pilot_universities u on u.id = e.university_id
    where e.university_id = p_university and u.status = 'active'
    for update of e for share of u;
    return limits;
end;
$$;

create function pilot_private.seats(p_university uuid, p_role text, p_at timestamptz,
    out active bigint, out reserved bigint)
language sql stable set search_path = '' as $$
    select
      (select count(*) from public.pilot_memberships m
       where (p_university is null or m.university_id = p_university) and m.role = p_role and m.status = 'active'
         and (m.expires_at is null or m.expires_at > p_at)),
      (select count(*) from public.pilot_invitations i
       where (p_university is null or i.university_id = p_university) and i.role = p_role
         and i.accepted_at is null and i.revoked_at is null and i.expires_at > p_at)
$$;

-- Only the migration owner can access this internal entry point directly. The public
-- wrapper below passes false and can issue only student invitations for its own tenant.
create function pilot_private.issue_invitation(p_university uuid, p_email text, p_role text, p_platform boolean)
returns jsonb language plpgsql set search_path = '' as $$
declare
    limits public.pilot_entitlements;
    invitation_id uuid;
    token text;
    current_at timestamptz;
    target_email text := lower(btrim(p_email));
    usage record;
    platform_limit integer;
begin
    if not p_platform and pilot_private.active_role(p_university) is distinct from 'university_admin' then
        return jsonb_build_object('error', 'forbidden');
    end if;
    if target_email is null or length(target_email) > 254 or target_email !~ '^[^[:space:]@]+@[^[:space:]@]+$' then
        return jsonb_build_object('error', 'invalid_email');
    end if;
    limits := pilot_private.lock_capacity(p_university);
    if limits.university_id is null or
       (not p_platform and pilot_private.active_role(p_university) is distinct from 'university_admin') then
        return jsonb_build_object('error', 'forbidden');
    end if;
    current_at := pg_catalog.clock_timestamp();
    if exists (select 1 from public.pilot_invitations i
        where i.university_id = p_university and i.email = target_email
          and i.accepted_at is null and i.revoked_at is null and i.expires_at > current_at) then
        return jsonb_build_object('error', 'invite_pending');
    end if;
    select * into usage from pilot_private.seats(p_university, p_role, current_at);
    if usage.active + usage.reserved >=
       (case p_role when 'student' then limits.rollout_seat_cap else limits.admin_seat_cap end) then
        return jsonb_build_object('error', 'seat_limit');
    end if;
    if p_role = 'student' then
        select * into usage from pilot_private.seats(null, 'student', current_at);
        select rollout_student_cap into strict platform_limit from pilot_private.platform_student_capacity;
        if usage.active + usage.reserved >= platform_limit then
            return jsonb_build_object('error', 'seat_limit');
        end if;
    end if;
    token := replace(gen_random_uuid()::text || gen_random_uuid()::text, '-', '');
    insert into public.pilot_invitations
      (university_id, email, role, token_hash, created_by, issued_by_platform, created_at, expires_at)
    values (p_university, target_email, p_role, sha256(convert_to(token, 'UTF8')),
            auth.uid(), p_platform, current_at, current_at + interval '7 days')
    returning id into invitation_id;
    return jsonb_build_object('invitation_id', invitation_id, 'token', token,
                              'expires_at', current_at + interval '7 days');
end;
$$;

create function public.pilot_invite_student(p_university uuid, p_email text) returns jsonb
language sql security definer set search_path = '' as $$
    select pilot_private.issue_invitation(p_university, p_email, 'student', false)
$$;

create function public.pilot_accept_invitation(p_university uuid, p_token text) returns jsonb
language plpgsql security definer set search_path = '' as $$
declare
    identity_id uuid := auth.uid();
    confirmed_email text;
    limits public.pilot_entitlements;
    invitation public.pilot_invitations;
    invitation_id uuid;
    current_at timestamptz;
    usage record;
    platform_limit integer;
begin
    if identity_id is null or coalesce(auth.jwt()->>'is_anonymous', 'false') <> 'false' then
        return jsonb_build_object('error', 'forbidden');
    end if;
    if p_token is null or p_token !~ '^[0-9a-f]{64}$' then
        return jsonb_build_object('error', 'invitation_unavailable');
    end if;
    -- Look up the immutable tenant/token binding before taking a seat lock.
    select i.* into invitation from public.pilot_invitations i
    where i.university_id = p_university and i.token_hash = sha256(convert_to(p_token, 'UTF8'));
    if not found then
        return jsonb_build_object('error', 'invitation_unavailable');
    end if;
    select lower(btrim(u.email)) into confirmed_email from auth.users u
    where u.id = identity_id and u.email_confirmed_at is not null;
    if confirmed_email is distinct from invitation.email then
        return jsonb_build_object('error', 'invitation_unavailable');
    end if;

    invitation_id := invitation.id;
    limits := pilot_private.lock_capacity(p_university);
    current_at := pg_catalog.clock_timestamp();
    -- Repeat all mutable checks under the same lock used by issuance and revocation.
    select i.* into invitation from public.pilot_invitations i where i.id = invitation_id;
    if not found or limits.university_id is null or invitation.revoked_at is not null
       or invitation.accepted_at is not null or invitation.expires_at <= current_at then
        return jsonb_build_object('error', 'invitation_unavailable');
    end if;
    if pilot_private.active_role(p_university) is not null then
        return jsonb_build_object('error', 'already_member');
    end if;
    select * into usage from pilot_private.seats(p_university, invitation.role, current_at);
    -- Ordinarily this seat has already been reserved. Recheck the live ceiling
    -- anyway, including after the platform operator reduces a cap.
    if usage.active >= (case invitation.role when 'student' then limits.rollout_seat_cap else limits.admin_seat_cap end) then
        return jsonb_build_object('error', 'seat_limit');
    end if;
    if invitation.role = 'student' then
        select * into usage from pilot_private.seats(null, 'student', current_at);
        select rollout_student_cap into strict platform_limit from pilot_private.platform_student_capacity;
        if usage.active >= platform_limit then
            return jsonb_build_object('error', 'seat_limit');
        end if;
    end if;
    insert into public.pilot_memberships
      (university_id, user_id, role, invitation_id, activated_at)
    select p_university, identity_id, invitation.role, invitation.id, current_at
    from auth.users u where u.id = identity_id and u.email_confirmed_at is not null
      and lower(btrim(u.email)) = invitation.email
    on conflict (university_id, user_id) do update set
      role = excluded.role, invitation_id = excluded.invitation_id,
      activated_at = excluded.activated_at, expires_at = null, status = 'active',
      revoked_at = null, revoked_by = null;
    if not found then
        return jsonb_build_object('error', 'invitation_unavailable');
    end if;
    update public.pilot_invitations
    set accepted_at = current_at, accepted_by = identity_id where id = invitation.id;
    return jsonb_build_object('university_id', p_university, 'role', invitation.role);
end;
$$;

create function public.pilot_revoke_invitation(p_university uuid, p_invitation uuid) returns jsonb
language plpgsql security definer set search_path = '' as $$
begin
    if pilot_private.active_role(p_university) is distinct from 'university_admin' then
        return jsonb_build_object('error', 'forbidden');
    end if;
    if (pilot_private.lock_capacity(p_university)).university_id is null or
       pilot_private.active_role(p_university) is distinct from 'university_admin' then
        return jsonb_build_object('error', 'forbidden');
    end if;
    update public.pilot_invitations
    set revoked_at = pg_catalog.clock_timestamp(), revoked_by = auth.uid()
    where id = p_invitation and university_id = p_university and role = 'student'
      and accepted_at is null and revoked_at is null;
    if not found then
        return jsonb_build_object('error', 'invitation_unavailable');
    end if;
    return jsonb_build_object('status', 'revoked');
end;
$$;

create function public.pilot_revoke_student(p_university uuid, p_student uuid) returns jsonb
language plpgsql security definer set search_path = '' as $$
begin
    if pilot_private.active_role(p_university) is distinct from 'university_admin' then
        return jsonb_build_object('error', 'forbidden');
    end if;
    if (pilot_private.lock_capacity(p_university)).university_id is null or
       pilot_private.active_role(p_university) is distinct from 'university_admin' then
        return jsonb_build_object('error', 'forbidden');
    end if;
    update public.pilot_memberships set status = 'revoked',
        revoked_at = pg_catalog.clock_timestamp(), revoked_by = auth.uid()
    where university_id = p_university and user_id = p_student and role = 'student' and status = 'active';
    if not found then
        return jsonb_build_object('error', 'membership_unavailable');
    end if;
    return jsonb_build_object('status', 'revoked');
end;
$$;

create function public.pilot_seat_capacity(p_university uuid) returns jsonb
language sql security definer set search_path = '' as $$
    select coalesce((
        select jsonb_build_object(
            'absolute_student_cap', 100, 'rollout_seat_cap', e.rollout_seat_cap,
            'platform_rollout_seat_cap', cap.rollout_student_cap,
            'active_students', s.active, 'reserved_student_invites', s.reserved,
            'available_student_seats', greatest(0, least(e.rollout_seat_cap - s.active - s.reserved,
                                                       cap.rollout_student_cap - p.active - p.reserved)),
            'admin_seat_cap', e.admin_seat_cap, 'active_admins', a.active, 'reserved_admin_invites', a.reserved)
        from public.pilot_entitlements e
        cross join lateral pilot_private.seats(e.university_id, 'student', pg_catalog.statement_timestamp()) s
        cross join lateral pilot_private.seats(e.university_id, 'university_admin', pg_catalog.statement_timestamp()) a
        cross join pilot_private.platform_student_capacity cap
        cross join lateral pilot_private.seats(null, 'student', pg_catalog.statement_timestamp()) p
        where e.university_id = p_university and pilot_private.active_role(p_university) = 'university_admin'
    ), jsonb_build_object('error', 'forbidden'))
$$;

revoke all on public.pilot_universities, public.pilot_memberships, public.pilot_invitations,
    public.pilot_entitlements from public, anon, authenticated;
revoke all on all functions in schema pilot_private from public, anon, authenticated;
revoke all on function public.pilot_invite_student(uuid,text), public.pilot_accept_invitation(uuid,text),
    public.pilot_revoke_invitation(uuid,uuid), public.pilot_revoke_student(uuid,uuid),
    public.pilot_seat_capacity(uuid) from public, anon, authenticated;

-- Supabase projects can have broad default grants for service_role as well.
do $$
begin
    if exists (select 1 from pg_catalog.pg_roles where rolname = 'service_role') then
        revoke all on schema pilot_private from service_role;
        revoke all on all functions in schema pilot_private from service_role;
        revoke all on public.pilot_universities, public.pilot_memberships, public.pilot_invitations,
            public.pilot_entitlements from service_role;
        revoke all on function public.pilot_invite_student(uuid,text), public.pilot_accept_invitation(uuid,text),
            public.pilot_revoke_invitation(uuid,uuid), public.pilot_revoke_student(uuid,uuid),
            public.pilot_seat_capacity(uuid) from service_role;
    end if;
end;
$$;

grant select on public.pilot_universities, public.pilot_memberships to authenticated;
grant usage on schema pilot_private to authenticated;
grant execute on function pilot_private.active_role(uuid) to authenticated;
grant execute on function public.pilot_invite_student(uuid,text), public.pilot_accept_invitation(uuid,text),
    public.pilot_revoke_invitation(uuid,uuid), public.pilot_revoke_student(uuid,uuid),
    public.pilot_seat_capacity(uuid) to authenticated;

commit;
