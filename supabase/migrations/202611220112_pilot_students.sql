begin;

alter table public.pilot_memberships drop constraint pilot_memberships_status_check,
    alter column activated_at drop not null;
alter table public.pilot_memberships add check (status in ('pending','active','suspended','revoked')),
    add check (status not in ('active','suspended') or activated_at is not null),
    add check (status<>'pending' or activated_at is null);
alter table pilot_private.knowledge_permissions drop constraint knowledge_permissions_permission_check;
alter table pilot_private.knowledge_permissions add check (permission in (
    'knowledge_read','knowledge_write','knowledge_submit','knowledge_review','knowledge_publish',
    'knowledge_withdraw','knowledge_override','knowledge_download','academic_read','academic_manage','academic_context',
    'announcement_read','announcement_write','announcement_publish','announcement_withdraw',
    'student_read','student_invite','student_approve','student_status','student_academic','student_limits'));

create table pilot_private.student_registration_settings (
    university_id uuid primary key references public.pilot_universities(id),
    individual boolean not null default true,
    bulk boolean not null default true,
    domain boolean not null default false,
    automatic boolean not null default false,
    check (not automatic or domain)
);
-- Only the platform database operator can provision a verified binding.
-- One normalized, exact domain is bound to one tenant.
create table pilot_private.student_verified_domains (
    domain text primary key check (length(domain)<=253 and
       domain ~ '^[a-z0-9]([a-z0-9-]*[a-z0-9])?(\.[a-z0-9]([a-z0-9-]*[a-z0-9])?)+$'),
    university_id uuid not null references public.pilot_universities(id),
    verified_at timestamptz not null,
    enabled boolean not null default false
);
create table pilot_private.student_registrations (
    university_id uuid not null,
    user_id uuid not null,
    email text not null,
    domain text not null,
    status text not null check (status in ('pending','approved','rejected')),
    requested_at timestamptz not null default clock_timestamp(),
    decided_at timestamptz,
    primary key (university_id,user_id),
    foreign key (university_id,user_id)
      references public.pilot_memberships(university_id,user_id) on delete cascade
);
create table pilot_private.student_invite_batches (
    university_id uuid not null references public.pilot_universities(id),
    actor_id uuid not null references auth.users(id) on delete cascade,
    batch_id uuid not null,
    fingerprint bytea not null,
    result jsonb not null,
    created_at timestamptz not null default clock_timestamp(),
    primary key (university_id,actor_id,batch_id)
);
alter table pilot_private.student_registration_settings enable row level security;
alter table pilot_private.student_verified_domains enable row level security;
alter table pilot_private.student_registrations enable row level security;
alter table pilot_private.student_invite_batches enable row level security;
revoke all on pilot_private.student_registration_settings,pilot_private.student_verified_domains,
    pilot_private.student_registrations,pilot_private.student_invite_batches from public,anon,authenticated,service_role;

create function pilot_private.student_permission(p_university uuid,p_permission text)
returns boolean language sql stable set search_path='' as $$
    select pilot_private.knowledge_allowed(p_university,'student_read')
       and pilot_private.knowledge_allowed(p_university,p_permission)
$$;

create function pilot_private.student_admin_lock(p_university uuid,p_permission text)
returns boolean language plpgsql set search_path='' as $$
begin
    if not pilot_private.student_permission(p_university,p_permission)
       or not pilot_private.lock_chat_membership(p_university) then return false; end if;
    perform 1 from pilot_private.dashboard_access
        where (university_id,user_id)=(p_university,auth.uid()) for share;
    perform 1 from pilot_private.knowledge_permissions
        where (university_id,user_id)=(p_university,auth.uid()) order by permission for share;
    return pilot_private.student_permission(p_university,p_permission);
end $$;

create function pilot_private.student_audit(p_university uuid,p_subject uuid,p_action text,p_detail jsonb default '{}')
returns void language sql set search_path='' as $$
    insert into pilot_private.knowledge_audit(university_id,document_id,action,actor_id,detail)
        values(p_university,coalesce(p_subject,p_university),'student_'||p_action,auth.uid(),p_detail)
$$;

create function pilot_private.student_capacity(p_university uuid,p_at timestamptz)
returns jsonb language sql stable set search_path='' as $$
    select jsonb_build_object('allowance',e.rollout_seat_cap,'occupied',t.active,'reserved',t.reserved,
        'available',greatest(0,e.rollout_seat_cap-t.active-t.reserved),
        'admissible',greatest(0,least(e.rollout_seat_cap-t.active-t.reserved,c.rollout_student_cap-a.active-a.reserved)))
    from public.pilot_entitlements e
    cross join pilot_private.platform_student_capacity c
    cross join lateral pilot_private.seats(p_university,'student',p_at) t
    cross join lateral pilot_private.seats(null,'student',p_at) a
    where e.university_id=p_university
$$;

create function pilot_private.student_registration_config(p_university uuid)
returns jsonb language sql stable set search_path='' as $$
    select jsonb_build_object('individual',coalesce(s.individual,true),'bulk',coalesce(s.bulk,true),
        'domain',coalesce(s.domain,false),'automatic',coalesce(s.automatic,false),
        'domains',(select coalesce(jsonb_agg(jsonb_build_object('domain',d.domain,'enabled',d.enabled) order by d.domain),'[]')
                   from pilot_private.student_verified_domains d where d.university_id=p_university))
    from (values (p_university)) u(id)
    left join pilot_private.student_registration_settings s on s.university_id=u.id
$$;

create function pilot_private.student_email_state(p_university uuid,p_email text,p_at timestamptz)
returns text language sql stable set search_path='' as $$
    select case
        when p_email is null or length(p_email)>254 or length(split_part(p_email,'@',1))>64
          or p_email !~ '^[^[:space:]@[:cntrl:]]+@[a-z0-9]([a-z0-9-]*[a-z0-9])?(\.[a-z0-9]([a-z0-9-]*[a-z0-9])?)+$'
          then 'invalid_email'
        when exists(select 1 from public.pilot_memberships m join auth.users u on u.id=m.user_id
             where m.university_id=p_university and lower(btrim(u.email))=p_email) then 'already_member'
        when exists(select 1 from public.pilot_invitations i where i.university_id=p_university and i.email=p_email
             and i.accepted_at is null and i.revoked_at is null and i.expires_at>p_at) then 'invite_pending'
        else 'ready' end
$$;

create function pilot_private.student_issue_invitation(p_university uuid,p_email text,p_method text)
returns jsonb language plpgsql set search_path='' as $$
declare result jsonb; outcome text; target text:=lower(btrim(p_email));
begin
    if not pilot_private.student_permission(p_university,'student_invite')
       or (pilot_private.lock_capacity(p_university)).university_id is null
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

create or replace function public.pilot_invite_student(p_university uuid,p_email text)
returns jsonb language sql security definer set search_path='' as $$
    select pilot_private.student_issue_invitation(p_university,p_email,'individual')
$$;

create function public.pilot_student_invitation_action(p_university uuid,p_invitation uuid,p_action text)
returns jsonb language plpgsql security definer set search_path='' as $$
declare invitation public.pilot_invitations; moment timestamptz; token text; enabled boolean;
begin
    if not pilot_private.student_permission(p_university,'student_invite')
       or (pilot_private.lock_capacity(p_university)).university_id is null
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
        perform pilot_private.student_audit(p_university,p_invitation,'invitation_resent');
        return jsonb_build_object('invitation_id',p_invitation,'token',token,'expires_at',moment+interval '7 days');
    end if;
    return jsonb_build_object('error','invalid_input');
end $$;

create or replace function public.pilot_revoke_invitation(p_university uuid,p_invitation uuid)
returns jsonb language sql security definer set search_path='' as $$
    select public.pilot_student_invitation_action(p_university,p_invitation,'revoke')
$$;

create function public.pilot_student_invite_batch(p_university uuid,p_emails jsonb,p_batch uuid,p_confirm boolean)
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
        if (pilot_private.lock_capacity(p_university)).university_id is null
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
    where i.university_id = p_university and i.token_hash = sha256(convert_to(p_token, 'UTF8'));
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
    if not found or limits.university_id is null or invitation.revoked_at is not null
       or invitation.accepted_at is not null or invitation.expires_at <= current_at
       or invitation.token_hash<>sha256(convert_to(p_token,'UTF8')) then
        return jsonb_build_object('error', 'invitation_unavailable');
    end if;
    if pilot_private.active_role(p_university) is not null or exists (
       select 1 from public.pilot_memberships m where (m.university_id,m.user_id)=(p_university,identity_id)
       and (invitation.role='student' or m.role='student')
    ) then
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
    if invitation.role='student' then
        perform pilot_private.student_audit(p_university,invitation.id,'invitation_accepted',
                                           jsonb_build_object('student',identity_id));
    end if;
    return jsonb_build_object('university_id', p_university, 'role', invitation.role);
end;
$$;

create function pilot_private.confirm_student_academic(p_university uuid,p_user uuid,p_primary uuid,p_intake uuid,p_additional jsonb)
returns jsonb language plpgsql security definer set search_path='' as $$
declare old_profile jsonb; old_additional jsonb; item jsonb; p uuid; i uuid; seen uuid[];
begin
    perform pg_advisory_xact_lock(hashtextextended(p_university::text,220105));
    perform 1 from public.pilot_memberships where university_id=p_university and user_id=p_user and role='student'
        and status in ('active','suspended') and activated_at is not null and (expires_at is null or expires_at>clock_timestamp()) for share;
    if not found then return jsonb_build_object('error','knowledge_unavailable'); end if;
    if coalesce(jsonb_typeof(p_additional),'')<>'array' or p_primary is null or p_intake is null then
        return jsonb_build_object('error','invalid_input');
    end if;
    if jsonb_array_length(p_additional)>9 then return jsonb_build_object('error','invalid_input'); end if;
    if not exists(select 1 from pilot_private.academic_entities irow where
        (irow.university_id,irow.id,irow.parent_id,irow.kind)=(p_university,p_intake,p_primary,'intake')
        and pilot_private.academic_entity_active(p_university,p_intake)) then return jsonb_build_object('error','academic_relationship'); end if;
    seen:=array[p_primary];
    for item in select value from jsonb_array_elements(p_additional) loop
        begin
            p:=(item->>'programme')::uuid; i:=(item->>'intake')::uuid;
        exception when invalid_text_representation then return jsonb_build_object('error','invalid_input');
        end;
        if p is null or p=any(seen) or not exists(select 1 from pilot_private.academic_entities x where
            (x.university_id,x.id,x.parent_id,x.kind)=(p_university,i,p,'intake')
            and pilot_private.academic_entity_active(p_university,i)) then
            return jsonb_build_object('error','academic_relationship');
        end if;
        seen:=array_append(seen,p);
    end loop;
    select to_jsonb(a) into old_profile from pilot_private.academic_profiles a where a.university_id=p_university and a.user_id=p_user;
    select coalesce(jsonb_agg(to_jsonb(a)),'[]') into old_additional from pilot_private.academic_profile_additional a
        where a.university_id=p_university and a.user_id=p_user;
    insert into pilot_private.academic_profiles(university_id,user_id,primary_programme,primary_intake,confirmed_by)
        values(p_university,p_user,p_primary,p_intake,auth.uid())
        on conflict(university_id,user_id) do update set primary_programme=excluded.primary_programme,
            primary_intake=excluded.primary_intake,confirmed_by=excluded.confirmed_by,confirmed_at=clock_timestamp();
    delete from pilot_private.academic_profile_additional where university_id=p_university and user_id=p_user;
    insert into pilot_private.academic_profile_additional
        select p_university,p_user,(value->>'programme')::uuid,(value->>'intake')::uuid from jsonb_array_elements(p_additional);
    insert into pilot_private.knowledge_audit(university_id,document_id,action,actor_id,detail)
        values(p_university,p_user,'academic_context_confirmed',auth.uid(),
            jsonb_build_object('before',old_profile,'old_additional',old_additional,
                'primary',p_primary,'intake',p_intake,'additional',p_additional));
    return jsonb_build_object('confirmed',true);
end $$;


create or replace function public.pilot_academic_confirm(p_university uuid,p_user uuid,p_primary uuid,p_intake uuid,p_additional jsonb)
returns jsonb language plpgsql security definer set search_path='' as $$
begin
    if not pilot_private.academic_action_lock(p_university,'academic_context') then
        return jsonb_build_object('error','forbidden');
    end if;
    return pilot_private.confirm_student_academic(p_university,p_user,p_primary,p_intake,p_additional);
end $$;

create function public.pilot_student_academic(p_university uuid,p_user uuid,p_primary uuid,p_intake uuid,p_additional jsonb)
returns jsonb language plpgsql security definer set search_path='' as $$
begin
    if not pilot_private.student_admin_lock(p_university,'student_academic') then
        return jsonb_build_object('error','forbidden');
    end if;
    return pilot_private.confirm_student_academic(p_university,p_user,p_primary,p_intake,p_additional);
end $$;
revoke all on function pilot_private.confirm_student_academic(uuid,uuid,uuid,uuid,jsonb),
    public.pilot_student_academic(uuid,uuid,uuid,uuid,jsonb) from public,anon,authenticated,service_role;
grant execute on function public.pilot_student_academic(uuid,uuid,uuid,uuid,jsonb) to authenticated;

create function public.pilot_student_registration_settings(p_university uuid,p_settings jsonb,p_domains text[])
returns jsonb language plpgsql security definer set search_path='' as $$
declare before_settings jsonb;
begin
    if not pilot_private.student_permission(p_university,'student_approve')
       or (pilot_private.lock_capacity(p_university)).university_id is null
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

create function pilot_private.student_verified_email()
returns text language sql stable set search_path='' as $$
    select lower(btrim(u.email)) from auth.users u where id=auth.uid()
       and email_confirmed_at is not null and coalesce(auth.jwt()->>'is_anonymous','false')='false'
$$;

create function public.pilot_student_register()
returns jsonb language plpgsql security definer set search_path='' as $$
declare identity uuid:=auth.uid(); verified text; target_domain text; tenant uuid; moment timestamptz;
    registration pilot_private.student_registrations; policy pilot_private.student_registration_settings; automatic boolean;
begin
    perform public.lock_account_for_sensitive_operation();
    verified:=pilot_private.student_verified_email();
    target_domain:=split_part(verified,'@',2);
    select university_id into tenant from pilot_private.student_verified_domains where domain=target_domain and enabled;
    if tenant is null or (pilot_private.lock_capacity(tenant)).university_id is null then
        return jsonb_build_object('error','registration_unavailable');
    end if;
    select * into policy from pilot_private.student_registration_settings where university_id=tenant and domain;
    if not found or verified is distinct from pilot_private.student_verified_email() or not exists (
        select 1 from pilot_private.student_verified_domains where (university_id,domain)=(tenant,target_domain) and enabled
    ) then return jsonb_build_object('error','registration_unavailable'); end if;
    select * into registration from pilot_private.student_registrations where (university_id,user_id)=(tenant,identity);
    if found then return jsonb_build_object('status',registration.status,'university_id',tenant); end if;
    moment:=clock_timestamp();
    if exists(select 1 from public.pilot_memberships where (university_id,user_id)=(tenant,identity))
        then return jsonb_build_object('error','already_member'); end if;
    if pilot_private.student_email_state(tenant,verified,moment)='invite_pending'
        then return jsonb_build_object('error','invite_pending'); end if;
    automatic:=policy.automatic and (pilot_private.student_capacity(tenant,moment)->>'admissible')::integer>0;
    insert into public.pilot_memberships(university_id,user_id,role,status,activated_at)
        values(tenant,identity,'student',case when automatic then 'active' else 'pending' end,
               case when automatic then moment end);
    insert into pilot_private.student_registrations(university_id,user_id,email,domain,status,decided_at)
        values(tenant,identity,verified,target_domain,case when automatic then 'approved' else 'pending' end,
               case when automatic then moment end);
    perform pilot_private.student_audit(tenant,identity,
        case when automatic then 'registration_automatically_approved' else 'registration_requested' end);
    return jsonb_build_object('status',case when automatic then 'approved' else 'pending' end,'university_id',tenant);
end $$;

create function public.pilot_student_registration_decide(p_university uuid,p_student uuid,p_action text)
returns jsonb language plpgsql security definer set search_path='' as $$
declare registration pilot_private.student_registrations; moment timestamptz;
begin
    if not pilot_private.student_permission(p_university,'student_approve')
       or (pilot_private.lock_capacity(p_university)).university_id is null
       or not pilot_private.student_admin_lock(p_university,'student_approve') then
        return jsonb_build_object('error','forbidden');
    end if;
    if p_action is null or p_action not in ('approve','reject') then return jsonb_build_object('error','invalid_input'); end if;
    select * into registration from pilot_private.student_registrations
        where (university_id,user_id)=(p_university,p_student);
    if not found then return jsonb_build_object('error','membership_unavailable'); end if;
    if registration.status<>'pending' then return jsonb_build_object('error','invalid_state'); end if;
    moment:=clock_timestamp();
    if p_action='approve' then
        if not exists(select 1 from auth.users u join pilot_private.student_verified_domains d
            on (d.university_id,d.domain)=(p_university,registration.domain) and d.enabled
            join pilot_private.student_registration_settings s on s.university_id=d.university_id and s.domain
            where u.id=p_student and u.email_confirmed_at is not null and lower(btrim(u.email))=registration.email) then
            return jsonb_build_object('error','registration_unavailable');
        end if;
        if coalesce((pilot_private.student_capacity(p_university,moment)->>'admissible')::integer,0)<=0 then
            return jsonb_build_object('error','seat_limit');
        end if;
    end if;
    update public.pilot_memberships set status=case when p_action='approve' then 'active' else 'revoked' end,
        activated_at=case when p_action='approve' then moment end,
        revoked_at=case when p_action='reject' then moment end,
        revoked_by=case when p_action='reject' then auth.uid() end
    where (university_id,user_id)=(p_university,p_student) and role='student' and status='pending';
    if not found then return jsonb_build_object('error','invalid_state'); end if;
    update pilot_private.student_registrations set status=case when p_action='approve' then 'approved' else 'rejected' end,
        decided_at=moment where (university_id,user_id)=(p_university,p_student) returning * into registration;
    perform pilot_private.student_audit(p_university,p_student,'registration_'||registration.status);
    return jsonb_build_object('status',registration.status);
end $$;

create function public.pilot_student_status(p_university uuid,p_student uuid,p_action text)
returns jsonb language plpgsql security definer set search_path='' as $$
declare member public.pilot_memberships; moment timestamptz; next_status text;
begin
    if not pilot_private.student_permission(p_university,'student_status')
       or (pilot_private.lock_capacity(p_university)).university_id is null
       or not pilot_private.student_admin_lock(p_university,'student_status') then
        return jsonb_build_object('error','forbidden');
    end if;
    select * into member from public.pilot_memberships where (university_id,user_id)=(p_university,p_student)
        and role='student' for update;
    if not found then return jsonb_build_object('error','membership_unavailable'); end if;
    moment:=clock_timestamp();
    next_status:=case
        when p_action='suspend' and member.status='active' then 'suspended'
        when p_action='reactivate' and member.status='suspended' then 'active'
        when p_action='revoke' and member.status in ('active','suspended') then 'revoked' end;
    if next_status is null then return jsonb_build_object('error','invalid_state'); end if;
    if next_status='active' then
        if not exists(select 1 from auth.users where id=p_student and email_confirmed_at is not null)
           or (member.expires_at is not null and member.expires_at<=moment) then
            return jsonb_build_object('error','membership_unavailable');
        end if;
        if coalesce((pilot_private.student_capacity(p_university,moment)->>'admissible')::integer,0)<=0 then
            return jsonb_build_object('error','seat_limit');
        end if;
    end if;
    update public.pilot_memberships set status=next_status,
        revoked_at=case when next_status='revoked' then moment end,
        revoked_by=case when next_status='revoked' then auth.uid() end
    where (university_id,user_id)=(p_university,p_student);
    perform pilot_private.student_audit(p_university,p_student,'membership_'||next_status,
        jsonb_build_object('previous',member.status));
    return jsonb_build_object('status',next_status);
end $$;

create or replace function public.pilot_revoke_student(p_university uuid,p_student uuid)
returns jsonb language sql security definer set search_path='' as $$
    select public.pilot_student_status(p_university,p_student,'revoke')
$$;

create function public.pilot_students_admin(p_university uuid)
returns jsonb language plpgsql stable security definer set search_path='' as $$
declare moment timestamptz:=statement_timestamp(); can_invite boolean; can_approve boolean; can_academic boolean;
begin
    if not pilot_private.student_permission(p_university,'student_read') then return jsonb_build_object('error','forbidden'); end if;
    can_invite:=pilot_private.student_permission(p_university,'student_invite');
    can_approve:=pilot_private.student_permission(p_university,'student_approve');
    can_academic:=pilot_private.student_permission(p_university,'student_academic');
    return jsonb_build_object('capacity',pilot_private.student_capacity(p_university,moment),
      'permissions',jsonb_build_object('invite',can_invite,'approve',can_approve,'academic',can_academic,
          'status',pilot_private.student_permission(p_university,'student_status'),
          'limits',pilot_private.student_permission(p_university,'student_limits')),
      'students',(select coalesce(jsonb_agg(v order by v.email,v.id),'[]') from (
         select m.user_id id,u.email,
            case when m.status='active' and m.expires_at<=moment then 'expired' else m.status end as status,
            m.activated_at,m.created_at,m.updated_at,
            case when can_academic then (select jsonb_build_object(
              'programme',p.primary_programme,'intake',p.primary_intake,'faculty',e.parent_id,
              'confirmed_at',p.confirmed_at,'additional',(
                select coalesce(jsonb_agg(jsonb_build_object('programme',x.programme_id,'intake',x.intake_id,'faculty',y.parent_id)
                    order by x.programme_id),'[]')
                from pilot_private.academic_profile_additional x join pilot_private.academic_entities y
                  on (y.university_id,y.id)=(x.university_id,x.programme_id)
                where (x.university_id,x.user_id)=(m.university_id,m.user_id)))
              from pilot_private.academic_profiles p join pilot_private.academic_entities e
                on (e.university_id,e.id)=(p.university_id,p.primary_programme)
              where (p.university_id,p.user_id)=(m.university_id,m.user_id)) end as academic
         from public.pilot_memberships m join auth.users u on u.id=m.user_id
         where m.university_id=p_university and m.role='student' and
           not exists(select 1 from pilot_private.student_registrations z
                      where (z.university_id,z.user_id)=(m.university_id,m.user_id) and z.status='rejected')
      ) v),
      'invitations',case when can_invite then (select coalesce(jsonb_agg(v order by v.expires_at desc,v.id),'[]') from (
          select id,email,expires_at,case when accepted_at is not null then 'accepted' when revoked_at is not null then 'revoked'
               when expires_at<=moment then 'expired' else 'pending' end as status
          from public.pilot_invitations where university_id=p_university and role='student'
      ) v) else '[]'::jsonb end,
      'registrations',case when can_approve then (select coalesce(jsonb_agg(v order by v.requested_at desc,v.user_id),'[]') from (
          select user_id,email,status,requested_at,decided_at from pilot_private.student_registrations where university_id=p_university
      ) v) else '[]'::jsonb end,
      'pending_count',(select count(*) from pilot_private.student_registrations where university_id=p_university and status='pending'),
      'settings',case when can_approve then pilot_private.student_registration_config(p_university) end,
      'catalog',case when can_academic then (select coalesce(jsonb_agg(jsonb_build_object(
          'id',id,'name',name,'kind',kind,'parent_id',parent_id,
          'selectable',pilot_private.academic_entity_active(p_university,id)) order by name,id),'[]')
          from pilot_private.academic_entities where university_id=p_university) else '[]'::jsonb end);
end $$;

revoke all on function pilot_private.student_permission(uuid,text),pilot_private.student_admin_lock(uuid,text),
    pilot_private.student_audit(uuid,uuid,text,jsonb),pilot_private.student_capacity(uuid,timestamptz),
    pilot_private.student_registration_config(uuid),pilot_private.student_email_state(uuid,text,timestamptz),
    pilot_private.student_issue_invitation(uuid,text,text),pilot_private.student_verified_email()
    from public,anon,authenticated,service_role;
revoke all on function public.pilot_students_admin(uuid),public.pilot_student_invitation_action(uuid,uuid,text),
    public.pilot_student_invite_batch(uuid,jsonb,uuid,boolean),public.pilot_student_register(),
    public.pilot_student_registration_settings(uuid,jsonb,text[]),public.pilot_student_registration_decide(uuid,uuid,text),
    public.pilot_student_status(uuid,uuid,text)
    from public,anon,authenticated,service_role;
grant execute on function public.pilot_students_admin(uuid),public.pilot_student_invitation_action(uuid,uuid,text),
    public.pilot_student_invite_batch(uuid,jsonb,uuid,boolean),public.pilot_student_register(),
    public.pilot_student_registration_settings(uuid,jsonb,text[]),public.pilot_student_registration_decide(uuid,uuid,text),
    public.pilot_student_status(uuid,uuid,text) to authenticated;
commit;
