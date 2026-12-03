begin;

-- This collection is empty in a new or upgraded database. Only a separately
-- provisioned regression fixture can opt its synthetic tenant into old content.
create table pilot_private.legacy_preview_tenants (
    university_id uuid primary key references public.pilot_universities on delete cascade
);
create table pilot_private.publication_origins (
    university_id uuid not null references public.pilot_universities on delete cascade,
    source_id uuid not null,
    kind text not null check (kind in ('knowledge','announcement')),
    primary key (university_id,source_id,kind)
);
alter table pilot_private.legacy_preview_tenants enable row level security;
alter table pilot_private.publication_origins enable row level security;
revoke all on pilot_private.legacy_preview_tenants, pilot_private.publication_origins from public,anon,authenticated,service_role;

-- No backfill. A revision or clone of an old publication does not confer a
-- new origin. A genuinely fresh upload starts its own document lineage.
create function pilot_private.record_publication_origin()
returns trigger language plpgsql set search_path='' as $$
begin
    if auth.uid() is null then return new; end if;
    if tg_argv[0]='knowledge' then
        if new.source_id is not null then return new; end if;
    else
        if exists(select 1 from public.pilot_events e where
            (e.university_id,e.id)=(new.university_id,new.id))
            or exists(select 1 from public.pilot_source_versions v where
            (v.university_id,v.document_id)=(new.university_id,new.id)) then return new; end if;
    end if;
    insert into pilot_private.publication_origins values(new.university_id,new.id,tg_argv[0])
        on conflict do nothing;
    return new;
end $$;
create trigger knowledge_new_origin after insert on pilot_private.knowledge_drafts
    for each row execute function pilot_private.record_publication_origin('knowledge');
create trigger announcement_new_origin after insert on pilot_private.announcement_drafts
    for each row execute function pilot_private.record_publication_origin('announcement');

create function pilot_private.publication_admitted(u uuid,d uuid,v integer)
returns boolean language sql stable security definer set search_path='' as $$
    select exists(select from pilot_private.legacy_preview_tenants where university_id=u)
        or exists(select from pilot_private.publication_origins o
            where (o.university_id,o.source_id)=(u,d) and (
              (o.kind='knowledge' and exists(select from pilot_private.knowledge_versions k
                         where (k.university_id,k.document_id,k.version)=(u,d,v)))
              or (o.kind='announcement' and exists(select from pilot_private.announcement_versions a
                         where (a.university_id,a.document_id,a.version)=(u,d,v)))
            ))
$$;

alter table pilot_private.academic_draft_scopes add column student_audience text not null default 'all'
    check (student_audience in ('all','local','international'));
-- Use the immutable published draft to resolve version-specific audience.
-- Announcement scope continues to use the existing academic entity rules.
create table pilot_private.student_eligibility (
    university_id uuid not null, user_id uuid not null,
    audience text not null check (audience in ('local','international')),
    primary key(university_id,user_id),
    foreign key(university_id,user_id) references public.pilot_memberships on delete cascade
);
alter table pilot_private.student_eligibility enable row level security;
revoke all on pilot_private.student_eligibility from public,anon,authenticated,service_role;
create function pilot_private.source_audience(u uuid,d uuid,v integer)
returns text language sql stable set search_path='' as $$
    select coalesce((select s.student_audience from pilot_private.knowledge_versions k
        join pilot_private.academic_draft_scopes s using(university_id,draft_id)
        where (k.university_id,k.document_id,k.version)=(u,d,v)), 'all')
$$;

alter function pilot_private.academic_source_allowed(uuid,uuid,integer) rename to academic_entities_allowed;
create function pilot_private.academic_source_allowed(p_university uuid,p_document uuid,p_version integer)
returns boolean language sql stable set search_path='' as $$
    select pilot_private.publication_admitted(p_university,p_document,p_version)
        and pilot_private.academic_entities_allowed(p_university,p_document,p_version)
        and exists(select from pilot_private.source_audience(p_university,p_document,p_version) a
        where a='all' or exists(select from pilot_private.student_eligibility e where
            (e.university_id,e.user_id,e.audience)=(p_university,auth.uid(),a)))
$$;

create or replace function public.pilot_academic_context(p_university uuid)
returns jsonb language plpgsql stable security definer set search_path='' as $$
declare current_state text;
begin
    if pilot_private.active_role(p_university) is null then return jsonb_build_object('error','forbidden'); end if;
    current_state:=pilot_private.academic_context_state(p_university);
    return jsonb_build_object('state',current_state,'selection_scope','conversation',
        'selection_required',current_state<>'confirmed',
        'student_audience',coalesce((select audience from pilot_private.student_eligibility
            where university_id=p_university and user_id=auth.uid()),'unknown'),
        'knowledge_origin',case when exists(select from pilot_private.legacy_preview_tenants
            where university_id=p_university) then 'legacy_preview' else 'owner_publications' end);
end $$;

create function public.pilot_student_eligibility(p_university uuid,p_user uuid,p_audience text)
returns jsonb language plpgsql security definer set search_path='' as $$
declare prior text;
begin
    if not pilot_private.student_admin_lock(p_university,'student_academic') then
        return jsonb_build_object('error','forbidden'); end if;
    perform pg_advisory_xact_lock(hashtextextended(p_university::text,220105));
    perform 1 from public.pilot_memberships where university_id=p_university and user_id=p_user and role='student'
        and status in ('active','suspended') and activated_at is not null
        and (expires_at is null or expires_at>clock_timestamp()) for update;
    if not found then return jsonb_build_object('error','knowledge_unavailable'); end if;
    select audience into prior from pilot_private.student_eligibility where (university_id,user_id)=(p_university,p_user);
    if p_audience is null then return jsonb_build_object('audience',coalesce(prior,'unknown')); end if;
    if p_audience not in ('local','international','unknown') then return jsonb_build_object('error','invalid_input'); end if;
    if coalesce(prior,'unknown')=p_audience then return jsonb_build_object('audience',p_audience); end if;
    if p_audience='unknown' then
        delete from pilot_private.student_eligibility where (university_id,user_id)=(p_university,p_user);
    else
        insert into pilot_private.student_eligibility values(p_university,p_user,p_audience)
            on conflict(university_id,user_id) do update set audience=excluded.audience;
    end if;
    perform pilot_private.student_audit(p_university,p_user,'student_eligibility_changed',
        jsonb_build_object('before',coalesce(prior,'unknown'),'after',p_audience));
    return jsonb_build_object('audience',p_audience);
end $$;

create function public.pilot_knowledge_audience_scope(p_university uuid,p_id uuid,p_version integer,p_revision integer,
    p_targets uuid[],p_audience text)
returns jsonb language plpgsql security definer set search_path='' as $$
declare result jsonb; category text;
begin
    if p_audience is not null and (p_audience not in ('all','local','international')
        or p_version is not null or p_targets is null) then return jsonb_build_object('error','invalid_input'); end if;
    result:=public.pilot_academic_scope(p_university,p_id,p_version,p_revision,p_targets);
    if result?'error' then return result; end if;
    if p_audience is not null then
        update pilot_private.academic_draft_scopes set student_audience=p_audience
            where (university_id,draft_id)=(p_university,p_id) and student_audience<>p_audience;
        if found then insert into pilot_private.knowledge_audit(university_id,document_id,draft_id,action,actor_id,detail)
            values(p_university,p_id,p_id,'student_audience_confirmed',auth.uid(),jsonb_build_object('audience',p_audience)); end if;
    end if;
    if p_version is null then select student_audience into category from pilot_private.academic_draft_scopes
        where (university_id,draft_id)=(p_university,p_id);
    else category:=pilot_private.source_audience(p_university,p_id,p_version); end if;
    return result||jsonb_build_object('student_audience',coalesce(category,'all'));
end $$;
revoke all on function pilot_private.record_publication_origin(),pilot_private.publication_admitted(uuid,uuid,integer),
    pilot_private.source_audience(uuid,uuid,integer),pilot_private.academic_source_allowed(uuid,uuid,integer),
    public.pilot_student_eligibility(uuid,uuid,text),public.pilot_knowledge_audience_scope(uuid,uuid,integer,integer,uuid[],text)
    from public,anon,authenticated,service_role;
grant execute on function public.pilot_student_eligibility(uuid,uuid,text),
    public.pilot_knowledge_audience_scope(uuid,uuid,integer,integer,uuid[],text) to authenticated;

create or replace function pilot_private.knowledge_corpus(p_university uuid,p_at timestamptz)
returns jsonb language sql stable set search_path='' as $$
    select coalesce(jsonb_agg(jsonb_build_object('id',v.document_id,'version',v.version,
        'digest',v.bundle_sha256,'effective_at',v.effective_at,'expires_at',v.expires_at,
        'manifest',coalesce(k.manifest,a.manifest),'event_title',e.title,'event_quote',e.quote,'event_source',e.source_id
    ) order by v.document_id,v.version),'[]')
    from public.pilot_source_versions v
    left join pilot_private.knowledge_versions k using(university_id,document_id,version)
    left join pilot_private.announcement_versions a using(university_id,document_id,version)
    left join public.pilot_events e on (e.university_id,e.id,v.version)=(v.university_id,v.document_id,1)
    where pilot_private.publication_admitted(p_university,v.document_id,v.version)
      and v.university_id=p_university and (pilot_private.knowledge_version_current(
        v.university_id,v.document_id,v.version,p_at
    ) or (v.withdrawn_at is null and v.effective_at>p_at))
$$;

create or replace function public.pilot_academic_comparison(p_university uuid,p_draft uuid)
returns jsonb language plpgsql stable security definer set search_path='' as $$
begin
    if not pilot_private.knowledge_allowed(p_university,'knowledge_read') then return jsonb_build_object('error','forbidden'); end if;
    return jsonb_build_object(
        'draft',(select targets from pilot_private.academic_draft_scopes where university_id=p_university and draft_id=p_draft),
        'student_audience',coalesce((select student_audience from pilot_private.academic_draft_scopes where university_id=p_university and draft_id=p_draft),'all'),
        'entities',(select coalesce(jsonb_object_agg(id,parent_id),'{}') from pilot_private.academic_entities where university_id=p_university),
        'published',(select coalesce(jsonb_agg(jsonb_build_object('id',document_id,'version',version,'targets',targets,
            'student_audience',pilot_private.source_audience(university_id,document_id,version))),'[]')
            from pilot_private.academic_source_scopes where university_id=p_university)
    );
end $$;

create or replace function public.pilot_knowledge_catalog(p_university uuid)
returns jsonb language plpgsql stable security definer set search_path='' as $$
declare result jsonb;
begin
    result:=pilot_private.pilot_knowledge_catalog(p_university);
    if result?'error' then return result; end if;
    result:=result||jsonb_build_object('legacy_preview',exists(select from pilot_private.legacy_preview_tenants where university_id=p_university));
    return jsonb_set(result,'{registered}',(select coalesce(jsonb_agg(entry order by ord),'[]')
        from jsonb_array_elements(result->'registered') with ordinality rows(entry,ord)
        where pilot_private.publication_admitted(p_university,(entry->>'id')::uuid,(entry->>'version')::integer)
          and not exists(select 1 from pilot_private.announcement_versions a
           where (a.university_id,a.document_id,a.version)=(p_university,(entry->>'id')::uuid,(entry->>'version')::integer))));
end $$;

commit;
