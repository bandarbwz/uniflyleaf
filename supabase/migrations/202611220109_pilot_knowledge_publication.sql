begin;

alter table pilot_private.knowledge_permissions drop constraint knowledge_permissions_permission_check;
alter table pilot_private.knowledge_permissions add check (permission in (
    'knowledge_read','knowledge_write','knowledge_submit','knowledge_review','knowledge_publish',
    'knowledge_withdraw','knowledge_override','knowledge_download'));
alter table pilot_private.knowledge_drafts drop constraint knowledge_drafts_status_check;
alter table pilot_private.knowledge_drafts add check (status in ('draft','in_review','approved','published'));
alter table pilot_private.knowledge_drafts add column source_id uuid;
create unique index pilot_knowledge_one_working_version on pilot_private.knowledge_drafts(university_id, source_id)
    where source_id is not null and status <> 'published';

alter table public.pilot_source_versions add column effective_at timestamptz,
    add column expires_at timestamptz,
    add check (expires_at is null or (effective_at is not null and expires_at > effective_at));
drop index public.pilot_one_current_document;
create unique index pilot_one_current_document on public.pilot_source_versions(university_id, document_id)
    where withdrawn_at is null and effective_at is null;

create table pilot_private.knowledge_versions (
    university_id uuid not null,
    document_id uuid not null,
    version integer not null,
    draft_id uuid not null,
    manifest text not null check (octet_length(manifest) between 1 and 3200000),
    primary key (university_id,document_id,version),
    unique (university_id,draft_id),
    foreign key (university_id,document_id,version)
        references public.pilot_source_versions(university_id,document_id,version),
    foreign key (university_id,draft_id) references pilot_private.knowledge_drafts(university_id,id)
);
create table pilot_private.knowledge_downloads (
    university_id uuid not null references public.pilot_universities(id),
    document_id uuid not null,
    allow_download boolean not null default false,
    primary key (university_id,document_id)
);
create table pilot_private.knowledge_audit (
    id bigint generated always as identity primary key,
    university_id uuid not null references public.pilot_universities(id),
    document_id uuid not null,
    draft_id uuid,
    version integer,
    action text not null,
    actor_id uuid not null,
    occurred_at timestamptz not null default clock_timestamp(),
    detail jsonb not null default '{}'
);
create index pilot_knowledge_audit_source on pilot_private.knowledge_audit(university_id,document_id,id desc);

alter table pilot_private.knowledge_versions enable row level security;
alter table pilot_private.knowledge_downloads enable row level security;
alter table pilot_private.knowledge_audit enable row level security;
revoke all on pilot_private.knowledge_versions,pilot_private.knowledge_downloads,pilot_private.knowledge_audit
    from public,anon,authenticated,service_role;

-- A cancelled schedule does not retire its predecessor. A replacement that
-- reached its effective boundary retires the predecessor permanently.
create function pilot_private.knowledge_version_current(
    p_university uuid,p_document uuid,p_version integer,p_at timestamptz
) returns boolean language sql stable security definer set search_path='' as $$
    select exists (
        select 1 from public.pilot_source_versions v
        where (v.university_id,v.document_id,v.version)=(p_university,p_document,p_version)
          and v.withdrawn_at is null and v.published_at <= p_at
          and (v.effective_at is null or (
              v.effective_at <= p_at and (v.expires_at is null or p_at < v.expires_at)
              and not exists (
                  select 1 from public.pilot_source_versions later
                  where later.university_id=v.university_id and later.document_id=v.document_id
                    and later.version>v.version and greatest(later.published_at,later.effective_at)<=p_at
                    and later.effective_at is not null
                    and (later.withdrawn_at is null or later.withdrawn_at>=greatest(later.published_at,later.effective_at))
              )
          ))
    )
$$;
create function pilot_private.source_visible(p_university uuid,p_document uuid,p_version integer)
returns boolean language sql stable security definer set search_path='' as $$
    select pilot_private.active_role(p_university) is not null
        and pilot_private.knowledge_version_current(p_university,p_document,p_version,statement_timestamp())
$$;
alter policy pilot_published_versions on public.pilot_source_versions using (
    pilot_private.source_visible(university_id,document_id,version)
);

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
        order by c.document_id,c.version,c.id for share of v,c
    ) visible)=cardinality(p_sources);
end $$;

create function pilot_private.knowledge_action_lock(p_university uuid,p_permission text)
returns boolean language plpgsql set search_path='' as $$
begin
    if not pilot_private.knowledge_allowed(p_university,'knowledge_read')
        or not pilot_private.knowledge_allowed(p_university,p_permission)
        or not pilot_private.lock_chat_membership(p_university) then return false; end if;
    perform 1 from pilot_private.dashboard_access
        where university_id=p_university and user_id=auth.uid() for share;
    perform 1 from pilot_private.knowledge_permissions
        where university_id=p_university and user_id=auth.uid() order by permission for share;
    return pilot_private.knowledge_allowed(p_university,'knowledge_read')
        and pilot_private.knowledge_allowed(p_university,p_permission);
end $$;

create function pilot_private.knowledge_corpus(p_university uuid,p_at timestamptz)
returns jsonb language sql stable set search_path='' as $$
    select coalesce(jsonb_agg(jsonb_build_object('id',v.document_id,'version',v.version,
        'digest',v.bundle_sha256,'effective_at',v.effective_at,'expires_at',v.expires_at,
        'manifest',k.manifest,'event_title',e.title,'event_quote',e.quote,'event_source',e.source_id
    ) order by v.document_id,v.version),'[]')
    from public.pilot_source_versions v
    left join pilot_private.knowledge_versions k using(university_id,document_id,version)
    left join public.pilot_events e on (e.university_id,e.id)=(v.university_id,v.document_id)
    where v.university_id=p_university and (pilot_private.knowledge_version_current(
        v.university_id,v.document_id,v.version,p_at
    ) or (v.withdrawn_at is null and v.effective_at>p_at))
$$;

create function public.pilot_knowledge_workflow(p_university uuid,p_id uuid)
returns jsonb language plpgsql stable security definer set search_path='' as $$
declare d pilot_private.knowledge_drafts; corpus jsonb;
begin
    if not pilot_private.knowledge_allowed(p_university,'knowledge_read') then
        return jsonb_build_object('error','forbidden');
    end if;
    if p_id is null then
        return jsonb_build_object('versions',(select coalesce(jsonb_agg(jsonb_build_object(
            'id',v.document_id,'version',v.version,'title',k.manifest::jsonb->>'title',
            'kind',k.manifest::jsonb->>'kind','created_at',draft.created_at,
            'updated_at',coalesce(v.withdrawn_at,v.published_at),'published_at',v.published_at,
            'effective_at',v.effective_at,'expires_at',v.expires_at,'withdrawn_at',v.withdrawn_at,
            'active',pilot_private.knowledge_version_current(v.university_id,v.document_id,v.version,statement_timestamp()),
            'allow_download',coalesce(a.allow_download,false)
        ) order by v.document_id,v.version desc),'[]')
            from pilot_private.knowledge_versions k join public.pilot_source_versions v using(university_id,document_id,version)
            join pilot_private.knowledge_drafts draft on (draft.university_id,draft.id)=(k.university_id,k.draft_id)
            left join pilot_private.knowledge_downloads a
                on (a.university_id,a.document_id)=(k.university_id,k.document_id)
            where k.university_id=p_university),
            'permissions',(select jsonb_object_agg(permission,pilot_private.knowledge_allowed(p_university,permission))
                from unnest(array['knowledge_write','knowledge_submit','knowledge_review','knowledge_publish',
                                  'knowledge_withdraw','knowledge_override','knowledge_download']) permissions(permission)));
    end if;
    select * into d from pilot_private.knowledge_drafts where university_id=p_university and id=p_id;
    if not found then return jsonb_build_object('error','knowledge_unavailable'); end if;
    corpus:=pilot_private.knowledge_corpus(p_university,statement_timestamp());
    return jsonb_build_object('id',d.id,'source_id',coalesce(d.source_id,d.id),'kind',d.kind,'title',d.title,
        'revision',d.revision,'status',d.status,'body',d.body,
        'file',(select jsonb_build_object('pages',pages,'extraction',extraction)
            from pilot_private.knowledge_draft_files where university_id=p_university and draft_id=p_id),
        'corpus',corpus,'snapshot',encode(sha256(convert_to(corpus::text,'UTF8')),'hex'),
        'review_history',(select coalesce(jsonb_agg(jsonb_build_object('action',action,'at',occurred_at,
            'actor',actor_id,'detail',detail) order by id),'[]') from pilot_private.knowledge_audit
            where university_id=p_university and draft_id=p_id));
end $$;

create function public.pilot_knowledge_transition(p_university uuid,p_id uuid,p_revision integer,
    p_action text,p_reason text)
returns jsonb language plpgsql security definer set search_path='' as $$
declare
    permission text; next_state text; expected_state text; d pilot_private.knowledge_drafts;
begin
    case p_action
        when 'submit' then permission:='knowledge_submit'; expected_state:='draft'; next_state:='in_review';
        when 'approve' then permission:='knowledge_review'; expected_state:='in_review'; next_state:='approved';
        when 'return' then permission:='knowledge_review'; next_state:='draft';
        else return jsonb_build_object('error','invalid_input');
    end case;
    if not pilot_private.knowledge_action_lock(p_university,permission) then
        return jsonb_build_object('error','forbidden');
    end if;
    select * into d from pilot_private.knowledge_drafts where university_id=p_university and id=p_id for update;
    if not found then return jsonb_build_object('error','knowledge_unavailable'); end if;
    if d.revision is distinct from p_revision or (p_action='return' and d.status not in ('in_review','approved'))
        or (expected_state is not null and d.status<>expected_state) then
        return jsonb_build_object('error','knowledge_changed');
    end if;
    if (p_action='return' and coalesce(length(btrim(p_reason)),0)=0) or coalesce(length(p_reason),0)>1000 then
        return jsonb_build_object('error','invalid_input');
    end if;
    if p_action='approve' and (d.kind='image' or (d.kind='pdf' and not exists (
        select 1 from pilot_private.knowledge_draft_files
        where university_id=p_university and draft_id=p_id and extraction='extracted'
    ))) then return jsonb_build_object('error','knowledge_ocr_pending'); end if;
    if p_action='approve' and d.kind='instruction' and length(btrim(d.body))=0 then
        return jsonb_build_object('error','invalid_input');
    end if;
    update pilot_private.knowledge_drafts set status=next_state,revision=revision+1,updated_at=clock_timestamp()
        where university_id=p_university and id=p_id;
    insert into pilot_private.knowledge_audit(university_id,document_id,draft_id,action,actor_id,detail)
        values(p_university,coalesce(d.source_id,d.id),d.id,p_action,auth.uid(),jsonb_build_object('reason',p_reason));
    return jsonb_build_object('id',p_id,'status',next_state,'revision',d.revision+1);
end $$;

create function public.pilot_knowledge_publish(p_university uuid,p_id uuid,p_revision integer,
    p_effective timestamptz,p_expires timestamptz,p_snapshot text,p_manifest text,p_conflicts jsonb,
    p_override text,p_worker text)
returns jsonb language plpgsql security definer set search_path='' as $$
declare
    d pilot_private.knowledge_drafts; prior public.pilot_source_versions; doc uuid; new_version integer;
    now_at timestamptz; starts timestamptz; parts jsonb; f pilot_private.knowledge_draft_files; msg jsonb;
begin
    if not pilot_private.knowledge_action_lock(p_university,'knowledge_publish') or not exists (
        select 1 from pilot_private.knowledge_upload_config where
        char_length(p_worker) between 24 and 128 and worker_digest=sha256(convert_to(p_worker,'UTF8'))
    ) then return jsonb_build_object('error','forbidden'); end if;
    if coalesce(jsonb_typeof(p_conflicts),'')<>'array' or octet_length(p_conflicts::text)>750000 then
        return jsonb_build_object('error','invalid_input');
    end if;
    if jsonb_array_length(p_conflicts)>0 then
        if coalesce(length(btrim(p_override)),0) not between 1 and 1000 then
            return jsonb_build_object('error','knowledge_conflict');
        end if;
        if not pilot_private.knowledge_action_lock(p_university,'knowledge_override') then
            return jsonb_build_object('error','forbidden');
        end if;
    end if;
    select * into d from pilot_private.knowledge_drafts where university_id=p_university and id=p_id for update;
    if not found then return jsonb_build_object('error','knowledge_unavailable'); end if;
    if d.status<>'approved' or d.revision is distinct from p_revision then
        return jsonb_build_object('error','knowledge_changed');
    end if;
    select * into f from pilot_private.knowledge_draft_files where university_id=p_university and draft_id=p_id;
    if d.kind='image' or (d.kind='pdf' and f.extraction is distinct from 'extracted') then
        return jsonb_build_object('error','knowledge_ocr_pending');
    end if;
    if coalesce(octet_length(p_manifest),0) not between 1 and 3200000 then
        return jsonb_build_object('error','invalid_input');
    end if;
    msg:=p_manifest::jsonb;
    parts:=msg->'chunks';
    if coalesce(jsonb_typeof(parts),'')<>'array' or jsonb_array_length(parts) not between 1 and 350
        or msg->>'title' is distinct from d.title or msg->>'kind' is distinct from d.kind then
        return jsonb_build_object('error','invalid_input');
    end if;
    perform pg_advisory_xact_lock(hashtextextended(p_university::text,220105));
    now_at:=clock_timestamp();
    if encode(sha256(convert_to(pilot_private.knowledge_corpus(p_university,now_at)::text,'UTF8')),'hex')
        is distinct from p_snapshot then return jsonb_build_object('error','knowledge_changed'); end if;
    starts:=greatest(coalesce(p_effective,now_at),now_at);
    if (p_effective is not null and not isfinite(p_effective))
        or (p_expires is not null and (not isfinite(p_expires) or p_expires<=starts)) then
        return jsonb_build_object('error','knowledge_schedule');
    end if;
    doc:=coalesce(d.source_id,d.id);
    select * into prior from public.pilot_source_versions v where v.university_id=p_university
        and v.document_id=doc order by v.version desc limit 1;
    new_version:=coalesce(prior.version,0)+1;
    if exists(select 1 from public.pilot_source_versions v where v.university_id=p_university
        and v.document_id=doc and v.withdrawn_at is null and v.effective_at>now_at)
        or exists(select 1 from public.pilot_source_versions v where v.university_id=p_university
            and v.document_id=doc and v.expires_at<starts
            and pilot_private.knowledge_version_current(p_university,doc,v.version,now_at)) then
        return jsonb_build_object('error','knowledge_schedule');
    end if;
    insert into public.pilot_source_versions(university_id,document_id,version,bundle_sha256,published_at,effective_at,expires_at)
        values(p_university,doc,new_version,encode(sha256(convert_to(p_manifest,'UTF8')),'hex'),now_at,starts,p_expires);
    insert into public.pilot_source_chunks(university_id,document_id,version,id,pdf_page)
        select p_university,doc,new_version,(part->>'id')::uuid,(part->>'page')::integer
        from jsonb_array_elements(parts) part;
    insert into pilot_private.knowledge_versions values(p_university,doc,new_version,d.id,p_manifest);
    insert into pilot_private.knowledge_downloads(university_id,document_id)
        values(p_university,doc) on conflict do nothing;
    update pilot_private.knowledge_drafts set status='published',source_id=doc,revision=revision+1,updated_at=now_at
        where university_id=p_university and id=d.id;
    insert into pilot_private.knowledge_audit(university_id,document_id,draft_id,version,action,actor_id,detail)
        values(p_university,doc,d.id,new_version,case when new_version=1 then 'publish' else 'replace' end,
               auth.uid(),jsonb_build_object('effective_at',starts,'expires_at',p_expires));
    if jsonb_array_length(p_conflicts)>0 then
        insert into pilot_private.knowledge_audit(university_id,document_id,draft_id,version,action,actor_id,detail)
            values(p_university,doc,d.id,new_version,'conflict_override',auth.uid(),
                jsonb_build_object('reason',p_override,'conflicts',p_conflicts));
    elsif p_override is not null and length(btrim(p_override)) between 1 and 1000 then
        insert into pilot_private.knowledge_audit(university_id,document_id,draft_id,version,action,actor_id,detail)
            values(p_university,doc,d.id,new_version,'conflict_resolution',auth.uid(),jsonb_build_object('reason',p_override));
    end if;
    return jsonb_build_object('id',doc,'version',new_version,'status','published');
end $$;

create function public.pilot_knowledge_version_action(p_university uuid,p_document uuid,p_version integer,
    p_action text,p_allow boolean,p_reason text)
returns jsonb language plpgsql security definer set search_path='' as $$
declare
    k pilot_private.knowledge_versions; v public.pilot_source_versions; new_id uuid; permission text;
begin
    permission:=case p_action when 'withdraw' then 'knowledge_withdraw' when 'clone' then 'knowledge_write'
        when 'download' then 'knowledge_download' end;
    if permission is null then return jsonb_build_object('error','invalid_input'); end if;
    if not pilot_private.knowledge_action_lock(p_university,permission) then
        return jsonb_build_object('error','forbidden');
    end if;
    perform pg_advisory_xact_lock(hashtextextended(p_university::text,220105));
    select * into k from pilot_private.knowledge_versions
        where (university_id,document_id,version)=(p_university,p_document,p_version);
    if not found then return jsonb_build_object('error','knowledge_unavailable'); end if;
    if p_action='clone' then
        select id into new_id from pilot_private.knowledge_drafts
            where university_id=p_university and source_id=p_document and status<>'published';
        if found then return jsonb_build_object('id',new_id); end if;
        insert into pilot_private.knowledge_drafts(university_id,kind,title,body,source_id)
            select university_id,kind,title,body,p_document from pilot_private.knowledge_drafts
            where university_id=p_university and id=k.draft_id returning id into new_id;
        insert into pilot_private.knowledge_draft_files(university_id,draft_id,mime,original,extraction,pages)
            select university_id,new_id,mime,original,extraction,pages from pilot_private.knowledge_draft_files
            where university_id=p_university and draft_id=k.draft_id;
    elsif p_action='withdraw' then
        if coalesce(length(btrim(p_reason)),0) not between 1 and 1000 then
            return jsonb_build_object('error','invalid_input');
        end if;
        update public.pilot_source_versions set withdrawn_at=clock_timestamp()
            where (university_id,document_id,version)=(p_university,p_document,p_version)
              and withdrawn_at is null returning * into v;
        if not found then return jsonb_build_object('error','knowledge_changed'); end if;
    else
        if p_allow is null then return jsonb_build_object('error','invalid_input'); end if;
        update pilot_private.knowledge_downloads set allow_download=p_allow
            where university_id=p_university and document_id=p_document;
    end if;
    insert into pilot_private.knowledge_audit(university_id,document_id,draft_id,version,action,actor_id,detail)
        values(p_university,p_document,coalesce(new_id,k.draft_id),p_version,p_action,auth.uid(),
            jsonb_build_object('reason',p_reason,'allow_download',p_allow));
    return jsonb_build_object('id',coalesce(new_id,p_document),'version',p_version);
end $$;

create function public.pilot_knowledge_material(p_university uuid)
returns jsonb language plpgsql stable security definer set search_path='' as $$
begin
    if pilot_private.active_role(p_university) is null then return jsonb_build_object('error','forbidden'); end if;
    return jsonb_build_object('versions',(select coalesce(jsonb_agg(jsonb_build_object(
        'id',k.document_id,'version',k.version,'manifest',k.manifest
    )),'[]') from pilot_private.knowledge_versions k
    where k.university_id=p_university and pilot_private.knowledge_version_current(
        k.university_id,k.document_id,k.version,statement_timestamp())));
end $$;

create function public.pilot_knowledge_archive(p_university uuid,p_conversation uuid,p_turns integer[],
    p_source uuid,p_original boolean)
returns jsonb language plpgsql stable security definer set search_path='' as $$
declare result jsonb;
begin
    if pilot_private.active_role(p_university) is null then
        return jsonb_build_object('error','forbidden');
    end if;
    if coalesce(cardinality(p_turns),0) not between 1 and 30 or (p_original and (p_source is null or cardinality(p_turns)<>1)) then
        return jsonb_build_object('error','invalid_input');
    end if;
    with authorized as (
        select x.turn,x.position,c.id as source_id,c.pdf_page,
            k.document_id,k.version,k.manifest,k.draft_id,
            not pilot_private.knowledge_version_current(k.university_id,k.document_id,k.version,statement_timestamp()) as historical,
            coalesce(g.allow_download,false) as allow_download
        from public.pilot_turn_citations x
        join public.pilot_source_chunks c on (c.university_id,c.id)=(x.university_id,x.source_id)
        join pilot_private.knowledge_versions k
            on (k.university_id,k.document_id,k.version)=(c.university_id,c.document_id,c.version)
        left join pilot_private.knowledge_downloads g
            on (g.university_id,g.document_id)=(k.university_id,k.document_id)
        where x.university_id=p_university and x.owner_id=auth.uid() and x.conversation_id=p_conversation
            and x.turn=any(p_turns) and (p_source is null or x.source_id=p_source)
    )
    select case when p_original then (
        select jsonb_build_object('mime',f.mime,'original',encode(f.original,'base64'))
        from authorized a join pilot_private.knowledge_draft_files f
          on (f.university_id,f.draft_id)=(p_university,a.draft_id)
        where a.allow_download and f.mime='application/pdf'
    ) else jsonb_build_object('references',coalesce(jsonb_agg(jsonb_build_object(
        'turn',a.turn,'position',a.position,'id',a.source_id,'page',a.pdf_page,'document_id',a.document_id,
        'version',a.version,'historical',a.historical,'allow_download',a.allow_download,
        'title',a.manifest::jsonb->>'title','kind',a.manifest::jsonb->>'kind','text',p.part->>'text'
    ) order by a.turn,a.position),'[]')) end into result
    from authorized a cross join lateral jsonb_array_elements(a.manifest::jsonb->'chunks') p(part)
    where p.part->>'id'=a.source_id::text;
    return coalesce(result,jsonb_build_object('error','knowledge_unavailable'));
end $$;

create function public.pilot_knowledge_version(p_university uuid,p_document uuid,p_version integer)
returns jsonb language plpgsql stable security definer set search_path='' as $$
declare result jsonb;
begin
    if not pilot_private.knowledge_allowed(p_university,'knowledge_read') then
        return jsonb_build_object('error','forbidden');
    end if;
    select public.pilot_knowledge_record(p_university,k.draft_id)||jsonb_build_object(
        'source_id',p_document,'version',p_version,'published_at',v.published_at,'effective_at',v.effective_at,
        'expires_at',v.expires_at,'withdrawn_at',v.withdrawn_at,'allow_download',a.allow_download,
        'created_by',d.created_by,'updated_by',d.updated_by,
        'active',pilot_private.knowledge_version_current(p_university,p_document,p_version,statement_timestamp()),
        'audit',(select coalesce(jsonb_agg(jsonb_build_object(
            'action',l.action,'actor',l.actor_id,'at',l.occurred_at,'version',l.version,'detail',l.detail
        ) order by l.id desc),'[]') from pilot_private.knowledge_audit l
        where l.university_id=p_university and l.document_id=p_document)
    ) into result from pilot_private.knowledge_versions k join public.pilot_source_versions v
        using(university_id,document_id,version) left join pilot_private.knowledge_downloads a using(university_id,document_id)
        join pilot_private.knowledge_drafts d on (d.university_id,d.id)=(k.university_id,k.draft_id)
    where (k.university_id,k.document_id,k.version)=(p_university,p_document,p_version);
    return coalesce(result,jsonb_build_object('error','knowledge_unavailable'));
end $$;

revoke all on function pilot_private.knowledge_version_current(uuid,uuid,integer,timestamptz),
    pilot_private.source_visible(uuid,uuid,integer),pilot_private.knowledge_action_lock(uuid,text),
    pilot_private.knowledge_corpus(uuid,timestamptz) from public,anon,authenticated,service_role;
grant execute on function pilot_private.source_visible(uuid,uuid,integer) to authenticated;
revoke all on function public.pilot_knowledge_workflow(uuid,uuid),
    public.pilot_knowledge_transition(uuid,uuid,integer,text,text),
    public.pilot_knowledge_publish(uuid,uuid,integer,timestamptz,timestamptz,text,text,jsonb,text,text),
    public.pilot_knowledge_version_action(uuid,uuid,integer,text,boolean,text),
    public.pilot_knowledge_material(uuid),public.pilot_knowledge_archive(uuid,uuid,integer[],uuid,boolean),
    public.pilot_knowledge_version(uuid,uuid,integer) from public,anon,authenticated,service_role;
grant execute on function public.pilot_knowledge_workflow(uuid,uuid),
    public.pilot_knowledge_transition(uuid,uuid,integer,text,text),
    public.pilot_knowledge_publish(uuid,uuid,integer,timestamptz,timestamptz,text,text,jsonb,text,text),
    public.pilot_knowledge_version_action(uuid,uuid,integer,text,boolean,text),
    public.pilot_knowledge_material(uuid),public.pilot_knowledge_archive(uuid,uuid,integer[],uuid,boolean),
    public.pilot_knowledge_version(uuid,uuid,integer) to authenticated;

commit;
