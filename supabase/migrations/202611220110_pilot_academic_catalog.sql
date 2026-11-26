begin;

alter table pilot_private.knowledge_permissions drop constraint knowledge_permissions_permission_check;
alter table pilot_private.knowledge_permissions add check (permission in (
    'knowledge_read','knowledge_write','knowledge_submit','knowledge_review','knowledge_publish',
    'knowledge_withdraw','knowledge_override','knowledge_download','academic_read','academic_manage','academic_context'
));

create table pilot_private.academic_entities (
    university_id uuid not null references public.pilot_universities(id),
    id uuid not null default gen_random_uuid(),
    kind text not null check (kind in ('faculty','programme','intake')),
    parent_id uuid,
    parent_kind text generated always as (case kind when 'programme' then 'faculty' when 'intake' then 'programme' end) stored,
    name text not null check (char_length(btrim(name)) between 1 and 160),
    code text,
    aliases text[] not null default '{}',
    status text not null default 'active' check (status in ('active','inactive','archived')),
    starts_on date,
    ends_on date,
    revision integer not null default 1,
    created_at timestamptz not null default clock_timestamp(),
    updated_at timestamptz not null default clock_timestamp(),
    primary key (university_id,id),
    unique (university_id,id,kind),
    unique (university_id,id,parent_id),
    foreign key (university_id,parent_id,parent_kind) references pilot_private.academic_entities(university_id,id,kind),
    check ((kind='faculty')=(parent_id is null)),
    check (ends_on is null or (starts_on is not null and ends_on>=starts_on))
);
create table pilot_private.academic_keys (
    university_id uuid not null,
    kind text not null,
    parent_key uuid not null,
    normalized text not null,
    entity_id uuid not null,
    primary key (university_id,kind,parent_key,normalized),
    foreign key (university_id,entity_id) references pilot_private.academic_entities(university_id,id)
);
create table pilot_private.academic_codes (
    university_id uuid not null,
    kind text not null,
    normalized text not null,
    entity_id uuid not null,
    primary key (university_id,kind,normalized),
    foreign key (university_id,entity_id) references pilot_private.academic_entities(university_id,id)
);
create table pilot_private.academic_profiles (
    university_id uuid not null,
    user_id uuid not null,
    primary_programme uuid not null,
    primary_intake uuid not null,
    confirmed_by uuid not null,
    confirmed_at timestamptz not null default clock_timestamp(),
    primary key (university_id,user_id),
    foreign key (university_id,user_id) references public.pilot_memberships(university_id,user_id) on delete cascade,
    foreign key (university_id,primary_intake,primary_programme)
        references pilot_private.academic_entities(university_id,id,parent_id)
);
create table pilot_private.academic_profile_additional (
    university_id uuid not null,
    user_id uuid not null,
    programme_id uuid not null,
    intake_id uuid not null,
    primary key (university_id,user_id,programme_id),
    foreign key (university_id,user_id) references pilot_private.academic_profiles(university_id,user_id) on delete cascade,
    foreign key (university_id,intake_id,programme_id)
        references pilot_private.academic_entities(university_id,id,parent_id)
);
create table pilot_private.academic_suggestions (
    university_id uuid not null,
    id uuid not null default gen_random_uuid(),
    source_id uuid not null,
    source_version integer not null,
    page integer check (page > 0),
    kind text not null check(kind in ('faculty','programme','intake')),
    name text not null,
    proposed_parent text,
    supporting_text text not null,
    fingerprint text not null,
    status text not null default 'pending' check(status in ('pending','approved','rejected')),
    proposed_edit jsonb,
    result_entity uuid,
    created_at timestamptz not null default clock_timestamp(),
    primary key(university_id,id),
    unique(university_id,source_id,source_version,fingerprint),
    foreign key(university_id,source_id,source_version)
        references public.pilot_source_versions(university_id,document_id,version),
    foreign key(university_id,result_entity) references pilot_private.academic_entities(university_id,id)
);
-- Presence of a scope row confirms the choice. An empty target list is an
-- explicit university-wide selection; migration-era versions have no row.
create table pilot_private.academic_draft_scopes (
    university_id uuid not null,
    draft_id uuid not null,
    targets uuid[] not null check(cardinality(targets)<=20),
    confirmed_by uuid not null,
    primary key(university_id,draft_id),
    foreign key(university_id,draft_id) references pilot_private.knowledge_drafts(university_id,id) on delete cascade
);
create table pilot_private.academic_source_scopes (
    university_id uuid not null,
    document_id uuid not null,
    version integer not null,
    targets uuid[] not null check(cardinality(targets)<=20),
    primary key(university_id,document_id,version),
    foreign key(university_id,document_id,version)
        references public.pilot_source_versions(university_id,document_id,version)
);

do $$
declare name text;
begin
    foreach name in array array['academic_entities','academic_keys','academic_codes','academic_profiles',
        'academic_profile_additional','academic_suggestions','academic_draft_scopes','academic_source_scopes'] loop
        execute format('alter table pilot_private.%I enable row level security',name);
        execute format('revoke all on pilot_private.%I from public,anon,authenticated,service_role',name);
    end loop;
end $$;

create function pilot_private.academic_normalize(value text)
returns text language sql immutable set search_path='' as $$
    select btrim(regexp_replace(lower(normalize(value,NFKC)),'[[:space:][:punct:]]+',' ','g'))
$$;
create function pilot_private.academic_entity_active(p_university uuid,p_entity uuid)
returns boolean language sql stable set search_path='' as $$
    select exists (select 1 from pilot_private.academic_entities e
        left join pilot_private.academic_entities parent on (parent.university_id,parent.id)=(e.university_id,e.parent_id)
        left join pilot_private.academic_entities faculty on (faculty.university_id,faculty.id)=(parent.university_id,parent.parent_id)
        where (e.university_id,e.id)=(p_university,p_entity) and e.status='active'
            and (parent.id is null or parent.status='active') and (faculty.id is null or faculty.status='active'))
$$;
create function pilot_private.academic_scope_valid(p_university uuid,p_targets uuid[])
returns boolean language sql stable set search_path='' as $$
    select p_targets is not null and cardinality(p_targets)<=20 and cardinality(p_targets)=(
        select count(distinct id) from unnest(p_targets) targets(id)
        where pilot_private.academic_entity_active(p_university,id)
    )
$$;

create function pilot_private.academic_action_lock(p_university uuid,p_permission text)
returns boolean language plpgsql set search_path='' as $$
begin
    if not pilot_private.knowledge_allowed(p_university,'academic_read')
        or not pilot_private.knowledge_allowed(p_university,p_permission)
        or not pilot_private.lock_chat_membership(p_university) then return false; end if;
    perform 1 from pilot_private.dashboard_access where university_id=p_university and user_id=auth.uid() for share;
    perform 1 from pilot_private.knowledge_permissions where university_id=p_university and user_id=auth.uid()
        order by permission for share;
    return pilot_private.knowledge_allowed(p_university,'academic_read')
        and pilot_private.knowledge_allowed(p_university,p_permission);
end $$;

-- Common write implementation for manual entries and approved suggestions.
create function pilot_private.academic_save(p_university uuid,p_id uuid,p_revision integer,p_fields jsonb)
returns jsonb language plpgsql set search_path='' as $$
declare
    old pilot_private.academic_entities; saved pilot_private.academic_entities; key_parent uuid;
    k text; n text; c text; st text; pid uuid; aa text[]; first_day date; last_day date; key_conflict boolean;
begin
    if coalesce(jsonb_typeof(p_fields),'')<>'object' then return jsonb_build_object('error','invalid_input'); end if;
    k:=p_fields->>'kind'; n:=btrim(p_fields->>'name'); c:=nullif(btrim(p_fields->>'code'),''); st:=p_fields->>'status';
    if coalesce(k,'') not in ('faculty','programme','intake')
        or coalesce(st,'') not in ('active','inactive','archived')
        or coalesce(length(n),0) not between 1 and 160 or pilot_private.academic_normalize(n)=''
        or coalesce(length(c),0)>40 or (c is not null and pilot_private.academic_normalize(c)='')
        or coalesce(jsonb_typeof(p_fields->'aliases'),'')<>'array' then
        return jsonb_build_object('error','invalid_input');
    end if;
    if jsonb_array_length(p_fields->'aliases')>16 then return jsonb_build_object('error','invalid_input'); end if;
    begin
        pid:=nullif(p_fields->>'parent_id','')::uuid; first_day:=nullif(p_fields->>'starts_on','')::date;
        last_day:=nullif(p_fields->>'ends_on','')::date;
    exception when invalid_text_representation or invalid_datetime_format or datetime_field_overflow then
        return jsonb_build_object('error','invalid_input');
    end;
    if (k='faculty')<>(pid is null) or (last_day is not null and (first_day is null or last_day<first_day))
        or (pid is not null and not exists (select 1 from pilot_private.academic_entities e where
             (e.university_id,e.id,e.kind)=(p_university,pid,case k when 'programme' then 'faculty' else 'programme' end))) then
        return jsonb_build_object('error','academic_relationship');
    end if;
    if exists(select 1 from jsonb_array_elements(p_fields->'aliases') x where jsonb_typeof(x)<>'string'
        or length(x#>>'{}') not between 1 and 160 or pilot_private.academic_normalize(x#>>'{}')='') then
        return jsonb_build_object('error','invalid_input');
    end if;
    select coalesce(array_agg(value),'{}') into aa from jsonb_array_elements_text(p_fields->'aliases') a(value);
    perform pg_advisory_xact_lock(hashtextextended(p_university::text,220105));
    if p_id is not null then
        select * into old from pilot_private.academic_entities where university_id=p_university and id=p_id for update;
        if not found then return jsonb_build_object('error','knowledge_unavailable'); end if;
        if old.revision is distinct from p_revision then return jsonb_build_object('error','knowledge_changed'); end if;
        if old.kind<>k or old.parent_id is distinct from pid then return jsonb_build_object('error','academic_relationship'); end if;
        if old.status='archived' and st<>'archived' then return jsonb_build_object('error','academic_relationship'); end if;
    end if;
    if (p_id is null or st='active') and pid is not null and not pilot_private.academic_entity_active(p_university,pid) then
        return jsonb_build_object('error','academic_relationship');
    end if;
    key_parent:=coalesce(pid,'00000000-0000-0000-0000-000000000000'::uuid);
    select exists(select 1 from pilot_private.academic_keys seen where
        (seen.university_id,seen.kind,seen.parent_key)=(p_university,k,key_parent)
        and seen.entity_id is distinct from p_id and seen.normalized in (
            select pilot_private.academic_normalize(value) from unnest(array_append(aa,n)) lookup(value)
        )) or exists(select 1 from pilot_private.academic_codes seen where seen.university_id=p_university
            and seen.kind=k and seen.normalized=pilot_private.academic_normalize(c) and seen.entity_id is distinct from p_id)
        into key_conflict;
    if key_conflict then return jsonb_build_object('error','academic_duplicate'); end if;
    if p_id is null then
        insert into pilot_private.academic_entities(university_id,kind,parent_id,name,code,aliases,status,starts_on,ends_on)
        values(p_university,k,pid,n,c,aa,st,first_day,last_day) returning * into saved;
    else
        update pilot_private.academic_entities set name=n,code=c,aliases=aa,status=st,starts_on=first_day,ends_on=last_day,
            revision=revision+1,updated_at=clock_timestamp() where university_id=p_university and id=p_id returning * into saved;
    end if;
    insert into pilot_private.academic_keys
        select distinct p_university,k,key_parent,pilot_private.academic_normalize(value),saved.id
        from unnest(array_append(aa,n)) lookup(value) on conflict do nothing;
    if c is not null then
        insert into pilot_private.academic_codes values(p_university,k,pilot_private.academic_normalize(c),saved.id)
            on conflict do nothing;
    end if;
    insert into pilot_private.knowledge_audit(university_id,document_id,action,actor_id,detail)
        values(p_university,saved.id,case when p_id is null then 'academic_create'
            when st is distinct from old.status then 'academic_lifecycle' else 'academic_edit' end,
            auth.uid(),jsonb_build_object('before',case when p_id is not null then to_jsonb(old) end,'after',to_jsonb(saved)));
    return jsonb_build_object('entry',to_jsonb(saved));
end $$;

create function public.pilot_academic_catalog(p_university uuid)
returns jsonb language plpgsql stable security definer set search_path='' as $$
begin
    if not pilot_private.knowledge_allowed(p_university,'academic_read') then return jsonb_build_object('error','forbidden'); end if;
    return jsonb_build_object(
        'can_manage',pilot_private.knowledge_allowed(p_university,'academic_manage'),
        'can_extract',pilot_private.knowledge_allowed(p_university,'academic_manage')
                      and pilot_private.knowledge_allowed(p_university,'knowledge_read'),
        'entries',(select coalesce(jsonb_agg(to_jsonb(e)||jsonb_build_object('selectable',
            pilot_private.academic_entity_active(p_university,e.id)) order by e.kind,e.name,e.id),'[]')
            from pilot_private.academic_entities e where e.university_id=p_university),
        'suggestions',(case when pilot_private.knowledge_allowed(p_university,'academic_manage') then
            (select coalesce(jsonb_agg(to_jsonb(s)-'fingerprint' order by s.created_at desc,s.id),'[]')
                from (select * from pilot_private.academic_suggestions
                    where university_id=p_university order by created_at desc,id limit 200) s)
            else '[]'::jsonb end)
    );
end $$;

create function public.pilot_academic_save(p_university uuid,p_id uuid,p_revision integer,p_fields jsonb)
returns jsonb language plpgsql security definer set search_path='' as $$
begin
    if not pilot_private.academic_action_lock(p_university,'academic_manage') then
        return jsonb_build_object('error','forbidden');
    end if;
    return pilot_private.academic_save(p_university,p_id,p_revision,p_fields);
end $$;

create function public.pilot_academic_extract(p_university uuid,p_document uuid,p_version integer,p_items jsonb,p_worker text)
returns jsonb language plpgsql security definer set search_path='' as $$
begin
    if not pilot_private.academic_action_lock(p_university,'academic_manage')
        or not pilot_private.knowledge_allowed(p_university,'knowledge_read')
        or not exists(select 1 from pilot_private.knowledge_upload_config where char_length(p_worker) between 24 and 128
            and worker_digest=sha256(convert_to(p_worker,'UTF8'))) then
        return jsonb_build_object('error','forbidden');
    end if;
    if not exists(select 1 from public.pilot_source_versions where
        (university_id,document_id,version)=(p_university,p_document,p_version)
        and published_at<=statement_timestamp()) then return jsonb_build_object('error','knowledge_unavailable'); end if;
    if coalesce(jsonb_typeof(p_items),'')<>'array' then return jsonb_build_object('error','invalid_input'); end if;
    if jsonb_array_length(p_items)>80 or octet_length(p_items::text)>160000 then
        return jsonb_build_object('error','invalid_input'); end if;
    insert into pilot_private.academic_suggestions(university_id,source_id,source_version,page,kind,name,proposed_parent,supporting_text,fingerprint)
        select p_university,p_document,p_version,(item->>'page')::integer,item->>'kind',item->>'name',
            item->>'proposed_parent',item->>'supporting_text',encode(sha256(convert_to(item::text,'UTF8')),'hex')
        from jsonb_array_elements(p_items) item on conflict do nothing;
    return jsonb_build_object('candidates',jsonb_array_length(p_items));
end $$;

create function public.pilot_academic_review_suggestion(p_university uuid,p_id uuid,p_action text,p_fields jsonb)
returns jsonb language plpgsql security definer set search_path='' as $$
declare s pilot_private.academic_suggestions; result jsonb; entity uuid;
begin
    if not pilot_private.academic_action_lock(p_university,'academic_manage') then
        return jsonb_build_object('error','forbidden');
    end if;
    if coalesce(p_action,'') not in ('approve','reject','edit') then return jsonb_build_object('error','invalid_input'); end if;
    perform pg_advisory_xact_lock(hashtextextended(p_university::text,220105));
    select * into s from pilot_private.academic_suggestions where university_id=p_university and id=p_id for update;
    if not found then return jsonb_build_object('error','knowledge_unavailable'); end if;
    if s.status<>'pending' then return jsonb_build_object('error','knowledge_changed'); end if;
    if p_action='edit' then
        if p_fields->>'kind' is distinct from s.kind or coalesce(char_length(p_fields->>'name'),0) not between 1 and 160
            or octet_length(p_fields::text)>20000 then return jsonb_build_object('error','invalid_input'); end if;
        update pilot_private.academic_suggestions set proposed_edit=p_fields where university_id=p_university and id=p_id;
        insert into pilot_private.knowledge_audit(university_id,document_id,version,action,actor_id,detail)
            values(p_university,s.source_id,s.source_version,'academic_suggestion_edit',auth.uid(),
                jsonb_build_object('suggestion_id',s.id,'before',s.proposed_edit,'after',p_fields));
        return jsonb_build_object('id',s.id,'entity_id',null);
    end if;
    if p_action='approve' then
        if p_fields->>'kind' is distinct from s.kind then return jsonb_build_object('error','academic_relationship'); end if;
        result:=pilot_private.academic_save(p_university,null,null,p_fields);
        if result?'error' then return result; end if;
        entity:=(result->'entry'->>'id')::uuid;
    end if;
    update pilot_private.academic_suggestions set status=case when entity is null then 'rejected' else 'approved' end,
        result_entity=entity where university_id=p_university and id=p_id;
    insert into pilot_private.knowledge_audit(university_id,document_id,version,action,actor_id,detail)
        values(p_university,s.source_id,s.source_version,'academic_suggestion_'||p_action,auth.uid(),
               jsonb_build_object('suggestion_id',s.id,'entity_id',entity,'page',s.page));
    return jsonb_build_object('id',s.id,'entity_id',entity);
end $$;

create function public.pilot_academic_confirm(p_university uuid,p_user uuid,p_primary uuid,p_intake uuid,p_additional jsonb)
returns jsonb language plpgsql security definer set search_path='' as $$
declare old_profile jsonb; old_additional jsonb; item jsonb; p uuid; i uuid; seen uuid[];
begin
    if not pilot_private.academic_action_lock(p_university,'academic_context') then return jsonb_build_object('error','forbidden'); end if;
    perform pg_advisory_xact_lock(hashtextextended(p_university::text,220105));
    perform 1 from public.pilot_memberships where university_id=p_university and user_id=p_user and role='student'
        and status='active' and (expires_at is null or expires_at>clock_timestamp()) for share;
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

create function pilot_private.academic_context_state(p_university uuid)
returns text language sql stable set search_path='' as $$
    select case when not exists(select 1 from pilot_private.academic_profiles where university_id=p_university and user_id=auth.uid())
        then 'missing' when exists(select 1 from pilot_private.academic_profile_additional where university_id=p_university and user_id=auth.uid())
        then 'ambiguous' else 'confirmed' end
$$;
create function public.pilot_academic_context(p_university uuid)
returns jsonb language plpgsql stable security definer set search_path='' as $$
declare current_state text;
begin
    if pilot_private.active_role(p_university) is null then return jsonb_build_object('error','forbidden'); end if;
    current_state:=pilot_private.academic_context_state(p_university);
    return jsonb_build_object('state',current_state,'selection_scope','conversation',
                              'selection_required',current_state<>'confirmed');
end $$;

create function pilot_private.academic_source_allowed(p_university uuid,p_document uuid,p_version integer)
returns boolean language sql stable set search_path='' as $$
    select not exists (
        select 1 from pilot_private.academic_source_scopes s
        where (s.university_id,s.document_id,s.version)=(p_university,p_document,p_version)
            and cardinality(s.targets)>0
    ) or exists (
        select 1 from pilot_private.academic_source_scopes s
        join pilot_private.academic_profiles p on p.university_id=s.university_id and p.user_id=auth.uid()
        join pilot_private.academic_entities e on (e.university_id,e.id)=(p.university_id,p.primary_programme)
        where (s.university_id,s.document_id,s.version)=(p_university,p_document,p_version)
          and pilot_private.academic_context_state(p_university)='confirmed'
          and s.targets && array[e.parent_id,p.primary_programme,p.primary_intake]
    )
$$;

create or replace function pilot_private.source_visible(p_university uuid,p_document uuid,p_version integer)
returns boolean language sql stable security definer set search_path='' as $$
    select pilot_private.active_role(p_university) is not null
        and pilot_private.knowledge_version_current(p_university,p_document,p_version,statement_timestamp())
        and pilot_private.academic_source_allowed(p_university,p_document,p_version)
$$;
create or replace function pilot_private.lock_chat_sources(p_university uuid,p_sources uuid[])
returns boolean language plpgsql set search_path='' as $$
declare at_time timestamptz;
begin
    perform pg_advisory_xact_lock_shared(hashtextextended(p_university::text,220105));
    at_time:=clock_timestamp();
    return (select count(*) from (
        select c.id from public.pilot_source_chunks c join public.pilot_source_versions v
        using(university_id,document_id,version)
        where c.university_id=p_university and c.id=any(p_sources)
            and pilot_private.knowledge_version_current(c.university_id,c.document_id,c.version,at_time)
            and pilot_private.academic_source_allowed(c.university_id,c.document_id,c.version)
        order by c.document_id,c.version,c.id for share of v,c
    ) visible)=cardinality(p_sources);
end $$;

create function public.pilot_academic_scope(p_university uuid,p_id uuid,p_version integer,p_revision integer,p_targets uuid[])
returns jsonb language plpgsql security definer set search_path='' as $$
declare d pilot_private.knowledge_drafts; ids uuid[]; previous uuid[];
begin
    if not pilot_private.knowledge_allowed(p_university,'knowledge_read') then return jsonb_build_object('error','forbidden'); end if;
    if p_version is not null then
        select targets into ids from pilot_private.academic_source_scopes
            where university_id=p_university and document_id=p_id and version=p_version;
    elsif p_targets is null then
        select targets into ids from pilot_private.academic_draft_scopes where university_id=p_university and draft_id=p_id;
    else
        if not pilot_private.knowledge_action_lock(p_university,'knowledge_write') then
            return jsonb_build_object('error','forbidden');
        end if;
        select * into d from pilot_private.knowledge_drafts where university_id=p_university and id=p_id for update;
        if not found then return jsonb_build_object('error','knowledge_unavailable'); end if;
        if d.status<>'draft' or d.revision is distinct from p_revision then return jsonb_build_object('error','knowledge_changed'); end if;
        perform pg_advisory_xact_lock(hashtextextended(p_university::text,220105));
        if not pilot_private.academic_scope_valid(p_university,p_targets) then
            return jsonb_build_object('error','academic_relationship');
        end if;
        select targets into previous from pilot_private.academic_draft_scopes where university_id=p_university and draft_id=p_id;
        select coalesce(array_agg(id order by id),'{}') into ids from unnest(p_targets) target(id);
        insert into pilot_private.academic_draft_scopes values(p_university,p_id,ids,auth.uid())
            on conflict(university_id,draft_id) do update set targets=excluded.targets,confirmed_by=excluded.confirmed_by;
        update pilot_private.knowledge_drafts set revision=revision+1,updated_by=auth.uid(),updated_at=clock_timestamp()
            where university_id=p_university and id=p_id;
        insert into pilot_private.knowledge_audit(university_id,document_id,draft_id,action,actor_id,detail)
            values(p_university,coalesce(d.source_id,d.id),d.id,'academic_scope_confirmed',auth.uid(),
                   jsonb_build_object('before',previous,'targets',ids));
    end if;
    return jsonb_build_object('confirmed',ids is not null,'legacy',p_version is not null and ids is null,
        'targets',coalesce(to_jsonb(ids),'[]'), 'labels',(select coalesce(jsonb_agg(jsonb_build_object(
            'id',id,'name',name,'kind',kind) order by kind,name),'[]') from pilot_private.academic_entities
            where university_id=p_university and id=any(ids)));
end $$;

-- Wrap the existing transaction so the immutable scope is inserted with the
-- version. Removing the old public grant prevents bypassing confirmation.
alter function public.pilot_knowledge_publish(uuid,uuid,integer,timestamptz,timestamptz,text,text,jsonb,text,text)
    set schema pilot_private;
revoke all on function pilot_private.pilot_knowledge_publish(uuid,uuid,integer,timestamptz,timestamptz,text,text,jsonb,text,text)
    from public,anon,authenticated,service_role;
create function public.pilot_knowledge_publish(p_university uuid,p_id uuid,p_revision integer,
    p_effective timestamptz,p_expires timestamptz,p_snapshot text,p_manifest text,p_conflicts jsonb,
    p_override text,p_worker text)
returns jsonb language plpgsql security definer set search_path='' as $$
declare result jsonb; ids uuid[];
begin
    if not pilot_private.knowledge_action_lock(p_university,'knowledge_publish') then
        return jsonb_build_object('error','forbidden');
    end if;
    perform 1 from pilot_private.knowledge_drafts where university_id=p_university and id=p_id for update;
    if not found then return jsonb_build_object('error','knowledge_unavailable'); end if;
    perform pg_advisory_xact_lock(hashtextextended(p_university::text,220105));
    select targets into ids from pilot_private.academic_draft_scopes where university_id=p_university and draft_id=p_id;
    if not pilot_private.academic_scope_valid(p_university,ids) then return jsonb_build_object('error','academic_scope_required'); end if;
    result:=pilot_private.pilot_knowledge_publish(p_university,p_id,p_revision,p_effective,p_expires,p_snapshot,
        p_manifest,p_conflicts,p_override,p_worker);
    if result?'version' then
        insert into pilot_private.academic_source_scopes values(p_university,(result->>'id')::uuid,(result->>'version')::integer,ids);
    end if;
    return result;
end $$;

-- Current source manifests are independently filtered at the RPC boundary.
create or replace function public.pilot_knowledge_material(p_university uuid)
returns jsonb language plpgsql stable security definer set search_path='' as $$
begin
    if pilot_private.active_role(p_university) is null then return jsonb_build_object('error','forbidden'); end if;
    return jsonb_build_object('versions',(select coalesce(jsonb_agg(jsonb_build_object(
        'id',k.document_id,'version',k.version,'manifest',k.manifest
    )),'[]') from pilot_private.knowledge_versions k where k.university_id=p_university
        and pilot_private.knowledge_version_current(k.university_id,k.document_id,k.version,statement_timestamp())
        and pilot_private.academic_source_allowed(k.university_id,k.document_id,k.version)));
end $$;

alter function public.pilot_knowledge_archive(uuid,uuid,integer[],uuid,boolean) set schema pilot_private;
revoke all on function pilot_private.pilot_knowledge_archive(uuid,uuid,integer[],uuid,boolean) from public,anon,authenticated,service_role;
create function public.pilot_knowledge_archive(p_university uuid,p_conversation uuid,p_turns integer[],p_source uuid,p_original boolean)
returns jsonb language plpgsql stable security definer set search_path='' as $$
declare result jsonb;
begin
    if pilot_private.active_role(p_university) is null then return jsonb_build_object('error','forbidden'); end if;
    if p_source is not null and not exists(select 1 from public.pilot_turn_citations x join public.pilot_source_chunks c
        on (c.university_id,c.id)=(x.university_id,x.source_id)
        where x.university_id=p_university and x.owner_id=auth.uid() and x.conversation_id=p_conversation
          and x.turn=any(p_turns) and x.source_id=p_source
          and pilot_private.academic_source_allowed(c.university_id,c.document_id,c.version)) then
        return jsonb_build_object('error','knowledge_unavailable');
    end if;
    result:=pilot_private.pilot_knowledge_archive(p_university,p_conversation,p_turns,p_source,p_original);
    if p_original is true or result?'error' then return result; end if;
    return jsonb_build_object('references',(select coalesce(jsonb_agg(entry order by ord),'[]')
        from jsonb_array_elements(result->'references') with ordinality items(entry,ord)
        where pilot_private.academic_source_allowed(p_university,(entry->>'document_id')::uuid,(entry->>'version')::integer)));
end $$;

-- Admin comparison receives scope IDs, including ancestors, for immutable source
-- versions so disjoint programmes/intakes can be excluded before text comparison.
create function public.pilot_academic_comparison(p_university uuid,p_draft uuid)
returns jsonb language plpgsql stable security definer set search_path='' as $$
begin
    if not pilot_private.knowledge_allowed(p_university,'knowledge_read') then return jsonb_build_object('error','forbidden'); end if;
    return jsonb_build_object(
        'draft',(select targets from pilot_private.academic_draft_scopes where university_id=p_university and draft_id=p_draft),
        'entities',(select coalesce(jsonb_object_agg(id,parent_id),'{}') from pilot_private.academic_entities where university_id=p_university),
        'published',(select coalesce(jsonb_agg(jsonb_build_object('id',document_id,'version',version,'targets',targets)),'[]')
            from pilot_private.academic_source_scopes where university_id=p_university)
    );
end $$;

alter table public.pilot_turns drop constraint pilot_turns_status_check;
alter table public.pilot_turns add check(status in ('answered','missing_evidence','source_conflict','unverified','academic_context_required'));

create or replace function pilot_private.analytics_outcomes(p_university uuid,p_from date,p_to date)
returns table (id uuid,admitted_at timestamptz,day date,outcome text,record_visible boolean)
language sql stable set search_path='' as $$
    select r.id,r.admitted_at,r.usage_day,
        case
            when r.answer_credit then 'answered'
            when r.state='completed' and t.status='missing_evidence' then
                case when r.no_eligible_knowledge then 'missing_knowledge' else 'insufficient_evidence' end
            when r.state='completed' and t.status='source_conflict' then 'source_conflict'
            when r.state='completed' and t.status='unverified' then 'verification_failed'
            when r.state='completed' and t.status='academic_context_required' then 'academic_context_required'
            when r.state='completed' then 'outcome_unavailable'
            when r.failure in ('provider_timeout','provider_unavailable','provider_output',
                'provider_input_limit','provider_configuration','required_review_unavailable') then 'technical_failure'
            when r.state='expired' or r.failure='reservation_expired'
                or (r.state in ('queued','active') and r.expires_at<=statement_timestamp()) then 'expired'
            when r.state='failed' then 'other_failure'
            else 'in_progress'
        end,
        r.owner_id is not null and (r.state<>'completed' or t.turn is not null)
    from pilot_private.inference_requests r
    left join public.pilot_turns t on (t.university_id,t.owner_id,t.conversation_id,t.turn)
        = (r.university_id,r.owner_id,r.result_conversation,r.result_turn)
    where r.university_id=p_university and r.usage_day between p_from and p_to
$$;

revoke all on function pilot_private.academic_normalize(text),pilot_private.academic_entity_active(uuid,uuid),
    pilot_private.academic_scope_valid(uuid,uuid[]),pilot_private.academic_action_lock(uuid,text),
    pilot_private.academic_save(uuid,uuid,integer,jsonb),
    pilot_private.academic_context_state(uuid),pilot_private.academic_source_allowed(uuid,uuid,integer)
    from public,anon,authenticated,service_role;
revoke all on function public.pilot_academic_catalog(uuid),public.pilot_academic_save(uuid,uuid,integer,jsonb),
    public.pilot_academic_extract(uuid,uuid,integer,jsonb,text),public.pilot_academic_review_suggestion(uuid,uuid,text,jsonb),
    public.pilot_academic_confirm(uuid,uuid,uuid,uuid,jsonb),public.pilot_academic_context(uuid),
    public.pilot_academic_scope(uuid,uuid,integer,integer,uuid[]),public.pilot_academic_comparison(uuid,uuid),
    public.pilot_knowledge_publish(uuid,uuid,integer,timestamptz,timestamptz,text,text,jsonb,text,text),
    public.pilot_knowledge_material(uuid),public.pilot_knowledge_archive(uuid,uuid,integer[],uuid,boolean)
    from public,anon,authenticated,service_role;
grant execute on function public.pilot_academic_catalog(uuid),public.pilot_academic_save(uuid,uuid,integer,jsonb),
    public.pilot_academic_extract(uuid,uuid,integer,jsonb,text),public.pilot_academic_review_suggestion(uuid,uuid,text,jsonb),
    public.pilot_academic_confirm(uuid,uuid,uuid,uuid,jsonb),public.pilot_academic_context(uuid),
    public.pilot_academic_scope(uuid,uuid,integer,integer,uuid[]),public.pilot_academic_comparison(uuid,uuid),
    public.pilot_knowledge_publish(uuid,uuid,integer,timestamptz,timestamptz,text,text,jsonb,text,text),
    public.pilot_knowledge_material(uuid),public.pilot_knowledge_archive(uuid,uuid,integer[],uuid,boolean)
    to authenticated;
commit;
