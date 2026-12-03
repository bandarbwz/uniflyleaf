begin;

create schema if not exists extensions;
create extension if not exists pgcrypto with schema extensions;

alter table public.pilot_universities drop constraint pilot_universities_status_check,
    add check (status in ('active','suspended','setup_only'));
alter table public.pilot_invitations drop constraint pilot_invitations_role_check,
    add check (role in ('student','university_admin','university_owner'));
create unique index pilot_first_owner_invitation on public.pilot_invitations(university_id)
    where role='university_owner' and accepted_at is null and revoked_at is null;

create table pilot_private.platform_owners (
    user_id uuid primary key references auth.users(id) on delete cascade
);

create table pilot_private.university_applications (
    id uuid primary key default gen_random_uuid(),
    kind text not null check (kind in ('demo','application')),
    details jsonb not null,
    fingerprint bytea not null unique,
    status text not null default 'submitted' check (status in ('submitted','under_review','approved','rejected')),
    created_at timestamptz not null default clock_timestamp()
);
create table pilot_private.university_application_rates (
    bucket text not null,
    hour timestamptz not null,
    attempts integer not null,
    primary key (bucket,hour)
);
create table pilot_private.university_onboarding (
    university_id uuid primary key references public.pilot_universities(id),
    application_id uuid not null unique references pilot_private.university_applications(id),
    status text not null default 'owner_invitation_pending' check (
        status in ('owner_invitation_pending','setup_in_progress','awaiting_final_activation','activated')),
    current_stage integer not null default 1 check (current_stage between 1 and 4),
    completed_stages integer[] not null default '{}',
    submitted_at timestamptz,
    activated_at timestamptz
);
create table pilot_private.platform_onboarding_audit (
    id bigint generated always as identity primary key,
    application_id uuid not null references pilot_private.university_applications(id),
    university_id uuid references public.pilot_universities(id),
    actor_id uuid,
    action text not null,
    occurred_at timestamptz not null default clock_timestamp()
);
create table pilot_private.onboarding_domain_challenges (
    university_id uuid not null references public.pilot_universities(id),
    domain text not null,
    expected_digest bytea not null,
    expires_at timestamptz not null,
    consumed_at timestamptz,
    primary key (university_id,domain)
);
create table pilot_private.onboarding_preview_usage (
    university_id uuid not null references public.pilot_universities(id),
    day date not null,
    attempts integer not null check (attempts between 1 and 5),
    primary key (university_id,day)
);

-- Local workers are provisioned by the disposable demo launcher only.
create table pilot_private.onboarding_mock_config (
    singleton boolean primary key default true check (singleton),
    worker_digest bytea not null check (octet_length(worker_digest)=32),
    encryption_key text not null check (encryption_key ~ '^[a-f0-9]{64}$')
);
create table pilot_private.invitation_delivery (
    id uuid primary key default gen_random_uuid(),
    invitation_id uuid not null references public.pilot_invitations(id),
    token_hash bytea not null,
    encrypted_token bytea,
    state text not null default 'queued' check (state in ('queued','retry','delivered','obsolete')),
    attempts integer not null default 0,
    created_at timestamptz not null default clock_timestamp(),
    unique(invitation_id,token_hash)
);
create table pilot_private.mock_invitation_receipts (
    delivery_id uuid primary key references pilot_private.invitation_delivery(id),
    delivered_at timestamptz not null default clock_timestamp()
);
create index invite_delivery_ready on pilot_private.invitation_delivery(created_at,id)
    where state in ('queued','retry');

alter table pilot_private.platform_owners enable row level security;
alter table pilot_private.university_applications enable row level security;
alter table pilot_private.university_application_rates enable row level security;
alter table pilot_private.university_onboarding enable row level security;
alter table pilot_private.platform_onboarding_audit enable row level security;
alter table pilot_private.onboarding_domain_challenges enable row level security;
alter table pilot_private.onboarding_preview_usage enable row level security;
alter table pilot_private.onboarding_mock_config enable row level security;
alter table pilot_private.invitation_delivery enable row level security;
alter table pilot_private.mock_invitation_receipts enable row level security;
revoke all on pilot_private.platform_owners,pilot_private.university_applications,pilot_private.university_application_rates,
    pilot_private.university_onboarding,pilot_private.platform_onboarding_audit,pilot_private.onboarding_domain_challenges,
    pilot_private.onboarding_preview_usage,pilot_private.onboarding_mock_config,pilot_private.invitation_delivery,
    pilot_private.mock_invitation_receipts from public,anon,authenticated,service_role;

create function pilot_private.is_platform_owner()
returns boolean language sql stable set search_path='' as $$
    select coalesce(auth.jwt()->>'is_anonymous','false')='false'
        and exists(select 1 from pilot_private.platform_owners where user_id=auth.uid())
$$;

create or replace function pilot_private.active_role(p_university uuid)
returns text language sql security definer set search_path='' as $$
    select m.role from public.pilot_memberships m join public.pilot_universities u on u.id=m.university_id
    where (m.university_id,m.user_id)=(p_university,auth.uid())
        and coalesce(auth.jwt()->>'is_anonymous','false')='false'
        and m.status='active' and (m.expires_at is null or m.expires_at>clock_timestamp())
        and (u.status='active' or (u.status='setup_only' and m.role='university_admin' and exists(
            select 1 from pilot_private.dashboard_access d where
                (d.university_id,d.user_id,d.access_kind)=(m.university_id,m.user_id,'owner'))))
$$;

create function pilot_private.lock_setup_capacity(p_university uuid)
returns public.pilot_entitlements language plpgsql set search_path='' as $$
declare limits public.pilot_entitlements;
begin
    -- Share the same transaction fence as live seat mutations and activation.
    update pilot_private.platform_student_capacity set singleton=true where singleton;
    if not found then raise exception 'Pilot seat lock unavailable'; end if;
    select e.* into limits from public.pilot_entitlements e join public.pilot_universities u on u.id=e.university_id
        where e.university_id=p_university and (u.status='active'
            or (u.status='setup_only' and pilot_private.team_is_owner(p_university)))
        for update of e for share of u;
    return limits;
end $$;

create or replace function pilot_private.seats(p_university uuid,p_role text,p_at timestamptz,
    out active bigint,out reserved bigint)
language sql stable set search_path='' as $$
    select (select count(*) from public.pilot_memberships m
       where (p_university is null or m.university_id=p_university) and m.role=p_role and m.status='active'
         and (m.expires_at is null or m.expires_at>p_at)),
      (select count(*) from public.pilot_invitations i
       where (p_university is null or i.university_id=p_university)
         and (i.role=p_role or (p_role='university_admin' and i.role='university_owner'))
         and i.accepted_at is null and i.revoked_at is null and i.expires_at>p_at)
$$;

create function pilot_private.onboarding_worker(p_worker text)
returns boolean language sql stable set search_path='' as $$
    select char_length(p_worker)=64 and exists (select 1 from pilot_private.onboarding_mock_config
        where worker_digest=sha256(convert_to(p_worker,'UTF8')))
$$;

create function pilot_private.queue_invitation(p_invitation uuid,p_token text)
returns void language plpgsql set search_path='' as $$
declare secret text; crypto_schema text; encrypted bytea;
begin
    select encryption_key into secret from pilot_private.onboarding_mock_config;
    if not found then return; end if;
    select n.nspname into strict crypto_schema from pg_extension e join pg_namespace n on n.oid=e.extnamespace
        where e.extname='pgcrypto';
    execute format('select %I.pgp_sym_encrypt($1,$2,$3)',crypto_schema)
        into encrypted using p_token,secret,'cipher-algo=aes256,compress-algo=0';
    insert into pilot_private.invitation_delivery(invitation_id,token_hash,encrypted_token)
        values(p_invitation,sha256(convert_to(p_token,'UTF8')),encrypted) on conflict do nothing;
end $$;

create function pilot_private.suppress_old_invitation_delivery()
returns trigger language plpgsql set search_path='' as $$
begin
    update pilot_private.invitation_delivery set state='obsolete',encrypted_token=null
    where invitation_id=new.id and (token_hash<>new.token_hash or new.revoked_at is not null or new.accepted_at is not null)
        and state<>'obsolete';
    return new;
end $$;
create trigger prevent_obsolete_delivery after update of token_hash,revoked_at,accepted_at on public.pilot_invitations
    for each row execute function pilot_private.suppress_old_invitation_delivery();

-- This mock provider inserts one durable receipt per delivery ID. Both the
-- send and its acknowledgement are in the same transaction.
create function public.pilot_mock_delivery(p_worker text,p_fail boolean)
returns jsonb language plpgsql security definer set search_path='' as $$
declare job record; invitation public.pilot_invitations; current_job pilot_private.invitation_delivery;
    delivered integer:=0; retries integer:=0; obsolete integer:=0;
begin
    if not pilot_private.is_platform_owner() or not coalesce(pilot_private.onboarding_worker(p_worker),false) then
        return jsonb_build_object('error','forbidden');
    end if;
    for job in select id,invitation_id from pilot_private.invitation_delivery
        where state in ('queued','retry') order by created_at,id limit 100 loop
        select * into invitation from public.pilot_invitations where id=job.invitation_id for update skip locked;
        if not found then continue; end if;
        select * into current_job from pilot_private.invitation_delivery where id=job.id for update;
        if not found or current_job.state not in ('queued','retry') then continue; end if;
        if invitation.expires_at<=clock_timestamp() or invitation.accepted_at is not null
            or invitation.revoked_at is not null or invitation.token_hash<>current_job.token_hash then
            update pilot_private.invitation_delivery set state='obsolete',encrypted_token=null where id=job.id;
            obsolete:=obsolete+1;
        elsif p_fail is true then
            update pilot_private.invitation_delivery set state='retry',attempts=attempts+1 where id=job.id;
            retries:=retries+1;
        else
            insert into pilot_private.mock_invitation_receipts(delivery_id) values(job.id) on conflict do nothing;
            update pilot_private.invitation_delivery set state='delivered',attempts=attempts+1 where id=job.id;
            delivered:=delivered+1;
        end if;
    end loop;
    -- Expired delivered messages become unreadable independently of retry state.
    update pilot_private.invitation_delivery d set state='obsolete',encrypted_token=null
      where d.state='delivered' and exists(select 1 from public.pilot_invitations i
        where i.id=d.invitation_id and i.expires_at<=clock_timestamp());
    return jsonb_build_object('delivered',delivered,'retries',retries,'obsolete',obsolete);
end $$;

create function public.pilot_mock_inbox(p_worker text)
returns jsonb language plpgsql security definer set search_path='' as $$
declare email text; secret text; crypto_schema text; entries jsonb;
begin
    if not coalesce(pilot_private.onboarding_worker(p_worker),false) then return jsonb_build_object('error','forbidden'); end if;
    email:=pilot_private.student_verified_email();
    if email is null then return jsonb_build_object('invitations','[]'::jsonb); end if;
    select encryption_key into strict secret from pilot_private.onboarding_mock_config;
    select n.nspname into strict crypto_schema from pg_extension e join pg_namespace n on n.oid=e.extnamespace
        where e.extname='pgcrypto';
    execute format($query$select coalesce(jsonb_agg(jsonb_build_object(
        'university_id',i.university_id,'university',u.display_name,'role',i.role,
        'token',%I.pgp_sym_decrypt(d.encrypted_token,$1),'expires_at',i.expires_at) order by i.created_at desc),'[]')
        from pilot_private.invitation_delivery d join pilot_private.mock_invitation_receipts m on m.delivery_id=d.id
        join public.pilot_invitations i on i.id=d.invitation_id join public.pilot_universities u on u.id=i.university_id
        where i.email=$2 and d.state='delivered' and i.token_hash=d.token_hash
            and i.expires_at>clock_timestamp() and i.revoked_at is null and i.accepted_at is null$query$,crypto_schema)
        into entries using secret,email;
    return jsonb_build_object('invitations',entries);
end $$;

-- Only the disposable loopback launcher calls this private function. Validation
-- belongs to its bounded HTTP boundary and deduplication/rate limits belong here.
create function pilot_private.submit_university_application(p_data jsonb,p_bucket text)
returns jsonb language plpgsql set search_path='' as $$
declare fingerprint bytea; admitted integer; application uuid;
begin
    if p_bucket is null or p_bucket !~ '^[a-f0-9]{64}$' or p_data->>'kind' not in ('demo','application')
        or octet_length(p_data::text)>8000 then return jsonb_build_object('error','invalid_input'); end if;
    delete from pilot_private.university_application_rates where hour<date_trunc('hour',now())-interval '1 day';
    insert into pilot_private.university_application_rates as r values(p_bucket,date_trunc('hour',now()),1)
        on conflict (bucket,hour) do update set attempts=r.attempts+1 where r.attempts<10
        returning attempts into admitted;
    if admitted is null then return jsonb_build_object('error','application_rate'); end if;
    fingerprint:=sha256(convert_to(jsonb_build_array(p_data->>'kind',p_data->>'website_host',p_data->>'email')::text,'UTF8'));
    insert into pilot_private.university_applications(kind,details,fingerprint)
        values(p_data->>'kind',p_data,fingerprint) on conflict do nothing returning id into application;
    if application is not null then
        insert into pilot_private.platform_onboarding_audit(application_id,action)
            values(application,'submitted');
    end if;
    return jsonb_build_object('status','received');
end $$;

create function pilot_private.onboarding_audit(p_university uuid,p_action text,p_stage integer default null)
returns void language sql set search_path='' as $$
    insert into pilot_private.knowledge_audit(university_id,document_id,action,actor_id,detail)
        values(p_university,p_university,p_action,auth.uid(),jsonb_strip_nulls(jsonb_build_object('stage',p_stage)))
$$;

create function pilot_private.onboarding_requirements(p_university uuid)
returns jsonb language sql stable set search_path='' as $$
    select jsonb_build_object(
        'branding',exists(select 1 from pilot_private.branding_state where university_id=p_university and published_version is not null),
        'knowledge',exists(select 1 from pilot_private.knowledge_versions k where university_id=p_university
            and pilot_private.knowledge_version_current(k.university_id,k.document_id,k.version,clock_timestamp())),
        'students',exists(select 1 from pilot_private.student_registration_settings where university_id=p_university)
            and exists(select 1 from pilot_private.student_usage_limits where university_id=p_university and user_id is null))
$$;

create function public.pilot_platform_applications(p_worker text)
returns jsonb language sql stable security definer set search_path='' as $$
    select case when pilot_private.is_platform_owner() and coalesce(pilot_private.onboarding_worker(p_worker),false)
      then jsonb_build_object('applications',coalesce((
        select jsonb_agg(to_jsonb(a) order by a.created_at desc) from (
            select r.id,r.kind,r.status,r.details,r.created_at,o.university_id,o.status as onboarding_status,
                u.status as access_status,i.expires_at as invitation_expires_at
            from pilot_private.university_applications r
            left join pilot_private.university_onboarding o on o.application_id=r.id
            left join public.pilot_universities u on u.id=o.university_id
            left join public.pilot_invitations i on i.university_id=u.id and i.role='university_owner'
                and i.accepted_at is null and i.revoked_at is null
            order by r.created_at desc,r.id desc limit 100
        ) a),'[]'))
      else jsonb_build_object('error','forbidden') end
$$;

create function public.pilot_platform_onboarding(p_application uuid,p_action text,p_slug text,p_worker text)
returns jsonb language plpgsql security definer set search_path='' as $$
declare application pilot_private.university_applications; setup pilot_private.university_onboarding;
    tenant uuid; invitation uuid; token text; moment timestamptz; requirements jsonb; preexisting public.pilot_invitations;
begin
    if not pilot_private.is_platform_owner() or not coalesce(pilot_private.onboarding_worker(p_worker),false) then
        return jsonb_build_object('error','forbidden');
    end if;
    select * into application from pilot_private.university_applications where id=p_application for update;
    if not found then return jsonb_build_object('error','onboarding_unavailable'); end if;
    select * into setup from pilot_private.university_onboarding where application_id=p_application for update;
    tenant:=setup.university_id;
    if p_action='review' and application.kind='application' and application.status='submitted' then
        update pilot_private.university_applications set status='under_review' where id=p_application;
    elsif p_action in ('approve','reject') and application.status='under_review' then
        update pilot_private.university_applications set status=case when p_action='approve' then 'approved' else 'rejected' end
            where id=p_application;
    elsif p_action='provision' and application.status='approved' and tenant is null then
        if p_slug is null or length(p_slug)>63 or p_slug !~ '^[a-z0-9]+(-[a-z0-9]+)*$' then
            return jsonb_build_object('error','invalid_input');
        end if;
        insert into public.pilot_universities(slug,display_name,status) values(p_slug,application.details->>'university','setup_only')
            on conflict (slug) do nothing returning id into tenant;
        if tenant is null then return jsonb_build_object('error','onboarding_slug_taken'); end if;
        insert into public.pilot_entitlements(university_id) values(tenant);
        insert into pilot_private.university_onboarding(university_id,application_id) values(tenant,p_application);
        perform pilot_private.onboarding_audit(tenant,'university_provisioned');
    elsif p_action in ('invite_owner','resend_owner','revoke_owner') and setup.status='owner_invitation_pending' then
        perform 1 from public.pilot_entitlements where university_id=tenant for update;
        if exists(select 1 from pilot_private.dashboard_access where university_id=tenant and access_kind='owner') then
            return jsonb_build_object('error','invalid_state');
        end if;
        select * into preexisting from public.pilot_invitations where university_id=tenant and role='university_owner'
            and accepted_at is null and revoked_at is null for update;
        if (p_action='invite_owner')=(preexisting.id is not null) then return jsonb_build_object('error','invalid_state'); end if;
        moment:=clock_timestamp();
        if p_action='revoke_owner' then
            update public.pilot_invitations set revoked_at=moment,revoked_by=auth.uid() where id=preexisting.id;
        else
            if (select active+reserved from pilot_private.seats(tenant,'university_admin',moment))
                -(case when preexisting.expires_at>moment then 1 else 0 end)
                >=(select admin_seat_cap from public.pilot_entitlements where university_id=tenant) then
                return jsonb_build_object('error','seat_limit');
            end if;
            token:=replace(gen_random_uuid()::text||gen_random_uuid()::text,'-','');
            if preexisting.id is null then
                insert into public.pilot_invitations(university_id,email,role,token_hash,created_by,issued_by_platform,created_at,expires_at)
                    values(tenant,application.details->>'email','university_owner',sha256(convert_to(token,'UTF8')),
                        auth.uid(),true,moment,moment+interval '7 days') returning id into invitation;
            else
                invitation:=preexisting.id;
                update public.pilot_invitations set token_hash=sha256(convert_to(token,'UTF8')),expires_at=moment+interval '7 days'
                    where id=invitation;
            end if;
            perform pilot_private.queue_invitation(invitation,token);
        end if;
        perform pilot_private.onboarding_audit(tenant,'onboarding_'||p_action);
    elsif p_action='activate' and setup.status='awaiting_final_activation' then
        -- Mutations in the existing modules lock the university before source metadata.
        perform 1 from public.pilot_universities where id=tenant and status='setup_only' for update;
        if not found then return jsonb_build_object('error','invalid_state'); end if;
        perform pg_advisory_xact_lock(hashtextextended(tenant::text,220105));
        requirements:=pilot_private.onboarding_requirements(tenant);
        if requirements<>'{"branding":true,"knowledge":true,"students":true}'::jsonb then
            return jsonb_build_object('error','onboarding_incomplete');
        end if;
        if not exists(select 1 from public.pilot_memberships m join pilot_private.dashboard_access d using(university_id,user_id)
            where m.university_id=tenant and m.role='university_admin' and m.status='active' and d.access_kind='owner'
                and (m.expires_at is null or m.expires_at>clock_timestamp())) then
            return jsonb_build_object('error','onboarding_incomplete');
        end if;
        update public.pilot_universities set status='active' where id=tenant;
        update pilot_private.university_onboarding set status='activated',activated_at=clock_timestamp() where university_id=tenant;
        perform pilot_private.onboarding_audit(tenant,'university_activated');
    else
        return jsonb_build_object('error','invalid_state');
    end if;
    insert into pilot_private.platform_onboarding_audit(application_id,university_id,actor_id,action)
        values(p_application,tenant,auth.uid(),p_action);
    return jsonb_build_object('status','updated','university_id',tenant);
end $$;

create function public.pilot_first_owner_accept(p_university uuid,p_token text)
returns jsonb language plpgsql security definer set search_path='' as $$
declare identity uuid:=auth.uid(); setup pilot_private.university_onboarding;
    invitation public.pilot_invitations; verified text; moment timestamptz; limits public.pilot_entitlements;
begin
    if identity is null or coalesce(auth.jwt()->>'is_anonymous','false')<>'false' then
        return jsonb_build_object('error','forbidden');
    end if;
    if p_token is null or p_token !~ '^[a-f0-9]{64}$' then return jsonb_build_object('error','invitation_unavailable'); end if;
    select lower(btrim(email)) into verified from auth.users where id=identity and email_confirmed_at is not null;
    if verified is null then return jsonb_build_object('error','invitation_unavailable'); end if;
    select * into setup from pilot_private.university_onboarding where university_id=p_university for update;
    if setup.status is distinct from 'owner_invitation_pending' then
        return jsonb_build_object('error','invitation_unavailable');
    end if;
    perform public.lock_account_for_sensitive_operation();
    select e.* into limits from public.pilot_entitlements e join public.pilot_universities u on u.id=e.university_id
        where u.id=p_university and u.status='setup_only' for update of e for share of u;
    if not found then return jsonb_build_object('error','invitation_unavailable'); end if;
    moment:=clock_timestamp();
    select * into invitation from public.pilot_invitations
        where university_id=p_university and role='university_owner' and issued_by_platform
            and email=verified and token_hash=sha256(convert_to(p_token,'UTF8'))
            and revoked_at is null and accepted_at is null and expires_at>moment for update;
    if not found or not exists(select 1 from pilot_private.platform_owners where user_id=invitation.created_by)
        or exists(select 1 from pilot_private.dashboard_access where university_id=p_university and access_kind='owner') then
        return jsonb_build_object('error','invitation_unavailable');
    end if;
    if (select active+reserved from pilot_private.seats(p_university,'university_admin',moment))>limits.admin_seat_cap then
        return jsonb_build_object('error','seat_limit');
    end if;
    insert into public.pilot_memberships(university_id,user_id,role,invitation_id,activated_at)
        select p_university,identity,'university_admin',invitation.id,moment from auth.users
        where id=identity and email_confirmed_at is not null and lower(btrim(email))=invitation.email
        on conflict (university_id,user_id) do nothing;
    if not found then return jsonb_build_object('error','invitation_unavailable'); end if;
    insert into pilot_private.dashboard_access values(p_university,identity,'owner');
    update public.pilot_invitations set accepted_by=identity,accepted_at=moment where id=invitation.id;
    update pilot_private.university_onboarding set status='setup_in_progress' where university_id=p_university;
    perform pilot_private.onboarding_audit(p_university,'onboarding_owner_accepted');
    return jsonb_build_object('university_id',p_university,'role','university_owner');
end $$;

create function public.pilot_contexts()
returns jsonb language sql stable security definer set search_path='' as $$
    select case when auth.uid() is null or coalesce(auth.jwt()->>'is_anonymous','false')<>'false'
      then jsonb_build_object('error','forbidden')
      else jsonb_build_object('contexts',
        case when pilot_private.is_platform_owner() then
            jsonb_build_array(jsonb_build_object('id','platform','role','platform_owner','name','Platform Owner'))
        else '[]'::jsonb end ||coalesce((
            select jsonb_agg(to_jsonb(c) order by c.name,c.id) from (
                select u.id, u.display_name as name, u.slug,
                    case when pilot_private.team_is_owner(u.id) then 'university_owner' else m.role end as role,
                    o.status as onboarding_status
                from public.pilot_memberships m join public.pilot_universities u on u.id=m.university_id
                left join pilot_private.university_onboarding o on o.university_id=u.id
                where m.user_id=auth.uid() and pilot_private.active_role(u.id) is not null
            ) c),'[]'),
        'restrictions',coalesce((
            select jsonb_agg(jsonb_build_object('status',case when r.status='rejected' then 'rejected'
                when m.status<>'active' then m.status when u.status<>'active' then 'inactive'
                else 'expired' end,'name',u.display_name) order by u.display_name)
            from public.pilot_memberships m join public.pilot_universities u on u.id=m.university_id
            left join pilot_private.student_registrations r
                on (r.university_id,r.user_id)=(m.university_id,m.user_id)
            where m.user_id=auth.uid() and pilot_private.active_role(u.id) is null),'[]')) end
$$;

create function public.pilot_context_select(p_context text)
returns jsonb language plpgsql stable security definer set search_path='' as $$
declare selected jsonb; contents jsonb;
begin
    contents:=public.pilot_contexts();
    if contents?'error' then return contents; end if;
    select value into selected from jsonb_array_elements(contents->'contexts') where value->>'id'=p_context;
    if not found then return jsonb_build_object('error','forbidden'); end if;
    if selected->>'role' in ('university_owner','university_admin') then
        selected:=selected||jsonb_build_object('access',public.pilot_admin_access((selected->>'id')::uuid));
    end if;
    return selected;
end $$;

create function public.pilot_onboarding_status(p_university uuid)
returns jsonb language plpgsql stable security definer set search_path='' as $$
declare result jsonb;
begin
    if not pilot_private.team_is_owner(p_university) then return jsonb_build_object('error','forbidden'); end if;
    select jsonb_build_object('status',o.status,'current_stage',o.current_stage,'access_status',u.status,
        'requirements',pilot_private.onboarding_requirements(p_university),'completed_stages',o.completed_stages,
        'preview_remaining',5-coalesce((select attempts from pilot_private.onboarding_preview_usage
            where university_id=p_university and day=pilot_private.usage_day(statement_timestamp())),0),
        'capacity',pilot_private.student_capacity(p_university,statement_timestamp()),
        'verified_domains',pilot_private.student_registration_config(p_university)->'domains')
        into result from pilot_private.university_onboarding o join public.pilot_universities u on u.id=o.university_id
        where o.university_id=p_university;
    return coalesce(result,jsonb_build_object('error','onboarding_unavailable'));
end $$;

create function public.pilot_onboarding_save(p_university uuid,p_stage integer,p_submit boolean)
returns jsonb language plpgsql security definer set search_path='' as $$
declare setup pilot_private.university_onboarding; ready jsonb; achieved integer;
begin
    if not pilot_private.team_is_owner(p_university) then return jsonb_build_object('error','forbidden'); end if;
    select * into setup from pilot_private.university_onboarding where university_id=p_university for update;
    if not found then return jsonb_build_object('error','onboarding_unavailable'); end if;
    if not pilot_private.team_lock_owner(p_university) then return jsonb_build_object('error','forbidden'); end if;
    if p_stage is null or p_stage not between 1 and 4 or p_submit is null or setup.status<>'setup_in_progress'
        then return jsonb_build_object('error','invalid_state'); end if;
    perform pg_advisory_xact_lock_shared(hashtextextended(p_university::text,220105));
    ready:=pilot_private.onboarding_requirements(p_university);
    if p_submit and ready<>'{"branding":true,"knowledge":true,"students":true}'::jsonb then
        return jsonb_build_object('error','onboarding_incomplete');
    end if;
    for achieved in select stage from (values (1,'branding'),(2,'knowledge'),(3,'students')) steps(stage,area)
        where ready->area='true'::jsonb and not stage=any(setup.completed_stages) loop
        setup.completed_stages:=array_append(setup.completed_stages,achieved);
        perform pilot_private.onboarding_audit(p_university,'onboarding_stage_completed',achieved);
    end loop;
    if p_submit then
        update pilot_private.university_onboarding set status='awaiting_final_activation',current_stage=4,
            completed_stages=array_append(setup.completed_stages,4),submitted_at=clock_timestamp() where university_id=p_university;
        perform pilot_private.onboarding_audit(p_university,'onboarding_submitted',4);
    else
        update pilot_private.university_onboarding set current_stage=p_stage,
            completed_stages=setup.completed_stages where university_id=p_university;
    end if;
    return public.pilot_onboarding_status(p_university);
end $$;

create function public.pilot_domain_action(p_university uuid,p_domain text,p_action text,p_worker text,p_record text)
returns jsonb language plpgsql security definer set search_path='' as $$
declare domain_name text:=lower(rtrim(btrim(p_domain),'.')); token text; challenge pilot_private.onboarding_domain_challenges;
    removed boolean;
begin
    if not pilot_private.team_is_owner(p_university) or not coalesce(pilot_private.onboarding_worker(p_worker),false) then
        return jsonb_build_object('error','forbidden');
    end if;
    if domain_name is null or length(domain_name)>240
        or domain_name !~ '^([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+invalid$' then
        return jsonb_build_object('error','invalid_input');
    end if;
    if (pilot_private.lock_setup_capacity(p_university)).university_id is null
        or not pilot_private.team_lock_owner(p_university) then return jsonb_build_object('error','forbidden'); end if;
    if p_action='start' then
        if exists(select 1 from pilot_private.student_verified_domains where domain=domain_name) then
            return jsonb_build_object('error','domain_unavailable');
        end if;
        token:='uniflyleaf='||replace(gen_random_uuid()::text||gen_random_uuid()::text,'-','');
        insert into pilot_private.onboarding_domain_challenges as c values(
            p_university,domain_name,sha256(convert_to(token,'UTF8')),clock_timestamp()+interval '24 hours',null)
            on conflict (university_id,domain) do update set expected_digest=excluded.expected_digest,
                expires_at=excluded.expires_at,consumed_at=null;
        perform pilot_private.onboarding_audit(p_university,'onboarding_domain_challenge');
        return jsonb_build_object('status','pending','host','_uniflyleaf.'||domain_name,'value',token);
    elsif p_action='verify' then
        select * into challenge from pilot_private.onboarding_domain_challenges
            where (university_id,domain)=(p_university,domain_name) for update;
        if not found or challenge.expires_at<=clock_timestamp() or challenge.consumed_at is not null
            or p_record is null or length(p_record)>255
            or challenge.expected_digest<>sha256(convert_to(p_record,'UTF8')) then
            return jsonb_build_object('error','domain_unverified');
        end if;
        insert into pilot_private.student_verified_domains(domain,university_id,verified_at)
            values(domain_name,p_university,clock_timestamp()) on conflict do nothing;
        if not found then return jsonb_build_object('error','domain_unavailable'); end if;
        update pilot_private.onboarding_domain_challenges set consumed_at=clock_timestamp()
            where (university_id,domain)=(p_university,domain_name);
        perform pilot_private.onboarding_audit(p_university,'onboarding_domain_verified');
        return jsonb_build_object('status','verified','domain',domain_name);
    elsif p_action='revoke' then
        delete from pilot_private.student_verified_domains
            where (university_id,domain)=(p_university,domain_name);
        removed:=found;
        delete from pilot_private.onboarding_domain_challenges
            where (university_id,domain)=(p_university,domain_name);
        if not found and not removed then return jsonb_build_object('error','domain_unavailable'); end if;
        if not exists(select 1 from pilot_private.student_verified_domains where university_id=p_university and enabled) then
            update pilot_private.student_registration_settings set domain=false,automatic=false where university_id=p_university;
        end if;
        perform pilot_private.onboarding_audit(p_university,'onboarding_domain_revoked');
        return jsonb_build_object('status','revoked');
    end if;
    return jsonb_build_object('error','invalid_input');
end $$;

create function public.pilot_onboarding_preview_slot(p_university uuid,p_worker text)
returns jsonb language plpgsql security definer set search_path='' as $$
declare count_now integer; today date:=pilot_private.usage_day(clock_timestamp());
begin
    if not coalesce(pilot_private.onboarding_worker(p_worker),false) or not pilot_private.team_lock_owner(p_university)
        or not exists(select 1 from public.pilot_universities where id=p_university and status='setup_only')
        or not exists(select 1 from pilot_private.university_onboarding
            where university_id=p_university and status in ('setup_in_progress','awaiting_final_activation'))
    then return jsonb_build_object('error','forbidden'); end if;
    insert into pilot_private.onboarding_preview_usage as u values(p_university,today,1)
        on conflict (university_id,day) do update set attempts=u.attempts+1 where u.attempts<5
        returning attempts into count_now;
    if not found then return jsonb_build_object('error','preview_limit'); end if;
    return jsonb_build_object('remaining',5-count_now);
end $$;

create function public.pilot_onboarding_preview_pdf(p_university uuid,p_document uuid,p_version integer,p_worker text)
returns jsonb language plpgsql stable security definer set search_path='' as $$
declare payload jsonb;
begin
    if not coalesce(pilot_private.onboarding_worker(p_worker),false) or not pilot_private.team_is_owner(p_university)
        or not exists(select 1 from public.pilot_universities where id=p_university and status='setup_only')
        then return jsonb_build_object('error','forbidden'); end if;
    if not pilot_private.knowledge_version_current(p_university,p_document,p_version,statement_timestamp())
        or not pilot_private.academic_source_allowed(p_university,p_document,p_version)
        then return jsonb_build_object('error','knowledge_unavailable'); end if;
    select jsonb_build_object('mime',f.mime,'original',encode(f.original,'base64')) into payload
    from pilot_private.knowledge_versions k join pilot_private.knowledge_downloads g using(university_id,document_id)
    join pilot_private.knowledge_draft_files f on (f.university_id,f.draft_id)=(k.university_id,k.draft_id)
    where (k.university_id,k.document_id,k.version)=(p_university,p_document,p_version)
      and g.allow_download and f.mime='application/pdf';
    return coalesce(payload,jsonb_build_object('error','knowledge_unavailable'));
end $$;

-- Guard both public inference reservations. A setup owner may manage
-- knowledge without acquiring a student-facing inference lease.
create or replace function public.pilot_usage_reserve(p_university uuid,p_worker text,p_key uuid,p_fingerprint text)
returns jsonb language sql security definer set search_path='' as $$
    select case when exists(select 1 from public.pilot_universities where id=p_university and status='active')
        then pilot_private.reserve_student_question(p_university,p_worker,p_key,p_fingerprint,null,false)
        else jsonb_build_object('error','forbidden') end
$$;
create or replace function public.pilot_usage_reserve_chat(p_university uuid,p_worker text,p_key uuid,p_fingerprint text,p_conversation uuid)
returns jsonb language sql security definer set search_path='' as $$
    select case when exists(select 1 from public.pilot_universities where id=p_university and status='active')
        then pilot_private.reserve_student_question(p_university,p_worker,p_key,p_fingerprint,p_conversation,true)
        else jsonb_build_object('error','forbidden') end
$$;

create or replace function pilot_private.issue_invitation(p_university uuid, p_email text, p_role text, p_platform boolean)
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
    limits := case when p_role='student' and not p_platform
        then pilot_private.lock_setup_capacity(p_university) else pilot_private.lock_capacity(p_university) end;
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
    perform pilot_private.queue_invitation(invitation_id,token);
    return jsonb_build_object('invitation_id', invitation_id, 'token', token,
                              'expires_at', current_at + interval '7 days');
end;
$$;

create or replace function pilot_private.student_issue_invitation(p_university uuid,p_email text,p_method text)
returns jsonb language plpgsql set search_path='' as $$
declare result jsonb; outcome text; target text:=lower(btrim(p_email));
begin
    if not pilot_private.student_permission(p_university,'student_invite')
       or (pilot_private.lock_setup_capacity(p_university)).university_id is null
       or not pilot_private.student_admin_lock(p_university,'student_invite') then
        return jsonb_build_object('error','forbidden');
    end if;
    if not (pilot_private.student_registration_config(p_university)->>p_method)::boolean then
        return jsonb_build_object('error','registration_unavailable');
    end if;
    outcome:=pilot_private.student_email_state(p_university,target,clock_timestamp());
    if outcome<>'ready' then return jsonb_build_object('error',outcome); end if;
    result:=pilot_private.issue_invitation(p_university,target,'student',false);
    if not result?'error' then
        perform pilot_private.student_audit(p_university,(result->>'invitation_id')::uuid,'invitation_issued',
                                           jsonb_build_object('method',p_method));
    end if;
    return result;
end $$;

create or replace function public.pilot_student_invitation_action(p_university uuid,p_invitation uuid,p_action text)
returns jsonb language plpgsql security definer set search_path='' as $$
declare invitation public.pilot_invitations; moment timestamptz; token text; enabled boolean;
begin
    if not pilot_private.student_permission(p_university,'student_invite')
       or (pilot_private.lock_setup_capacity(p_university)).university_id is null
       or not pilot_private.student_admin_lock(p_university,'student_invite') then
        return jsonb_build_object('error','forbidden');
    end if;
    select * into invitation from public.pilot_invitations where (university_id,id)=(p_university,p_invitation)
        and role='student' and accepted_at is null and revoked_at is null;
    if not found then return jsonb_build_object('error','invitation_unavailable'); end if;
    moment:=clock_timestamp();
    if p_action='revoke' then
        update public.pilot_invitations set revoked_at=moment,revoked_by=auth.uid() where id=p_invitation;
        perform pilot_private.student_audit(p_university,p_invitation,'invitation_revoked');
        return jsonb_build_object('status','revoked');
    elsif p_action='resend' then
        select (c->>'individual')::boolean or (c->>'bulk')::boolean into enabled
        from pilot_private.student_registration_config(p_university) c;
        if not enabled then return jsonb_build_object('error','registration_unavailable'); end if;
        if exists(select 1 from public.pilot_memberships m join auth.users u on u.id=m.user_id
                  where m.university_id=p_university and lower(btrim(u.email))=invitation.email) then
            return jsonb_build_object('error','already_member');
        end if;
        if invitation.expires_at<=moment then
            if pilot_private.student_email_state(p_university,invitation.email,moment)='invite_pending' then
                return jsonb_build_object('error','invite_pending');
            end if;
            if coalesce((pilot_private.student_capacity(p_university,moment)->>'admissible')::integer,0)<=0 then
                return jsonb_build_object('error','seat_limit');
            end if;
        end if;
        token:=replace(gen_random_uuid()::text||gen_random_uuid()::text,'-','');
        update public.pilot_invitations set token_hash=sha256(convert_to(token,'UTF8')),expires_at=moment+interval '7 days'
            where id=p_invitation;
        perform pilot_private.queue_invitation(p_invitation,token);
        perform pilot_private.student_audit(p_university,p_invitation,'invitation_resent');
        return jsonb_build_object('invitation_id',p_invitation,'token',token,'expires_at',moment+interval '7 days');
    end if;
    return jsonb_build_object('error','invalid_input');
end $$;

create or replace function public.pilot_student_invite_batch(p_university uuid,p_emails jsonb,p_batch uuid,p_confirm boolean)
returns jsonb language plpgsql security definer set search_path='' as $$
declare results jsonb:='[]'; safe jsonb:='[]'; entry record; email text; state text; delivery jsonb;
    seen text[]:='{}'; remaining integer; moment timestamptz; preview_row jsonb;
    prior pilot_private.student_invite_batches; digest bytea;
begin
    if not pilot_private.student_permission(p_university,'student_invite') then return jsonb_build_object('error','forbidden'); end if;
    if coalesce(jsonb_typeof(p_emails),'')<>'array' or octet_length(p_emails::text)>61000
       or p_confirm is null or (p_confirm and p_batch is null) then return jsonb_build_object('error','invalid_input'); end if;
    if jsonb_array_length(p_emails) not between 1 and 100 then return jsonb_build_object('error','invalid_input'); end if;
    if p_confirm then
        if (pilot_private.lock_setup_capacity(p_university)).university_id is null
           or not pilot_private.student_admin_lock(p_university,'student_invite') then
            return jsonb_build_object('error','forbidden');
        end if;
        digest:=sha256(convert_to(p_emails::text,'UTF8'));
        select * into prior from pilot_private.student_invite_batches
           where (university_id,actor_id,batch_id)=(p_university,auth.uid(),p_batch);
        if found then
            if prior.fingerprint<>digest then return jsonb_build_object('error','idempotency_conflict'); end if;
            return jsonb_build_object('rows',prior.result,'replayed',true);
        end if;
    end if;
    if not (pilot_private.student_registration_config(p_university)->>'bulk')::boolean then
        return jsonb_build_object('error','registration_unavailable');
    end if;
    moment:=clock_timestamp();
    remaining:=coalesce((pilot_private.student_capacity(p_university,moment)->>'admissible')::integer,0);
    for entry in select value,ordinality from jsonb_array_elements(p_emails) with ordinality loop
        email:=case when jsonb_typeof(entry.value)='string' then lower(btrim(entry.value #>> '{}')) end;
        state:=case when email=any(seen) then 'duplicate_row'
                    else pilot_private.student_email_state(p_university,email,moment) end;
        if email is not null then seen:=array_append(seen,email); end if;
        delivery:='{}';
        if state='ready' then
            if remaining<=0 then state:='seat_limit';
            elsif p_confirm then
                delivery:=pilot_private.student_issue_invitation(p_university,email,'bulk');
                state:=coalesce(delivery->>'error','created');
                if state='created' then remaining:=remaining-1; else delivery:='{}'; end if;
            else remaining:=remaining-1; end if;
        end if;
        preview_row:=jsonb_build_object('row',entry.ordinality+1,'email',email,'status',state);
        results:=results||jsonb_build_array(preview_row||delivery);
        safe:=safe||jsonb_build_array(preview_row||(delivery-'token'));
    end loop;
    if p_confirm then
        insert into pilot_private.student_invite_batches(university_id,actor_id,batch_id,fingerprint,result)
            values(p_university,auth.uid(),p_batch,digest,safe);
    end if;
    return jsonb_build_object('rows',results,'replayed',false);
end $$;

create or replace function public.pilot_student_registration_settings(p_university uuid,p_settings jsonb,p_domains text[])
returns jsonb language plpgsql security definer set search_path='' as $$
declare before_settings jsonb;
begin
    if not pilot_private.student_permission(p_university,'student_approve')
       or (pilot_private.lock_setup_capacity(p_university)).university_id is null
       or not pilot_private.student_admin_lock(p_university,'student_approve') then
        return jsonb_build_object('error','forbidden');
    end if;
    if coalesce(jsonb_typeof(p_settings),'')<>'object' or
       p_settings-ARRAY['individual','bulk','domain','automatic']<>'{}'::jsonb or exists (
         select 1 from unnest(array['individual','bulk','domain','automatic']) as keys(key)
         where jsonb_typeof(p_settings->key) is distinct from 'boolean'
       ) or p_domains is null or cardinality(p_domains)>100 or cardinality(p_domains)<>(
         select count(*) from pilot_private.student_verified_domains where university_id=p_university and domain=any(p_domains)
       ) or ((p_settings->>'automatic')::boolean and not (p_settings->>'domain')::boolean)
       or ((p_settings->>'domain')::boolean and cardinality(p_domains)=0) then
        return jsonb_build_object('error','invalid_input');
    end if;
    before_settings:=pilot_private.student_registration_config(p_university);
    insert into pilot_private.student_registration_settings
        values(p_university,(p_settings->>'individual')::boolean,(p_settings->>'bulk')::boolean,
            (p_settings->>'domain')::boolean,(p_settings->>'automatic')::boolean)
    on conflict (university_id) do update set individual=excluded.individual,bulk=excluded.bulk,
        domain=excluded.domain,automatic=excluded.automatic;
    update pilot_private.student_verified_domains set enabled=(domain=any(p_domains)) where university_id=p_university;
    perform pilot_private.student_audit(p_university,null,'registration_policy_changed',
        jsonb_build_object('before',before_settings,'after',pilot_private.student_registration_config(p_university)));
    return pilot_private.student_registration_config(p_university);
end $$;

create or replace function public.pilot_team_invitation_action(p_university uuid,p_invitation uuid,p_action text)
returns jsonb language plpgsql security definer set search_path='' as $$
declare entry public.pilot_invitations; moment timestamptz; token text; next_expiry timestamptz;
begin
    if not pilot_private.team_is_owner(p_university)
       or (pilot_private.lock_capacity(p_university)).university_id is null
       or not pilot_private.team_lock_owner(p_university) then return jsonb_build_object('error','forbidden'); end if;
    if p_action is null or p_action not in ('resend','revoke') then return jsonb_build_object('error','invalid_input'); end if;
    moment:=clock_timestamp();
    select * into entry from public.pilot_invitations where (university_id,id,role)=(p_university,p_invitation,'university_admin')
        and accepted_at is null and revoked_at is null and expires_at>moment for update;
    if not found then return jsonb_build_object('error','invitation_unavailable'); end if;
    if p_action='revoke' then
        update public.pilot_invitations set revoked_at=moment,revoked_by=auth.uid() where id=p_invitation;
        perform pilot_private.team_audit(p_university,p_invitation,'team_invitation_revoked',
            jsonb_build_object('before','invited','after','revoked'));
        return jsonb_build_object('invitation_id',p_invitation,'status','revoked');
    end if;
    token:=replace(gen_random_uuid()::text||gen_random_uuid()::text,'-','');
    update public.pilot_invitations set token_hash=sha256(convert_to(token,'UTF8')),expires_at=moment+interval '7 days'
        where id=p_invitation returning expires_at into next_expiry;
    perform pilot_private.queue_invitation(p_invitation,token);
    perform pilot_private.team_audit(p_university,p_invitation,'team_invitation_resent',
        jsonb_build_object('before','invited','after','invited','previous_expires_at',entry.expires_at,'expires_at',next_expiry));
    return jsonb_build_object('invitation_id',p_invitation,'expires_at',next_expiry,'token',token);
end $$;

create or replace view pilot_private.audit_actions as
select * from (values
    ('knowledge_draft_created','Knowledge Base','Knowledge draft','Draft created'),
    ('knowledge_draft_modified','Knowledge Base','Knowledge draft','Draft updated'),
    ('knowledge_draft_deleted','Knowledge Base','Knowledge draft','Draft deleted'),
    ('missing_knowledge_draft_created','Questions Analytics','Knowledge draft','Missing knowledge draft created'),
    ('submit','Knowledge Base','Knowledge draft','Submitted for review'),
    ('return','Knowledge Base','Knowledge draft','Returned for changes'),
    ('approve','Knowledge Base','Knowledge draft','Review approved'),
    ('publish','Knowledge Base','Knowledge source','Published immediately'),
    ('replace','Knowledge Base','Knowledge source','Replacement published immediately'),
    ('publish_scheduled','Knowledge Base','Knowledge source','Publication scheduled'),
    ('replace_scheduled','Knowledge Base','Knowledge source','Replacement scheduled'),
    ('clone','Knowledge Base','Knowledge source','Version draft created'),
    ('withdraw','Knowledge Base','Knowledge source','Version withdrawn'),
    ('download','Knowledge Base','Knowledge source','Download permission changed'),
    ('conflict_override','Knowledge Base','Knowledge source','Conflict overridden'),
    ('conflict_resolution','Knowledge Base','Knowledge source','Conflict resolved'),
    ('academic_create','Academic Catalog','Academic entity','Academic entry created'),
    ('academic_edit','Academic Catalog','Academic entity','Academic entry updated'),
    ('academic_lifecycle','Academic Catalog','Academic entity','Academic entry status changed'),
    ('academic_suggestion_edit','Academic Catalog','Knowledge source','Academic suggestion edited'),
    ('academic_suggestion_approve','Academic Catalog','Knowledge source','Academic suggestion approved'),
    ('academic_suggestion_reject','Academic Catalog','Knowledge source','Academic suggestion rejected'),
    ('academic_context_confirmed','Academic Catalog','Student academic profile','Academic context confirmed'),
    ('academic_scope_confirmed','Academic Catalog','Knowledge draft','Academic scope confirmed'),
    ('announcement_draft_saved','Announcements','Announcement','Announcement draft saved'),
    ('announcement_audience_changed','Announcements','Announcement','Announcement audience changed'),
    ('announcement_scheduled','Announcements','Announcement','Announcement scheduled'),
    ('announcement_published','Announcements','Announcement','Announcement published immediately'),
    ('announcement_withdrawn','Announcements','Announcement','Announcement withdrawn'),
    ('announcement_schedule_cancelled','Announcements','Announcement','Announcement schedule cancelled'),
    ('event_created','Announcements','Legacy event','Legacy event created'),
    ('event_poster_uploaded','Announcements','Legacy event','Legacy event poster uploaded'),
    ('event_published','Announcements','Legacy event','Legacy event published'),
    ('event_cancelled','Announcements','Legacy event','Legacy event cancelled'),
    ('student_invitation_issued','Students Management','Invitation','Student invitation issued'),
    ('student_invitation_revoked','Students Management','Invitation','Student invitation revoked'),
    ('student_invitation_resent','Students Management','Invitation','Student invitation resent'),
    ('student_invitation_accepted','Students Management','Invitation','Student invitation accepted'),
    ('student_invitation_batch_imported','Students Management','CSV invitation batch','Invitation CSV imported'),
    ('student_registration_requested','Students Management','Registration','Registration requested'),
    ('student_registration_automatically_approved','Students Management','Registration','Registration automatically approved'),
    ('student_registration_approved','Students Management','Registration','Registration approved'),
    ('student_registration_rejected','Students Management','Registration','Registration rejected'),
    ('student_membership_active','Students Management','Student membership','Student membership activated'),
    ('student_membership_suspended','Students Management','Student membership','Student membership suspended'),
    ('student_membership_revoked','Students Management','Student membership','Student membership revoked'),
    ('student_registration_policy_changed','Students Management','Registration policy','Registration policy changed'),
    ('student_usage_limits_changed','Students Management','Usage policy','Student usage limits changed'),
    ('branding_save','Branding & Theme','Branding','Branding draft saved'),
    ('branding_publish','Branding & Theme','Branding','Branding published'),
    ('branding_discard','Branding & Theme','Branding','Branding draft discarded'),
    ('branding_restore','Branding & Theme','Branding','Default branding restored'),
    ('team_invitation_issued','Settings','Administrator invitation','Administrator invitation issued'),
    ('team_invitation_resent','Settings','Administrator invitation','Administrator invitation resent'),
    ('team_invitation_revoked','Settings','Administrator invitation','Administrator invitation revoked'),
    ('team_member_activated','Settings','Administrator membership','Administrator activated'),
    ('team_member_suspended','Settings','Administrator membership','Administrator suspended'),
    ('team_member_reactivated','Settings','Administrator membership','Administrator reactivated'),
    ('team_member_revoked','Settings','Administrator membership','Administrator revoked'),
    ('team_permissions_changed','Settings','Administrator membership','Administrator permissions changed'),
    ('team_attempt_limit_requested','Settings','University attempt limits','Attempt limit change requested'),
    ('university_provisioned','Onboarding','University','University provisioned'),
    ('onboarding_invite_owner','Onboarding','University','First Owner invited'),
    ('onboarding_resend_owner','Onboarding','University','First Owner invitation resent'),
    ('onboarding_revoke_owner','Onboarding','University','First Owner invitation revoked'),
    ('onboarding_owner_accepted','Onboarding','University','First Owner accepted invitation'),
    ('onboarding_stage_completed','Onboarding','University','Onboarding stage validated'),
    ('onboarding_submitted','Onboarding','University','Submitted for final activation'),
    ('university_activated','Onboarding','University','University activated'),
    ('onboarding_domain_challenge','Onboarding','University','Domain proof requested'),
    ('onboarding_domain_verified','Onboarding','University','Domain ownership verified'),
    ('onboarding_domain_revoked','Onboarding','University','Domain ownership revoked')
) as actions(code,category,resource,label);

alter function pilot_private.audit_details(text,jsonb) rename to audit_details_before_onboarding;
create function pilot_private.audit_details(p_action text,p_data jsonb)
returns jsonb language sql stable set search_path='' as $$
    select case when p_action in ('onboarding_stage_completed','onboarding_submitted')
        then pilot_private.audit_fields(p_data,array['stage'],'integer')
        else pilot_private.audit_details_before_onboarding(p_action,p_data) end
$$;

revoke all on function pilot_private.is_platform_owner(),pilot_private.lock_setup_capacity(uuid),
    pilot_private.onboarding_worker(text),pilot_private.queue_invitation(uuid,text),
    pilot_private.suppress_old_invitation_delivery(),pilot_private.submit_university_application(jsonb,text),
    pilot_private.onboarding_audit(uuid,text,integer),pilot_private.onboarding_requirements(uuid),
    pilot_private.audit_details(text,jsonb),public.pilot_mock_delivery(text,boolean),public.pilot_mock_inbox(text),
    public.pilot_platform_applications(text),public.pilot_platform_onboarding(uuid,text,text,text),
    public.pilot_first_owner_accept(uuid,text),public.pilot_contexts(),public.pilot_context_select(text),
    public.pilot_onboarding_status(uuid),public.pilot_onboarding_save(uuid,integer,boolean),
    public.pilot_domain_action(uuid,text,text,text,text),public.pilot_onboarding_preview_slot(uuid,text),
    public.pilot_onboarding_preview_pdf(uuid,uuid,integer,text) from public,anon,authenticated,service_role;
grant execute on function public.pilot_mock_delivery(text,boolean),public.pilot_mock_inbox(text),
    public.pilot_platform_applications(text),public.pilot_platform_onboarding(uuid,text,text,text),
    public.pilot_first_owner_accept(uuid,text),public.pilot_contexts(),public.pilot_context_select(text),
    public.pilot_onboarding_status(uuid),public.pilot_onboarding_save(uuid,integer,boolean),
    public.pilot_domain_action(uuid,text,text,text,text),public.pilot_onboarding_preview_slot(uuid,text),
    public.pilot_onboarding_preview_pdf(uuid,uuid,integer,text) to authenticated;

commit;
