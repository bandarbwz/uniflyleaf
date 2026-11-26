begin;

alter table public.pilot_memberships
    add column team_revision integer not null default 0 check (team_revision>=0);

-- These are the existing grant keys. Each row describes the underlying
-- capability and any required grants; assignment never implies another grant.
create view pilot_private.team_permission_catalog as
select * from (values
    ('overview_read','overview','View dashboard','View university activity and participation.',array[]::text[]),
    ('analytics_read','questions-analytics','View analytics','Review university question outcomes.',array[]::text[]),
    ('knowledge_draft_create','questions-analytics','Add missing knowledge','Create a draft from an eligible question.',array['analytics_read']),
    ('knowledge_read','knowledge','View knowledge','Open sources and drafts.',array[]::text[]),
    ('knowledge_write','knowledge','Edit knowledge drafts','Create, edit, clone, delete unpublished drafts and confirm scope. Selecting catalog entries in the editor also requires View academic catalog.',array['knowledge_read']),
    ('knowledge_submit','knowledge','Submit for review','Submit a draft to the review queue.',array['knowledge_read']),
    ('knowledge_review','knowledge','Review and approve','Approve drafts or return them for changes.',array['knowledge_read']),
    ('knowledge_publish','knowledge','Publish and schedule','Activate or schedule an approved version.',array['knowledge_read']),
    ('knowledge_withdraw','knowledge','Withdraw knowledge','Withdraw a published knowledge version.',array['knowledge_read']),
    ('knowledge_override','knowledge','Override a conflict','Record a justified conflict override during publication.',array['knowledge_read','knowledge_publish']),
    ('knowledge_download','knowledge','Manage download permissions','Change access to original files.',array['knowledge_read']),
    ('academic_read','academic-catalog','View academic catalog','View faculties, programmes, intakes and suggestions.',array[]::text[]),
    ('academic_manage','academic-catalog','Manage academic catalog','Edit catalog and review suggestions. Extraction from a source also requires View knowledge.',array['academic_read']),
    ('academic_context','academic-catalog','Confirm academic profiles through Catalog','Authorize the catalog profile API. Student Management has a separate grant.',array['academic_read']),
    ('announcement_read','announcements','View announcements','Open drafts, versions and publication history.',array[]::text[]),
    ('announcement_write','announcements','Edit announcement drafts','Create drafts and change their audience or poster.',array['announcement_read']),
    ('announcement_publish','announcements','Publish and manage schedules','Publish, schedule or cancel a scheduled announcement, including re-notification at publication.',array['announcement_read']),
    ('announcement_withdraw','announcements','Withdraw announcements','Withdraw an active version. This also authorizes legacy event cancellation.',array['announcement_read']),
    ('student_read','students','View students','Review roster, registration and Pilot seats.',array[]::text[]),
    ('student_invite','students','Manage student invitations','Issue, resend or revoke individual and CSV invitations.',array['student_read']),
    ('student_approve','students','Manage registration','Decide registrations and update policy for verified domains.',array['student_read']),
    ('student_status','students','Manage student membership','Suspend, reapprove access or revoke student memberships.',array['student_read']),
    ('student_academic','students','Manage student academic associations','Update programme and intake in Student Management.',array['student_read']),
    ('student_limits','students','Manage student usage limits','Configure default and individual question and conversation limits.',array['student_read']),
    ('branding_read','branding','View branding','View and preview university branding.',array[]::text[]),
    ('branding_write','branding','Edit branding','Save, discard or restore a draft.',array['branding_read']),
    ('branding_publish','branding','Publish branding','Activate a saved branding version.',array['branding_read']),
    ('audit_read','audit','View audit history','Read privacy-filtered administrative activity.',array[]::text[])
) as permissions(permission,module,label,description,dependencies);

create function pilot_private.team_is_owner(p_university uuid)
returns boolean language sql stable set search_path='' as $$
    select pilot_private.active_role(p_university) is not distinct from 'university_admin' and exists (
        select 1 from pilot_private.dashboard_access
        where (university_id,user_id,access_kind)=(p_university,auth.uid(),'owner'))
$$;

create function pilot_private.team_lock_owner(p_university uuid)
returns boolean language plpgsql set search_path='' as $$
begin
    if not pilot_private.team_is_owner(p_university) or not pilot_private.lock_chat_membership(p_university) then
        return false;
    end if;
    perform 1 from pilot_private.dashboard_access
        where (university_id,user_id,access_kind)=(p_university,auth.uid(),'owner') for share;
    return found and pilot_private.team_is_owner(p_university);
end $$;

create function pilot_private.team_grants(p_university uuid,p_user uuid)
returns text[] language sql stable set search_path='' as $$
    select coalesce(array_agg(permission order by permission),'{}')
    from (
        select access_kind as permission from pilot_private.dashboard_access
        where (university_id,user_id,access_kind)=(p_university,p_user,'overview_read')
        union all
        select permission from pilot_private.analytics_permissions where (university_id,user_id)=(p_university,p_user)
        union all
        select permission from pilot_private.knowledge_permissions where (university_id,user_id)=(p_university,p_user)
    ) granted
$$;

create function pilot_private.team_remove_grants(p_university uuid,p_user uuid)
returns void language plpgsql set search_path='' as $$
begin
    delete from pilot_private.dashboard_access where (university_id,user_id,access_kind)=(p_university,p_user,'overview_read');
    delete from pilot_private.analytics_permissions where (university_id,user_id)=(p_university,p_user);
    delete from pilot_private.knowledge_permissions where (university_id,user_id)=(p_university,p_user);
end $$;

create function pilot_private.team_audit(p_university uuid,p_subject uuid,p_action text,p_detail jsonb default '{}')
returns void language sql set search_path='' as $$
    insert into pilot_private.knowledge_audit(university_id,document_id,action,actor_id,detail)
    values(p_university,p_subject,p_action,auth.uid(),p_detail)
$$;

create function public.pilot_admin_access(p_university uuid)
returns jsonb language plpgsql stable security definer set search_path='' as $$
declare owner boolean; assigned text[]; effective text[];
begin
    if pilot_private.active_role(p_university) is distinct from 'university_admin' then
        return jsonb_build_object('error','forbidden');
    end if;
    owner:=pilot_private.team_is_owner(p_university);
    assigned:=pilot_private.team_grants(p_university,auth.uid());
    select coalesce(array_agg(permission order by permission),'{}') into effective
    from pilot_private.team_permission_catalog where owner or (permission=any(assigned) and dependencies<@assigned);
    return jsonb_build_object('owner',owner,'permissions',to_jsonb(effective));
end $$;

create function public.pilot_team_settings(p_university uuid)
returns jsonb language plpgsql stable security definer set search_path='' as $$
declare moment timestamptz:=statement_timestamp();
begin
    if not pilot_private.team_is_owner(p_university) then return jsonb_build_object('error','forbidden'); end if;
    return jsonb_build_object(
        'university',(select jsonb_build_object('id',id,'slug',slug,'name',display_name,'status',status,
            'timezone','Asia/Kuala_Lumpur') from public.pilot_universities where id=p_university),
        'capacity',public.pilot_seat_capacity(p_university),
        'registration',pilot_private.student_registration_config(p_university),
        'subscription',jsonb_build_object('status',null,'starts_at',null,'ends_at',null,
            'contracted_student_seats',null,'contracted_admin_seats',null,'ai_credits',null),
        'permission_catalog',(select jsonb_agg(to_jsonb(c) order by module,permission)
            from pilot_private.team_permission_catalog c),
        'members',(select coalesce(jsonb_agg(to_jsonb(t) order by t.role desc,t.email,t.id),'[]') from (
            select m.user_id as id,u.email,coalesce(p.name,u.email) as name,
                case when d.access_kind='owner' then 'owner' else 'university_admin' end as role,
                case when m.status='active' and m.expires_at<=moment then 'expired' else m.status end as status,
                m.created_at,m.activated_at,m.expires_at,m.team_revision as revision,
                case when m.invitation_id is not null then 'accepted' end as invitation_status,
                pilot_private.team_grants(p_university,m.user_id) as permissions
            from public.pilot_memberships m join auth.users u on u.id=m.user_id
            left join public.student_profiles p on p.owner_id=m.user_id
            left join pilot_private.dashboard_access d on (d.university_id,d.user_id)=(m.university_id,m.user_id)
            where m.university_id=p_university and m.role='university_admin'
        ) t),
        'invitations',(select coalesce(jsonb_agg(to_jsonb(t) order by t.created_at desc,t.id),'[]') from (
            select id,email,created_at,expires_at,case when revoked_at is not null then 'revoked'
                when expires_at<=moment then 'expired' else 'invited' end as status
            from public.pilot_invitations where university_id=p_university and role='university_admin' and accepted_at is null
        ) t));
end $$;

create function public.pilot_team_invite(p_university uuid,p_email text)
returns jsonb language plpgsql security definer set search_path='' as $$
declare target text:=lower(btrim(p_email)); result jsonb;
begin
    if not pilot_private.team_is_owner(p_university)
       or (pilot_private.lock_capacity(p_university)).university_id is null
       or not pilot_private.team_lock_owner(p_university) then return jsonb_build_object('error','forbidden'); end if;
    if target is null or length(target)>254 or length(split_part(target,'@',1))>64
        or target !~ '^[^[:space:]@[:cntrl:]]+@[a-z0-9]([a-z0-9-]*[a-z0-9])?(\.[a-z0-9]([a-z0-9-]*[a-z0-9])?)+$' then
        return jsonb_build_object('error','invalid_email');
    end if;
    if exists(select 1 from public.pilot_memberships m join auth.users u on u.id=m.user_id
        where m.university_id=p_university and lower(btrim(u.email))=target and
            (m.role<>'university_admin' or m.status<>'revoked' or exists (
                select 1 from pilot_private.dashboard_access d where (d.university_id,d.user_id,d.access_kind)=
                    (m.university_id,m.user_id,'owner')))) then
        return jsonb_build_object('error','already_member');
    end if;
    result:=pilot_private.issue_invitation(p_university,target,'university_admin',false);
    if not result?'error' then
        perform pilot_private.team_audit(p_university,(result->>'invitation_id')::uuid,'team_invitation_issued',
            jsonb_build_object('after','invited','expires_at',result->'expires_at'));
    end if;
    return result;
end $$;

create function public.pilot_team_invitation_action(p_university uuid,p_invitation uuid,p_action text)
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
    perform pilot_private.team_audit(p_university,p_invitation,'team_invitation_resent',
        jsonb_build_object('before','invited','after','invited','previous_expires_at',entry.expires_at,'expires_at',next_expiry));
    return jsonb_build_object('invitation_id',p_invitation,'expires_at',next_expiry,'token',token);
end $$;

create function public.pilot_team_accept(p_university uuid,p_token text)
returns jsonb language plpgsql security definer set search_path='' as $$
declare
    user_id_now uuid:=auth.uid();
    verified text;
    digest bytea;
    entry public.pilot_invitations;
    member public.pilot_memberships;
    limits public.pilot_entitlements;
    occupied bigint;
    reserved bigint;
    moment timestamptz;
    prior_grants text[]:='{}';
begin
    if user_id_now is null or coalesce(auth.jwt()->>'is_anonymous','false')<>'false' then
        return jsonb_build_object('error','forbidden');
    end if;
    if p_token is null or p_token !~ '^[0-9a-f]{64}$' then
        return jsonb_build_object('error','invitation_unavailable');
    end if;
    digest:=sha256(convert_to(p_token,'UTF8'));
    if not exists (select 1 from public.pilot_invitations where
        (university_id,role,token_hash)=(p_university,'university_admin',digest) and accepted_at is null and revoked_at is null
        and expires_at>clock_timestamp()) then return jsonb_build_object('error','invitation_unavailable'); end if;

    limits:=pilot_private.lock_capacity(p_university);
    perform public.lock_account_for_sensitive_operation();
    select lower(btrim(email)) into verified from auth.users
        where id=user_id_now and email_confirmed_at is not null;
    moment:=clock_timestamp();
    select * into entry from public.pilot_invitations where
        (university_id,role,token_hash)=(p_university,'university_admin',digest)
        and accepted_at is null and revoked_at is null and expires_at>moment for update;
    if not found or limits.university_id is null or verified is distinct from entry.email or entry.issued_by_platform
        or not exists (
            select 1 from pilot_private.dashboard_access d join public.pilot_memberships issuer
                using(university_id,user_id)
            where (d.university_id,d.user_id,d.access_kind)=(p_university,entry.created_by,'owner')
                and issuer.role='university_admin' and issuer.status='active'
                and (issuer.expires_at is null or issuer.expires_at>moment)
        ) then return jsonb_build_object('error','invitation_unavailable'); end if;
    select * into member from public.pilot_memberships where (university_id,user_id)=(p_university,user_id_now) for update;
    if found then
        if member.role<>'university_admin' or member.status<>'revoked' or exists (
            select 1 from pilot_private.dashboard_access where
            (university_id,user_id,access_kind)=(p_university,user_id_now,'owner')) then
            return jsonb_build_object('error','already_member');
        end if;
        prior_grants:=pilot_private.team_grants(p_university,user_id_now);
    end if;
    select active,seats.reserved into occupied,reserved from pilot_private.seats(p_university,'university_admin',moment) seats;
    if occupied+reserved>limits.admin_seat_cap then return jsonb_build_object('error','seat_limit'); end if;
    insert into public.pilot_memberships(university_id,user_id,role,invitation_id,activated_at)
        select p_university,user_id_now,'university_admin',entry.id,moment
        from auth.users where id=user_id_now and email_confirmed_at is not null and lower(btrim(email))=entry.email
    on conflict (university_id,user_id) do update set
        invitation_id=excluded.invitation_id,activated_at=excluded.activated_at,expires_at=null,
        status='active',revoked_at=null,revoked_by=null,team_revision=pilot_memberships.team_revision+1
    where pilot_memberships.role='university_admin' and pilot_memberships.status='revoked';
    if not found then return jsonb_build_object('error','invitation_unavailable'); end if;
    perform pilot_private.team_remove_grants(p_university,user_id_now);
    update public.pilot_invitations set accepted_at=moment,accepted_by=user_id_now where id=entry.id;
    perform pilot_private.team_audit(p_university,user_id_now,'team_member_activated',jsonb_build_object(
        'invitation_id',entry.id,'before',member.status,'after','active','previous_permissions',prior_grants,'permissions','[]'::jsonb));
    return jsonb_build_object('university_id',p_university,'role','university_admin','status','active');
end $$;

create function public.pilot_team_permissions(p_university uuid,p_member uuid,p_revision integer,p_permissions text[])
returns jsonb language plpgsql security definer set search_path='' as $$
declare member public.pilot_memberships; prior text[]; desired text[];
begin
    if not pilot_private.team_lock_owner(p_university) then return jsonb_build_object('error','forbidden'); end if;
    select * into member from public.pilot_memberships where (university_id,user_id,role)=(p_university,p_member,'university_admin') for update;
    if not found then return jsonb_build_object('error','membership_unavailable'); end if;
    if member.status not in ('active','suspended') or exists (select 1 from pilot_private.dashboard_access
        where (university_id,user_id,access_kind)=(p_university,p_member,'owner')) then return jsonb_build_object('error','forbidden'); end if;
    if member.team_revision is distinct from p_revision then return jsonb_build_object('error','team_changed'); end if;
    if p_permissions is null or cardinality(p_permissions)>32 or exists (
        select 1 from unnest(p_permissions) item(permission) left join pilot_private.team_permission_catalog c using(permission)
        where c.permission is null) then return jsonb_build_object('error','invalid_input'); end if;
    if exists(select 1 from pilot_private.team_permission_catalog
        where permission=any(p_permissions) and not dependencies<@p_permissions) then
        return jsonb_build_object('error','permission_dependency');
    end if;
    select coalesce(array_agg(distinct permission order by permission),'{}') into desired from unnest(p_permissions) permission;
    prior:=pilot_private.team_grants(p_university,p_member);
    if prior=desired then return jsonb_build_object('revision',member.team_revision,'permissions',desired); end if;

    perform pilot_private.team_remove_grants(p_university,p_member);
    if 'overview_read'=any(desired) then insert into pilot_private.dashboard_access values(p_university,p_member,'overview_read'); end if;
    insert into pilot_private.analytics_permissions
        select p_university,p_member,permission from unnest(desired) permission where permission in ('analytics_read','knowledge_draft_create');
    insert into pilot_private.knowledge_permissions
        select p_university,p_member,permission from unnest(desired) permission
        where permission not in ('overview_read','analytics_read','knowledge_draft_create');
    update public.pilot_memberships set team_revision=team_revision+1 where (university_id,user_id)=(p_university,p_member)
        returning team_revision into member.team_revision;
    perform pilot_private.team_audit(p_university,p_member,'team_permissions_changed',
        jsonb_build_object('previous_permissions',prior,'permissions',desired));
    return jsonb_build_object('revision',member.team_revision,'permissions',desired);
end $$;

create function public.pilot_team_member_action(p_university uuid,p_member uuid,p_revision integer,p_action text)
returns jsonb language plpgsql security definer set search_path='' as $$
declare member public.pilot_memberships; next_status text; prior text[]; limits public.pilot_entitlements; moment timestamptz;
begin
    if not pilot_private.team_is_owner(p_university) then return jsonb_build_object('error','forbidden'); end if;
    limits:=pilot_private.lock_capacity(p_university);
    if limits.university_id is null or not pilot_private.team_lock_owner(p_university) then
        return jsonb_build_object('error','forbidden');
    end if;
    select * into member from public.pilot_memberships where (university_id,user_id,role)=(p_university,p_member,'university_admin') for update;
    if not found then return jsonb_build_object('error','membership_unavailable'); end if;
    if exists (select 1 from pilot_private.dashboard_access
        where (university_id,user_id,access_kind)=(p_university,p_member,'owner')) then return jsonb_build_object('error','forbidden'); end if;
    if member.team_revision is distinct from p_revision then return jsonb_build_object('error','team_changed'); end if;
    next_status:=case when p_action='suspend' and member.status='active' then 'suspended'
        when p_action='reactivate' and member.status='suspended' then 'active'
        when p_action='revoke' and member.status in ('active','suspended') then 'revoked' end;
    if next_status is null then return jsonb_build_object('error','invalid_state'); end if;
    moment:=clock_timestamp();
    if next_status='active' then
        if (member.expires_at is not null and member.expires_at<=moment)
           or not exists (select 1 from auth.users where id=p_member and email_confirmed_at is not null) then
            return jsonb_build_object('error','membership_unavailable');
        end if;
        if (select active+reserved from pilot_private.seats(p_university,'university_admin',moment))>=limits.admin_seat_cap then
            return jsonb_build_object('error','seat_limit');
        end if;
    end if;
    prior:=pilot_private.team_grants(p_university,p_member);
    update public.pilot_memberships set status=next_status,team_revision=team_revision+1,
        revoked_at=case when next_status='revoked' then moment end,
        revoked_by=case when next_status='revoked' then auth.uid() end
        where (university_id,user_id)=(p_university,p_member) returning team_revision into member.team_revision;
    if next_status='revoked' then perform pilot_private.team_remove_grants(p_university,p_member); end if;
    perform pilot_private.team_audit(p_university,p_member,case next_status when 'active' then 'team_member_reactivated'
        when 'suspended' then 'team_member_suspended' else 'team_member_revoked' end,jsonb_build_object(
        'before',member.status,'after',next_status,'previous_permissions',prior,
        'permissions',case when next_status='revoked' then '{}'::text[] else prior end));
    return jsonb_build_object('status',next_status,'revision',member.team_revision);
end $$;

alter function public.pilot_seat_capacity(uuid) set schema pilot_private;
revoke all on function pilot_private.pilot_seat_capacity(uuid) from public,anon,authenticated,service_role;
create function public.pilot_seat_capacity(p_university uuid)
returns jsonb language sql stable security definer set search_path='' as $$
    select case when pilot_private.team_is_owner(p_university) then pilot_private.pilot_seat_capacity(p_university)
        else jsonb_build_object('error','forbidden') end
$$;

alter function public.pilot_usage_limit_request(uuid,integer,integer) set schema pilot_private;
revoke all on function pilot_private.pilot_usage_limit_request(uuid,integer,integer) from public,anon,authenticated,service_role;
create function public.pilot_usage_limit_request(p_university uuid,p_daily integer,p_rolling integer)
returns jsonb language plpgsql security definer set search_path='' as $$
declare result jsonb;
begin
    if not pilot_private.team_lock_owner(p_university) then return jsonb_build_object('error','forbidden'); end if;
    result:=pilot_private.pilot_usage_limit_request(p_university,p_daily,p_rolling);
    if result->'requested'='true'::jsonb then
        perform pilot_private.team_audit(p_university,p_university,'team_attempt_limit_requested',
            jsonb_build_object('daily_attempt_limit_requested',p_daily,'rolling_attempt_limit_requested',p_rolling));
    end if;
    return result;
end $$;

create or replace function public.pilot_usage_status(p_university uuid,p_admin boolean default false)
returns jsonb language plpgsql stable security definer set search_path='' as $$
declare result jsonb; usage jsonb; maximum integer;
begin
    if p_admin is true and not pilot_private.team_is_owner(p_university) then
        return jsonb_build_object('error','forbidden');
    end if;
    result:=pilot_private.pilot_usage_status(p_university,p_admin);
    if p_admin or result?'error' or pilot_private.active_role(p_university) is distinct from 'student' then
        return result;
    end if;
    usage:=pilot_private.student_usage_snapshot(p_university,auth.uid());
    if not coalesce((usage->>'configured')::boolean,false) then return result; end if;
    maximum:=(usage#>>'{effective,questions_day}')::integer;
    return result||jsonb_build_object('daily_allowance',maximum,'remaining',
        case when maximum is not null then greatest(0,maximum-(usage#>>'{periods,day,questions}')::integer) end,
        'student_limits',usage);
end $$;

-- The student endpoint can only consume student invitations.
create or replace function public.pilot_accept_invitation(p_university uuid, p_token text) returns jsonb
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
    where i.university_id = p_university and i.role='student' and i.token_hash = sha256(convert_to(p_token, 'UTF8'));
    if not found then
        return jsonb_build_object('error', 'invitation_unavailable');
    end if;
    select lower(btrim(u.email)) into confirmed_email from auth.users u
    where u.id = identity_id and u.email_confirmed_at is not null;
    if confirmed_email is distinct from invitation.email then
        return jsonb_build_object('error', 'invitation_unavailable');
    end if;

    perform public.lock_account_for_sensitive_operation();
    invitation_id := invitation.id;
    limits := pilot_private.lock_capacity(p_university);
    current_at := pg_catalog.clock_timestamp();
    -- Repeat all mutable checks under the same lock used by issuance and revocation.
    select i.* into invitation from public.pilot_invitations i where i.id = invitation_id;
    if not found or limits.university_id is null or invitation.role<>'student' or invitation.revoked_at is not null
       or invitation.accepted_at is not null or invitation.expires_at <= current_at
       or invitation.token_hash<>sha256(convert_to(p_token,'UTF8')) then
        return jsonb_build_object('error', 'invitation_unavailable');
    end if;
    if exists (select 1 from public.pilot_memberships m where (m.university_id,m.user_id)=(p_university,identity_id)) then
        return jsonb_build_object('error', 'already_member');
    end if;
    select * into usage from pilot_private.seats(p_university, invitation.role, current_at);
    -- Ordinarily this seat has already been reserved. Recheck the live ceiling
    -- anyway, including after the platform operator reduces a cap.
    if usage.active >= limits.rollout_seat_cap then
        return jsonb_build_object('error', 'seat_limit');
    end if;
    select * into usage from pilot_private.seats(null, 'student', current_at);
    select rollout_student_cap into strict platform_limit from pilot_private.platform_student_capacity;
    if usage.active >= platform_limit then
        return jsonb_build_object('error', 'seat_limit');
    end if;
    insert into public.pilot_memberships
      (university_id, user_id, role, invitation_id, activated_at)
    select p_university, identity_id, 'student', invitation.id, current_at
    from auth.users u where u.id = identity_id and u.email_confirmed_at is not null
      and lower(btrim(u.email)) = invitation.email
    on conflict (university_id, user_id) do nothing;
    if not found then
        return jsonb_build_object('error', 'invitation_unavailable');
    end if;
    update public.pilot_invitations
    set accepted_at = current_at, accepted_by = identity_id where id = invitation.id;
    perform pilot_private.student_audit(p_university,invitation.id,'invitation_accepted',
                                       jsonb_build_object('student',identity_id));
    return jsonb_build_object('university_id', p_university, 'role', 'student');
end;
$$;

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
    ('team_attempt_limit_requested','Settings','University attempt limits','Attempt limit change requested')
) as actions(code,category,resource,label);

create function pilot_private.team_audit_permissions(p_value jsonb)
returns jsonb language sql stable set search_path='' as $$
    select case when jsonb_typeof(p_value)='array' then (
        select coalesce(jsonb_agg(permission order by permission),'[]') from pilot_private.team_permission_catalog
        where p_value ? permission) end
$$;
alter function pilot_private.audit_details(text,jsonb) rename to audit_details_before_team;
create function pilot_private.audit_details(p_action text,p_data jsonb)
returns jsonb language plpgsql stable set search_path='' as $$
declare before_state text; after_state text;
begin
    if p_action in ('team_invitation_issued','team_invitation_resent','team_invitation_revoked',
        'team_member_activated','team_member_suspended','team_member_reactivated','team_member_revoked','team_permissions_changed') then
        before_state:=case when p_data->>'before' in ('invited','active','suspended','revoked') then p_data->>'before' end;
        after_state:=case when p_data->>'after' in ('invited','active','suspended','revoked') then p_data->>'after' end;
        return jsonb_strip_nulls(jsonb_build_object(
            'before',nullif(jsonb_strip_nulls(jsonb_build_object('status',before_state,
                'permissions',pilot_private.team_audit_permissions(p_data->'previous_permissions'))),'{}'),
            'after',nullif(jsonb_strip_nulls(jsonb_build_object('status',after_state,
                'permissions',pilot_private.team_audit_permissions(p_data->'permissions'))),'{}')))
            ||pilot_private.audit_fields(p_data,array['invitation_id'],'uuid')
            ||pilot_private.audit_fields(p_data,array['expires_at','previous_expires_at'],'timestamp');
    end if;
    if p_action='team_attempt_limit_requested' then
        return pilot_private.audit_fields(p_data,array['daily_attempt_limit_requested','rolling_attempt_limit_requested'],'integer');
    end if;
    return pilot_private.audit_details_before_team(p_action,p_data);
end $$;

revoke all on pilot_private.team_permission_catalog from public,anon,authenticated,service_role;
revoke all on function pilot_private.team_is_owner(uuid),pilot_private.team_lock_owner(uuid),
    pilot_private.team_grants(uuid,uuid),pilot_private.team_remove_grants(uuid,uuid),
    pilot_private.team_audit(uuid,uuid,text,jsonb),pilot_private.team_audit_permissions(jsonb),
    pilot_private.audit_details(text,jsonb),public.pilot_admin_access(uuid),public.pilot_team_settings(uuid),
    public.pilot_team_invite(uuid,text),public.pilot_team_invitation_action(uuid,uuid,text),
    public.pilot_team_accept(uuid,text),public.pilot_team_permissions(uuid,uuid,integer,text[]),
    public.pilot_team_member_action(uuid,uuid,integer,text),public.pilot_seat_capacity(uuid),
    public.pilot_usage_limit_request(uuid,integer,integer) from public,anon,authenticated,service_role;
grant execute on function public.pilot_admin_access(uuid),public.pilot_team_settings(uuid),
    public.pilot_team_invite(uuid,text),public.pilot_team_invitation_action(uuid,uuid,text),
    public.pilot_team_accept(uuid,text),public.pilot_team_permissions(uuid,uuid,integer,text[]),
    public.pilot_team_member_action(uuid,uuid,integer,text),public.pilot_seat_capacity(uuid),
    public.pilot_usage_limit_request(uuid,integer,integer) to authenticated;

commit;
