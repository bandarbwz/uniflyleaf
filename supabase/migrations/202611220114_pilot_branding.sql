begin;

alter table pilot_private.knowledge_permissions drop constraint knowledge_permissions_permission_check;
alter table pilot_private.knowledge_permissions add check (permission in (
    'knowledge_read','knowledge_write','knowledge_submit','knowledge_review','knowledge_publish',
    'knowledge_withdraw','knowledge_override','knowledge_download','academic_read','academic_manage','academic_context',
    'announcement_read','announcement_write','announcement_publish','announcement_withdraw',
    'student_read','student_invite','student_approve','student_status','student_academic','student_limits',
    'branding_read','branding_write','branding_publish'));

-- Branding never updates the university, entitlement or authentication rows.
create table pilot_private.branding_logos (
    university_id uuid not null references public.pilot_universities(id),
    id uuid not null default gen_random_uuid(),
    mime text not null check (mime in ('image/png','image/jpeg')),
    original bytea not null check (octet_length(original) between 8 and 2097152),
    digest bytea generated always as (sha256(original)) stored,
    primary key (university_id,id),
    unique (university_id,mime,digest)
);
create table pilot_private.branding_versions (
    university_id uuid not null references public.pilot_universities(id),
    version integer not null check (version>0),
    config jsonb not null,
    logo_id uuid,
    published_at timestamptz not null default clock_timestamp(),
    published_by uuid not null,
    primary key (university_id,version),
    foreign key (university_id,logo_id) references pilot_private.branding_logos(university_id,id)
);
create table pilot_private.branding_state (
    university_id uuid primary key references public.pilot_universities(id),
    revision integer not null default 0 check (revision>=0),
    published_version integer,
    draft jsonb,
    draft_logo uuid,
    check (draft is not null or draft_logo is null),
    foreign key (university_id,draft_logo) references pilot_private.branding_logos(university_id,id),
    foreign key (university_id,published_version) references pilot_private.branding_versions(university_id,version)
);
alter table pilot_private.branding_logos enable row level security;
alter table pilot_private.branding_versions enable row level security;
alter table pilot_private.branding_state enable row level security;
revoke all on pilot_private.branding_logos,pilot_private.branding_versions,pilot_private.branding_state
    from public,anon,authenticated,service_role;

create function pilot_private.branding_defaults(p_university uuid)
returns jsonb language sql stable set search_path='' as $$
    select jsonb_build_object('display_name',btrim(display_name),
        'light',jsonb_build_object('primary','#193153','secondary','#345f91'),
        'dark',jsonb_build_object('primary','#b8d2f3','secondary','#98c6ff'))
    from public.pilot_universities where id=p_university
$$;

create function pilot_private.branding_luminance(p_color text)
returns double precision language sql immutable strict set search_path='' as $$
    select sum(weight * case when value<=0.04045 then value/12.92 else power((value+0.055)/1.055,2.4) end)
    from (select weight,get_byte(decode(substring(p_color from 2),'hex'),component)/255.0::double precision as value
          from (values (0,0.2126),(1,0.7152),(2,0.0722)) channels(component,weight)) channels
$$;

-- Both colors must support text or filled controls against both fixed surfaces.
create function pilot_private.branding_validate(p_config jsonb)
returns text language plpgsql immutable set search_path='' as $$
declare field text; mode text; color text; surface text; color_lum double precision; surface_lum double precision;
begin
    if coalesce(jsonb_typeof(p_config),'')<>'object'
       or p_config-array['display_name','light','dark']<>'{}'::jsonb
       or jsonb_typeof(p_config->'display_name') is distinct from 'string'
       or length(btrim(p_config->>'display_name')) not between 1 and 160
       or (p_config->>'display_name') ~ '[[:cntrl:]]' then return 'branding_name'; end if;
    foreach mode in array array['light','dark'] loop
        if coalesce(jsonb_typeof(p_config->mode),'')<>'object' or
            (p_config->mode)-array['primary','secondary']<>'{}'::jsonb then return 'branding_color'; end if;
        foreach field in array array['primary','secondary'] loop
            color:=p_config->mode->>field;
            if jsonb_typeof(p_config->mode->field) is distinct from 'string' or color !~ '^#[0-9a-fA-F]{6}$' then
                return 'branding_color';
            end if;
            color_lum:=pilot_private.branding_luminance(color);
            foreach surface in array case when mode='light' then array['#edf4fc','#ffffff']
                                                            else array['#193153','#263c65'] end loop
                surface_lum:=pilot_private.branding_luminance(surface);
                if (greatest(color_lum,surface_lum)+0.05)/(least(color_lum,surface_lum)+0.05)<4.5 then
                    return 'branding_'||mode||'_'||field||'_contrast';
                end if;
            end loop;
        end loop;
    end loop;
    return null;
end $$;

create function pilot_private.branding_admin_lock(p_university uuid,p_permission text)
returns boolean language plpgsql set search_path='' as $$
begin
    if not pilot_private.knowledge_allowed(p_university,'branding_read')
       or not pilot_private.knowledge_allowed(p_university,p_permission)
       or not pilot_private.lock_chat_membership(p_university) then return false; end if;
    perform 1 from pilot_private.dashboard_access where (university_id,user_id)=(p_university,auth.uid()) for share;
    perform 1 from pilot_private.knowledge_permissions where (university_id,user_id)=(p_university,auth.uid())
        order by permission for share;
    return pilot_private.knowledge_allowed(p_university,'branding_read')
        and pilot_private.knowledge_allowed(p_university,p_permission);
end $$;

create function pilot_private.branding_record(p_config jsonb,p_logo uuid)
returns jsonb language sql immutable set search_path='' as $$
    select p_config||jsonb_build_object('has_logo',p_logo is not null)
$$;

create function pilot_private.branding_audit_record(p_university uuid,p_config jsonb,p_logo uuid)
returns jsonb language sql stable set search_path='' as $$
    select case when p_config is null then null else pilot_private.branding_record(p_config,p_logo)
        ||jsonb_build_object('logo',(select jsonb_build_object('mime',mime,'sha256',encode(digest,'hex'))
                                 from pilot_private.branding_logos where (university_id,id)=(p_university,p_logo))) end
$$;

create function public.pilot_branding_get(p_university uuid,p_admin boolean)
returns jsonb language plpgsql stable security definer set search_path='' as $$
declare state pilot_private.branding_state; previous pilot_private.branding_versions; published jsonb; defaults jsonb;
begin
    if pilot_private.active_role(p_university) is null
        or (p_admin is true and not pilot_private.knowledge_allowed(p_university,'branding_read')) then
        return jsonb_build_object('error','forbidden');
    end if;
    select * into state from pilot_private.branding_state where university_id=p_university;
    select * into previous from pilot_private.branding_versions
        where (university_id,version)=(p_university,state.published_version);
    defaults:=pilot_private.branding_defaults(p_university);
    published:=pilot_private.branding_record(coalesce(previous.config,defaults),previous.logo_id)||
        jsonb_build_object('version',coalesce(previous.version,0));
    if p_admin is not true then return published; end if;
    return jsonb_build_object('published',published,'defaults',defaults,'revision',coalesce(state.revision,0),
        'draft',pilot_private.branding_record(state.draft,state.draft_logo),
        'permissions',jsonb_build_object('write',pilot_private.knowledge_allowed(p_university,'branding_write'),
                                         'publish',pilot_private.knowledge_allowed(p_university,'branding_publish')),
        'history',(select coalesce(jsonb_agg(h order by h.version desc),'[]') from (
            select version,config->>'display_name' as display_name,published_at
            from pilot_private.branding_versions where university_id=p_university order by version desc limit 50
        ) h));
end $$;

create function public.pilot_branding_logo(p_university uuid,p_version integer,p_admin boolean)
returns jsonb language plpgsql stable security definer set search_path='' as $$
declare logo pilot_private.branding_logos;
begin
    if pilot_private.active_role(p_university) is null
        or (p_admin is true and not pilot_private.knowledge_allowed(p_university,'branding_read')) then
        return jsonb_build_object('error','forbidden');
    end if;
    if p_admin is true then
        select l.* into logo from pilot_private.branding_state s join pilot_private.branding_logos l
            on (l.university_id,l.id)=(s.university_id,s.draft_logo)
            where s.university_id=p_university and s.revision=p_version and s.draft is not null;
    else
        select l.* into logo from pilot_private.branding_state s join pilot_private.branding_versions v
            on (v.university_id,v.version)=(s.university_id,s.published_version)
            join pilot_private.branding_logos l on (l.university_id,l.id)=(v.university_id,v.logo_id)
            where s.university_id=p_university and v.version=p_version;
    end if;
    if logo.id is null then return jsonb_build_object('error','branding_logo_unavailable'); end if;
    return jsonb_build_object('mime',logo.mime,'original',replace(encode(logo.original,'base64'),chr(10),''));
end $$;

create function public.pilot_branding_change(p_university uuid,p_revision integer,p_action text,p_config jsonb,
    p_logo_action text,p_file jsonb,p_worker text)
returns jsonb language plpgsql security definer set search_path='' as $$
declare state pilot_private.branding_state; previous pilot_private.branding_versions;
    next_config jsonb; next_logo uuid; logo_bytes bytea; logo_mime text; invalid text; before_config jsonb;
    published integer;
begin
    if p_action is null or p_action not in ('save','publish','discard','restore')
       or p_revision is null or p_revision<0 then return jsonb_build_object('error','invalid_input'); end if;
    if not pilot_private.branding_admin_lock(p_university,
        case when p_action='publish' then 'branding_publish' else 'branding_write' end) then
        return jsonb_build_object('error','forbidden');
    end if;
    perform pg_advisory_xact_lock(hashtextextended(p_university::text,220114));
    insert into pilot_private.branding_state(university_id) values(p_university) on conflict do nothing;
    select * into state from pilot_private.branding_state where university_id=p_university for update;
    if state.revision<>p_revision then return jsonb_build_object('error','branding_changed'); end if;
    select * into previous from pilot_private.branding_versions
        where (university_id,version)=(p_university,state.published_version);
    published:=state.published_version;
    before_config:=pilot_private.branding_audit_record(p_university,
        coalesce(state.draft,previous.config,pilot_private.branding_defaults(p_university)),
        case when state.draft is not null then state.draft_logo else previous.logo_id end);
    if p_action='save' then
        if p_logo_action is null or p_logo_action not in ('keep','remove','replace')
           or (p_file is not null)<>(p_logo_action='replace') or octet_length(p_config::text)>2000 then
            return jsonb_build_object('error','invalid_input');
        end if;
        invalid:=pilot_private.branding_validate(p_config);
        if invalid is not null then return jsonb_build_object('error',invalid); end if;
        next_config:=jsonb_set(p_config,'{display_name}',to_jsonb(btrim(p_config->>'display_name')));
        if p_logo_action='keep' then
            next_logo:=case when state.draft is not null then state.draft_logo else previous.logo_id end;
        elsif p_logo_action='replace' then
            -- The server upload capability is granted only after full image decoding.
            if p_worker is null or length(p_worker) not between 24 and 128 or not exists(
                select 1 from pilot_private.knowledge_upload_config where worker_digest=sha256(convert_to(p_worker,'UTF8'))
            ) then return jsonb_build_object('error','forbidden'); end if;
            logo_mime:=p_file->>'mime';
            if coalesce(logo_mime,'') not in ('image/png','image/jpeg')
               or coalesce(length(p_file->>'original'),0) not between 12 and 2796204 then
                return jsonb_build_object('error','invalid_input');
            end if;
            begin
                logo_bytes:=decode(p_file->>'original','base64');
            exception when invalid_parameter_value then return jsonb_build_object('error','invalid_input');
            end;
            if octet_length(logo_bytes) not between 8 and 2097152
                or (logo_mime='image/png' and substring(logo_bytes from 1 for 8)<>decode('89504e470d0a1a0a','hex'))
                or (logo_mime='image/jpeg' and substring(logo_bytes from 1 for 3)<>decode('ffd8ff','hex')) then
                return jsonb_build_object('error','invalid_input');
            end if;
            insert into pilot_private.branding_logos(university_id,mime,original) values(p_university,logo_mime,logo_bytes)
                on conflict (university_id,mime,digest) do nothing returning id into next_logo;
            if next_logo is null then
                select l.id into next_logo from pilot_private.branding_logos l
                where (l.university_id,l.mime,l.digest)=(p_university,logo_mime,sha256(logo_bytes));
            end if;
        end if;
    elsif p_action='restore' then
        next_config:=pilot_private.branding_defaults(p_university);
    else
        if state.draft is null then return jsonb_build_object('error','branding_changed'); end if;
        if p_action='publish' then
            invalid:=pilot_private.branding_validate(state.draft);
            if invalid is not null then return jsonb_build_object('error',invalid); end if;
            published:=coalesce(state.published_version,0)+1;
            insert into pilot_private.branding_versions(university_id,version,config,logo_id,published_by)
                values(p_university,published,state.draft,state.draft_logo,auth.uid());
        end if;
    end if;
    update pilot_private.branding_state set revision=revision+1,published_version=published,draft=next_config,draft_logo=next_logo
        where university_id=p_university;
    insert into pilot_private.knowledge_audit(university_id,document_id,version,action,actor_id,detail)
        values(p_university,p_university,published,'branding_'||p_action,auth.uid(),jsonb_build_object(
          'revision',state.revision+1,
          'before',case when p_action='publish' then pilot_private.branding_audit_record(p_university,
                coalesce(previous.config,pilot_private.branding_defaults(p_university)),previous.logo_id)
              else before_config end,
          'after',pilot_private.branding_audit_record(p_university,
              case p_action when 'publish' then state.draft when 'discard' then coalesce(previous.config,
                  pilot_private.branding_defaults(p_university)) else next_config end,
              case p_action when 'publish' then state.draft_logo when 'discard' then previous.logo_id else next_logo end)));
    -- Discarded draft-only images are no longer addressable. Published assets
    -- remain linked to their historical version.
    delete from pilot_private.branding_logos l
        where (l.university_id,l.id)=(p_university,state.draft_logo) and l.id is distinct from next_logo
            and not exists(select 1 from pilot_private.branding_versions v
                           where (v.university_id,v.logo_id)=(l.university_id,l.id));
    return jsonb_build_object('revision',state.revision+1,'version',coalesce(published,0));
end $$;

revoke all on function pilot_private.branding_defaults(uuid),pilot_private.branding_luminance(text),
    pilot_private.branding_validate(jsonb),pilot_private.branding_admin_lock(uuid,text),
    pilot_private.branding_record(jsonb,uuid),pilot_private.branding_audit_record(uuid,jsonb,uuid)
    from public,anon,authenticated,service_role;
revoke all on function public.pilot_branding_get(uuid,boolean),public.pilot_branding_logo(uuid,integer,boolean),
    public.pilot_branding_change(uuid,integer,text,jsonb,text,jsonb,text)
    from public,anon,authenticated,service_role;
grant execute on function public.pilot_branding_get(uuid,boolean),public.pilot_branding_logo(uuid,integer,boolean),
    public.pilot_branding_change(uuid,integer,text,jsonb,text,jsonb,text) to authenticated;

commit;
