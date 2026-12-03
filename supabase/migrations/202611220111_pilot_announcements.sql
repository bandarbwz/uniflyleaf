begin;

alter table pilot_private.knowledge_permissions drop constraint knowledge_permissions_permission_check;
alter table pilot_private.knowledge_permissions add check (permission in (
    'knowledge_read','knowledge_write','knowledge_submit','knowledge_review','knowledge_publish',
    'knowledge_withdraw','knowledge_override','knowledge_download','academic_read','academic_manage','academic_context',
    'announcement_read','announcement_write','announcement_publish','announcement_withdraw'));

-- The Events document ID remains the stable announcement ID. New publications
-- use the same source registry, academic scopes and citation ledger.
create sequence pilot_private.announcement_revision as integer;
revoke all on sequence pilot_private.announcement_revision from public,anon,authenticated,service_role;
create table pilot_private.announcement_drafts (
    university_id uuid not null references public.pilot_universities(id),
    id uuid not null,
    revision integer not null default nextval('pilot_private.announcement_revision'),
    title text not null,
    body text not null,
    poster_text text not null,
    poster_verified boolean not null,
    targets uuid[] not null,
    mime text check (mime in ('image/png','image/jpeg')),
    original bytea check (octet_length(original) between 8 and 2097152),
    updated_at timestamptz not null default clock_timestamp(),
    primary key (university_id,id),
    check ((mime is null)=(original is null)),
    check (not poster_verified or (mime is not null and btrim(poster_text)<>''))
);
create table pilot_private.announcement_versions (
    university_id uuid not null,
    document_id uuid not null,
    version integer not null,
    title text not null,
    body text not null,
    poster_text text not null,
    poster_verified boolean not null,
    mime text check (mime in ('image/png','image/jpeg')),
    original bytea check (octet_length(original) between 8 and 2097152),
    manifest text not null,
    notify boolean not null,
    primary key (university_id,document_id,version),
    foreign key (university_id,document_id,version)
        references public.pilot_source_versions(university_id,document_id,version),
    check ((mime is null)=(original is null))
);
create table pilot_private.announcement_dismissals (
    university_id uuid not null,
    user_id uuid not null,
    document_id uuid not null,
    generation integer not null check (generation >= 0),
    primary key (university_id,user_id,document_id),
    foreign key (university_id,user_id) references public.pilot_memberships on delete cascade
);
alter table pilot_private.announcement_drafts enable row level security;
alter table pilot_private.announcement_versions enable row level security;
alter table pilot_private.announcement_dismissals enable row level security;
revoke all on pilot_private.announcement_drafts,pilot_private.announcement_versions,
    pilot_private.announcement_dismissals from public,anon,authenticated,service_role;

-- Legacy Events have a null effective_at. They still retire at the effective
-- boundary of an actual replacement, and never reappear after it expires.
create or replace function pilot_private.knowledge_version_current(
    p_university uuid,p_document uuid,p_version integer,p_at timestamptz
) returns boolean language sql stable security definer set search_path='' as $$
    select exists (
        select 1 from public.pilot_source_versions v
        where (v.university_id,v.document_id,v.version)=(p_university,p_document,p_version)
          and v.withdrawn_at is null and v.published_at <= p_at
          and (v.effective_at is null or v.effective_at <= p_at)
          and (v.expires_at is null or p_at < v.expires_at)
          and not exists (
              select 1 from public.pilot_source_versions later
              where (later.university_id,later.document_id)=(v.university_id,v.document_id)
                and later.version>v.version and later.effective_at<=p_at and later.published_at<=p_at
                and (later.withdrawn_at is null or later.withdrawn_at>=greatest(later.published_at,later.effective_at))
          )
    )
$$;

create function pilot_private.announcement_allowed(p_university uuid,p_permission text)
returns boolean language plpgsql set search_path='' as $$
begin
    if not pilot_private.knowledge_allowed(p_university,'announcement_read')
       or not pilot_private.knowledge_allowed(p_university,p_permission)
       or not pilot_private.lock_chat_membership(p_university) then return false; end if;
    perform 1 from pilot_private.dashboard_access
        where (university_id,user_id)=(p_university,auth.uid()) for share;
    perform 1 from pilot_private.knowledge_permissions
        where (university_id,user_id)=(p_university,auth.uid()) order by permission for share;
    return pilot_private.knowledge_allowed(p_university,'announcement_read')
        and pilot_private.knowledge_allowed(p_university,p_permission);
end $$;

-- Project legacy published revisions and new versioned announcements from
-- the same source registry. No legacy content, source IDs or files are copied.
create view pilot_private.announcement_history as
select a.university_id,a.document_id,a.version,a.title,a.body,a.poster_text,a.poster_verified,
       a.mime is not null as has_poster,s.published_at,s.effective_at,s.expires_at,s.withdrawn_at,
       coalesce(k.targets,'{}') as targets,a.notify,false as legacy
from pilot_private.announcement_versions a
join public.pilot_source_versions s using(university_id,document_id,version)
left join pilot_private.academic_source_scopes k using(university_id,document_id,version)
union all
select e.university_id,e.id,1,e.title,e.quote,'',false,e.has_poster,s.published_at,s.published_at,
       null,s.withdrawn_at,'{}'::uuid[],false,true
from public.pilot_events e join public.pilot_source_versions s
    on (s.university_id,s.document_id,s.version)=(e.university_id,e.id,1) where e.source_id is not null;
revoke all on pilot_private.announcement_history from public,anon,authenticated,service_role;

create function pilot_private.announcement_status(
    p_university uuid,p_document uuid,p_version integer,p_effective timestamptz,p_expires timestamptz,
    p_withdrawn timestamptz,p_at timestamptz
) returns text language sql stable set search_path='' as $$
    select case
        when p_withdrawn<p_effective then 'schedule_cancelled'
        when p_withdrawn is not null then 'withdrawn'
        when p_effective>p_at then 'scheduled'
        when p_expires<=p_at then 'expired'
        when pilot_private.knowledge_version_current(p_university,p_document,p_version,p_at) then 'published'
        else 'superseded'
    end
$$;

create function pilot_private.announcement_generation(p_university uuid,p_document uuid,p_at timestamptz)
returns integer language sql stable set search_path='' as $$
    select coalesce(max(a.version),0) from pilot_private.announcement_history a
    where (a.university_id,a.document_id)=(p_university,p_document) and a.notify
      and greatest(a.effective_at,a.published_at)<=p_at
      and (a.withdrawn_at is null or a.withdrawn_at>=greatest(a.effective_at,a.published_at))
      and pilot_private.academic_source_allowed(a.university_id,a.document_id,a.version)
$$;

create function pilot_private.announcement_visible(p_university uuid,p_document uuid,p_version integer,p_at timestamptz)
returns boolean language sql stable set search_path='' as $$
    select pilot_private.active_role(p_university)='student'
       and pilot_private.knowledge_version_current(p_university,p_document,p_version,p_at)
       and pilot_private.academic_source_allowed(p_university,p_document,p_version)
$$;

create function public.pilot_announcement_feed(p_university uuid,p_admin boolean,p_id uuid)
returns jsonb language plpgsql stable security definer set search_path='' as $$
declare moment timestamptz:=statement_timestamp(); versions jsonb; result jsonb; drafts jsonb;
begin
    if p_admin is true then
        if not pilot_private.knowledge_allowed(p_university,'announcement_read') then
            return jsonb_build_object('error','forbidden');
        end if;
    elsif pilot_private.active_role(p_university) is distinct from 'student' then
        return jsonb_build_object('error','forbidden');
    end if;
    select coalesce(jsonb_agg((to_jsonb(a) - 'university_id' || case when p_admin is true then '{}'::jsonb
            else jsonb_build_object('poster_text',case when a.poster_verified then a.poster_text else '' end) end)
        || jsonb_build_object(
            'status',pilot_private.announcement_status(a.university_id,a.document_id,a.version,
                a.effective_at,a.expires_at,a.withdrawn_at,moment)) order by a.published_at desc,a.version desc),'[]') into versions
    from pilot_private.announcement_history a
    cross join lateral (select pilot_private.announcement_generation(a.university_id,a.document_id,moment) value) g
    left join pilot_private.announcement_dismissals d
      on (d.university_id,d.user_id,d.document_id)=(a.university_id,auth.uid(),a.document_id)
    where a.university_id=p_university and (p_id is null or a.document_id=p_id)
       and (p_admin is true or (pilot_private.announcement_visible(a.university_id,a.document_id,a.version,moment)
           and (d.generation is null or d.generation<g.value)));
    if p_admin is not true then return jsonb_build_object('versions',versions); end if;
    select coalesce(jsonb_agg(r order by r.updated_at desc),'[]') into drafts from (
        select d.id as document_id,d.revision,d.title,d.body,d.poster_text,d.poster_verified,d.targets,
               d.mime is not null as has_poster,d.updated_at,false as legacy
        from pilot_private.announcement_drafts d where d.university_id=p_university
        union all
        select e.id,0,e.title,concat_ws(E'\n',e.description,e.venue),''::text,false,'{}'::uuid[],e.has_poster,e.created_at,true
        from public.pilot_events e where e.university_id=p_university and e.status='draft'
          and not exists(select 1 from pilot_private.announcement_drafts d
            where (d.university_id,d.id)=(e.university_id,e.id))
          and not exists(select 1 from pilot_private.announcement_versions a
            where (a.university_id,a.document_id)=(e.university_id,e.id))
    ) r where p_id is null or r.document_id=p_id;
    result:=jsonb_build_object('versions',versions,'drafts',drafts,'permissions',jsonb_build_object(
        'write',pilot_private.knowledge_allowed(p_university,'announcement_write'),
        'publish',pilot_private.knowledge_allowed(p_university,'announcement_publish'),
        'withdraw',pilot_private.knowledge_allowed(p_university,'announcement_withdraw')),
      'audiences',(select coalesce(jsonb_agg(jsonb_build_object('id',id,'kind',kind,'name',name,'parent_id',parent_id)
        order by kind,name,id),'[]') from pilot_private.academic_entities
        where university_id=p_university and pilot_private.academic_entity_active(p_university,id)),
      'audit',(select coalesce(jsonb_agg(to_jsonb(a) order by a.occurred_at desc),'[]') from (
        select document_id,version,action,occurred_at,detail
        from pilot_private.knowledge_audit
        where university_id=p_university and action like 'announcement_%' and (p_id is null or document_id=p_id)
        union all
        select event_id,null,action,occurred_at,'{}'::jsonb from public.pilot_event_audit
        where university_id=p_university and (p_id is null or event_id=p_id)
        order by occurred_at desc limit 100
      ) a));
    return result;
end $$;

create function public.pilot_announcement_save(p_university uuid,p_id uuid,p_revision integer,p_from integer,
    p_title text,p_body text,p_poster_text text,p_verified boolean,p_targets uuid[],p_file jsonb,
    p_remove boolean,p_worker text) returns jsonb
language plpgsql security definer set search_path='' as $$
declare d pilot_private.announcement_drafts; e public.pilot_events; a pilot_private.announcement_versions;
    content bytea; content_type text; previous_targets uuid[];
begin
    if not pilot_private.announcement_allowed(p_university,'announcement_write') then
        return jsonb_build_object('error','forbidden');
    end if;
    perform pg_advisory_xact_lock(hashtextextended(p_university::text,220105));
    if coalesce(length(btrim(p_title)),0) not between 1 and 120 or p_body is null or p_poster_text is null
       or octet_length(p_body)+octet_length(p_poster_text)>4800 or p_verified is null or p_remove is null
       or not pilot_private.academic_scope_valid(p_university,p_targets)
       or (p_file is not null and p_remove) then return jsonb_build_object('error','invalid_input'); end if;
    if p_id is null then
        if p_revision is not null or p_from is not null then return jsonb_build_object('error','invalid_input'); end if;
        p_id:=gen_random_uuid();
    else
        select * into d from pilot_private.announcement_drafts where (university_id,id)=(p_university,p_id);
        if found then
            if p_from is not null or p_revision is distinct from d.revision then return jsonb_build_object('error','invalid_state'); end if;
            content:=d.original; content_type:=d.mime; previous_targets:=d.targets;
        else
            if p_revision is distinct from 0 or p_from is null then return jsonb_build_object('error','invalid_state'); end if;
            select * into a from pilot_private.announcement_versions
                where (university_id,document_id,version)=(p_university,p_id,p_from);
            if found then
                content:=a.original; content_type:=a.mime;
                select targets into previous_targets from pilot_private.academic_source_scopes
                where (university_id,document_id,version)=(p_university,p_id,p_from);
            else
                select * into e from public.pilot_events where (university_id,id)=(p_university,p_id) for share;
                if not found or p_from<>(case when e.status='draft' then 0 else 1 end) then
                    return jsonb_build_object('error','not_found');
                end if;
                select original,mime into content,content_type from pilot_private.event_posters
                    where (university_id,event_id)=(p_university,p_id);
                previous_targets:='{}';
            end if;
        end if;
    end if;
    if p_file is not null then
        if p_worker is null or length(p_worker) not between 24 and 128 or not exists (
            select 1 from pilot_private.knowledge_upload_config where worker_digest=sha256(convert_to(p_worker,'UTF8'))
        ) then return jsonb_build_object('error','forbidden'); end if;
        content_type:=p_file->>'mime';
        if coalesce(content_type,'') not in ('image/png','image/jpeg')
           or coalesce(length(p_file->>'original'),0) not between 12 and 2796204 then
            return jsonb_build_object('error','invalid_input');
        end if;
        begin
            content:=decode(p_file->>'original','base64');
        exception when invalid_parameter_value then return jsonb_build_object('error','invalid_input');
        end;
        if octet_length(content) not between 8 and 2097152 then return jsonb_build_object('error','invalid_input'); end if;
    elsif p_remove then
        content:=null; content_type:=null;
    end if;
    if p_verified and (content is null or btrim(p_poster_text)='') then return jsonb_build_object('error','invalid_input'); end if;
    if content is null and btrim(p_poster_text)<>'' then return jsonb_build_object('error','invalid_input'); end if;
    insert into pilot_private.announcement_drafts(university_id,id,title,body,poster_text,poster_verified,targets,mime,original)
        values(p_university,p_id,btrim(p_title),btrim(p_body),btrim(p_poster_text),p_verified,p_targets,content_type,content)
    on conflict (university_id,id) do update set title=excluded.title,body=excluded.body,
        poster_text=excluded.poster_text,poster_verified=excluded.poster_verified,targets=excluded.targets,
        mime=excluded.mime,original=excluded.original,revision=excluded.revision,updated_at=clock_timestamp()
    returning * into d;
    insert into pilot_private.knowledge_audit(university_id,document_id,action,actor_id,detail)
       values(p_university,p_id,'announcement_draft_saved',auth.uid(),jsonb_build_object('revision',d.revision,'from_version',p_from));
    if previous_targets is distinct from p_targets then
        insert into pilot_private.knowledge_audit(university_id,document_id,action,actor_id,detail)
        values(p_university,p_id,'announcement_audience_changed',auth.uid(),
            jsonb_build_object('previous_targets',previous_targets,'targets',p_targets));
    end if;
    return jsonb_build_object('id',p_id,'revision',d.revision);
end $$;

create function public.pilot_announcement_publish(p_university uuid,p_id uuid,p_revision integer,
    p_effective timestamptz,p_expires timestamptz,p_notify boolean) returns jsonb
language plpgsql security definer set search_path='' as $$
declare d pilot_private.announcement_drafts; moment timestamptz; starts timestamptz; previous integer;
    new_version integer; replaced integer; renotify boolean; excerpt text; source uuid; manifest_text text;
begin
    if not pilot_private.announcement_allowed(p_university,'announcement_publish') then
        return jsonb_build_object('error','forbidden');
    end if;
    perform pg_advisory_xact_lock(hashtextextended(p_university::text,220105));
    moment:=clock_timestamp();
    starts:=greatest(coalesce(p_effective,moment),moment);
    select * into d from pilot_private.announcement_drafts where (university_id,id)=(p_university,p_id);
    if not found or p_revision is distinct from d.revision then return jsonb_build_object('error','invalid_state'); end if;
    if not isfinite(starts) or (p_effective is not null and not isfinite(p_effective))
       or (p_expires is not null and (not isfinite(p_expires) or p_expires<=starts))
       or (d.body='' and d.original is null) or p_notify is null
       or not pilot_private.academic_scope_valid(p_university,d.targets) then
        return jsonb_build_object('error','invalid_input');
    end if;
    if exists(select 1 from public.pilot_source_versions s where (s.university_id,s.document_id)=(p_university,p_id)
       and s.effective_at>moment and s.withdrawn_at is null) then return jsonb_build_object('error','schedule_exists'); end if;
    if exists(select 1 from public.pilot_source_versions s where (s.university_id,s.document_id)=(p_university,p_id)
       and s.expires_at<starts and pilot_private.knowledge_version_current(p_university,p_id,s.version,moment)) then
        return jsonb_build_object('error','validity_gap');
    end if;
    select max(version),max(version) filter (where effective_at is null or effective_at<=moment)
        into previous,replaced from public.pilot_source_versions
        where (university_id,document_id)=(p_university,p_id);
    renotify:=p_notify and replaced is not null;
    new_version:=coalesce(previous,0)+1;
    excerpt:=concat_ws(E'\n',nullif(d.body,''),case when d.poster_verified then d.poster_text end);
    source:=gen_random_uuid();
    manifest_text:=jsonb_build_object('kind','announcement','title',d.title,'chunks',case when excerpt='' then '[]'::jsonb
        else jsonb_build_array(jsonb_build_object('id',source,'page',1,'text',excerpt)) end)::text;
    insert into public.pilot_source_versions(university_id,document_id,version,bundle_sha256,published_at,effective_at,expires_at)
        values(p_university,p_id,new_version,encode(sha256(convert_to(manifest_text,'UTF8')),'hex'),moment,starts,p_expires);
    insert into pilot_private.academic_source_scopes(university_id,document_id,version,targets)
        values(p_university,p_id,new_version,d.targets);
    if excerpt<>'' then
        insert into public.pilot_source_chunks(university_id,document_id,version,id,pdf_page)
            values(p_university,p_id,new_version,source,1);
    end if;
    insert into pilot_private.announcement_versions values(p_university,p_id,new_version,d.title,d.body,
        d.poster_text,d.poster_verified,d.mime,d.original,manifest_text,renotify);
    delete from pilot_private.announcement_drafts where (university_id,id)=(p_university,p_id);
    insert into pilot_private.knowledge_audit(university_id,document_id,version,action,actor_id,detail)
        values(p_university,p_id,new_version,case when starts>moment then 'announcement_scheduled' else 'announcement_published' end,
            auth.uid(),jsonb_build_object('targets',d.targets,'replaces_version',replaced,'effective_at',starts,
            'expires_at',p_expires,'notify_students_again',renotify));
    return jsonb_build_object('id',p_id,'version',new_version,'effective_at',starts);
end $$;

create function public.pilot_announcement_transition(p_university uuid,p_id uuid,p_version integer,p_action text)
returns jsonb language plpgsql security definer set search_path='' as $$
declare moment timestamptz; s public.pilot_source_versions;
begin
    if p_action is null or p_action not in ('withdraw','cancel_schedule') then return jsonb_build_object('error','invalid_input'); end if;
    if not pilot_private.announcement_allowed(p_university,
        case when p_action='withdraw' then 'announcement_withdraw' else 'announcement_publish' end) then
        return jsonb_build_object('error','forbidden');
    end if;
    perform pg_advisory_xact_lock(hashtextextended(p_university::text,220105));
    moment:=clock_timestamp();
    if not exists(select 1 from pilot_private.announcement_history
        where (university_id,document_id,version)=(p_university,p_id,p_version)) then
        return jsonb_build_object('error','not_found');
    end if;
    select * into s from public.pilot_source_versions where (university_id,document_id,version)=(p_university,p_id,p_version);
    if s.withdrawn_at is not null or (p_action='cancel_schedule' and (s.effective_at is null or s.effective_at<=moment))
       or (p_action='withdraw' and not pilot_private.knowledge_version_current(p_university,p_id,p_version,moment)) then
        return jsonb_build_object('error','invalid_state');
    end if;
    update public.pilot_source_versions set withdrawn_at=moment
        where (university_id,document_id,version)=(p_university,p_id,p_version);
    if s.effective_at is null then
        update public.pilot_events set status='cancelled',cancelled_at=moment where (university_id,id)=(p_university,p_id);
    end if;
    insert into pilot_private.knowledge_audit(university_id,document_id,version,action,actor_id)
        values(p_university,p_id,p_version,case when p_action='withdraw' then 'announcement_withdrawn'
            else 'announcement_schedule_cancelled' end,auth.uid());
    return jsonb_build_object('id',p_id,'version',p_version);
end $$;

create function public.pilot_announcement_dismiss(p_university uuid,p_id uuid,p_version integer)
returns jsonb language plpgsql security definer set search_path='' as $$
declare moment timestamptz; generation integer;
begin
    if not pilot_private.lock_chat_membership(p_university) or pilot_private.active_role(p_university) is distinct from 'student' then
        return jsonb_build_object('error','forbidden');
    end if;
    perform pg_advisory_xact_lock_shared(hashtextextended(p_university::text,220105));
    moment:=clock_timestamp();
    if not exists(select 1 from pilot_private.announcement_history where (university_id,document_id,version)=(p_university,p_id,p_version))
       or not pilot_private.announcement_visible(p_university,p_id,p_version,moment) then
        return jsonb_build_object('error','not_found');
    end if;
    generation:=pilot_private.announcement_generation(p_university,p_id,moment);
    insert into pilot_private.announcement_dismissals values(p_university,auth.uid(),p_id,generation)
    on conflict (university_id,user_id,document_id) do update
        set generation=greatest(announcement_dismissals.generation,excluded.generation);
    return jsonb_build_object('dismissed',true);
end $$;

create function public.pilot_announcement_image(p_university uuid,p_id uuid,p_version integer,p_admin boolean)
returns jsonb language plpgsql stable security definer set search_path='' as $$
declare content bytea; content_type text;
begin
    if p_admin is true then
        if not pilot_private.knowledge_allowed(p_university,'announcement_read') then return jsonb_build_object('error','forbidden'); end if;
    elsif not coalesce(pilot_private.announcement_visible(p_university,p_id,p_version,statement_timestamp()),false) then
        return jsonb_build_object('error','not_found');
    end if;
    if p_version=0 then
        if p_admin is not true then return jsonb_build_object('error','not_found'); end if;
        select original,mime into content,content_type from pilot_private.announcement_drafts where (university_id,id)=(p_university,p_id);
        if not found then
            select p.original,p.mime into content,content_type from pilot_private.event_posters p join public.pilot_events e
                on (e.university_id,e.id)=(p.university_id,p.event_id)
                where (e.university_id,e.id)=(p_university,p_id) and e.status='draft';
        end if;
    else
        select original,mime into content,content_type from pilot_private.announcement_versions
            where (university_id,document_id,version)=(p_university,p_id,p_version);
        if not found and p_version=1 then
            select p.original,p.mime into content,content_type from pilot_private.event_posters p join public.pilot_events e
                on (e.university_id,e.id)=(p.university_id,p.event_id)
                where (e.university_id,e.id)=(p_university,p_id) and e.source_id is not null;
        end if;
    end if;
    if content is null then return jsonb_build_object('error','not_found'); end if;
    return jsonb_build_object('mime',content_type,'original',replace(encode(content,'base64'),chr(10),''));
end $$;

-- Knowledge review fingerprints and compares the same current and scheduled
-- bundle text. Legacy event excerpts apply solely to their original version.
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
    where v.university_id=p_university and (pilot_private.knowledge_version_current(
        v.university_id,v.document_id,v.version,p_at
    ) or (v.withdrawn_at is null and v.effective_at>p_at))
$$;

-- Keep managed announcements out of the Knowledge Base administration list.
-- Legacy Event entries remain exactly where they were registered.
alter function public.pilot_knowledge_catalog(uuid) set schema pilot_private;
revoke all on function pilot_private.pilot_knowledge_catalog(uuid) from public,anon,authenticated,service_role;
create function public.pilot_knowledge_catalog(p_university uuid)
returns jsonb language plpgsql stable security definer set search_path='' as $$
declare result jsonb;
begin
    result:=pilot_private.pilot_knowledge_catalog(p_university);
    if result?'error' then return result; end if;
    return jsonb_set(result,'{registered}',(select coalesce(jsonb_agg(entry order by ord),'[]')
        from jsonb_array_elements(result->'registered') with ordinality rows(entry,ord)
        where not exists(select 1 from pilot_private.announcement_versions a
           where (a.university_id,a.document_id,a.version)=(p_university,(entry->>'id')::uuid,(entry->>'version')::integer))));
end $$;
revoke all on function public.pilot_knowledge_catalog(uuid) from public,anon,authenticated,service_role;
grant execute on function public.pilot_knowledge_catalog(uuid) to authenticated;

-- Managed announcement bundles use the same integrity and authorization path
-- as the Knowledge Base, including an empty bundle for a visual-only posting.
alter function public.pilot_knowledge_material(uuid) set schema pilot_private;
revoke all on function pilot_private.pilot_knowledge_material(uuid) from public,anon,authenticated,service_role;
create function public.pilot_knowledge_material(p_university uuid)
returns jsonb language plpgsql stable security definer set search_path='' as $$
declare result jsonb;
begin
    result:=pilot_private.pilot_knowledge_material(p_university);
    if result?'error' then return result; end if;
    return jsonb_build_object('versions',result->'versions'||(select coalesce(jsonb_agg(jsonb_build_object(
        'id',a.document_id,'version',a.version,'manifest',a.manifest)),'[]')
        from pilot_private.announcement_versions a where a.university_id=p_university
          and pilot_private.knowledge_version_current(a.university_id,a.document_id,a.version,statement_timestamp())
          and pilot_private.academic_source_allowed(a.university_id,a.document_id,a.version)));
end $$;

alter function public.pilot_knowledge_archive(uuid,uuid,integer[],uuid,boolean) rename to knowledge_archive_scoped;
alter function public.knowledge_archive_scoped(uuid,uuid,integer[],uuid,boolean) set schema pilot_private;
revoke all on function pilot_private.knowledge_archive_scoped(uuid,uuid,integer[],uuid,boolean) from public,anon,authenticated,service_role;

create function public.pilot_knowledge_archive(p_university uuid,p_conversation uuid,p_turns integer[],
    p_source uuid,p_original boolean) returns jsonb
language plpgsql stable security definer set search_path='' as $$
declare result jsonb; records jsonb;
begin
    result:=pilot_private.knowledge_archive_scoped(p_university,p_conversation,p_turns,p_source,p_original);
    if p_original or (result?'error' and result->>'error'<>'knowledge_unavailable') then return result; end if;
    select coalesce(jsonb_agg(jsonb_build_object('turn',x.turn,'position',x.position,'id',x.source_id,'page',c.pdf_page,
        'document_id',c.document_id,'version',c.version,'historical',not pilot_private.knowledge_version_current(
            c.university_id,c.document_id,c.version,statement_timestamp()),
        'title',h.title,'kind','announcement','text',coalesce(part.value->>'text',h.body),'has_poster',h.has_poster
        ) order by x.turn,x.position),'[]') into records
    from public.pilot_turn_citations x
    join public.pilot_source_chunks c on (c.university_id,c.id)=(x.university_id,x.source_id)
    join pilot_private.announcement_history h on (h.university_id,h.document_id,h.version)=(c.university_id,c.document_id,c.version)
    left join pilot_private.announcement_versions a on (a.university_id,a.document_id,a.version)=(c.university_id,c.document_id,c.version)
    left join lateral jsonb_array_elements(a.manifest::jsonb->'chunks') part(value) on part.value->>'id'=c.id::text
    where x.university_id=p_university and x.owner_id=auth.uid() and x.conversation_id=p_conversation
        and x.turn=any(p_turns) and (p_source is null or x.source_id=p_source)
        and pilot_private.academic_source_allowed(c.university_id,c.document_id,c.version)
        -- Legacy cancellation keeps its original semantics. Superseded legacy
        -- Events retain their exact citation when revised through Announcements.
        and (not h.legacy or (not pilot_private.knowledge_version_current(
            c.university_id,c.document_id,c.version,statement_timestamp())
            and (h.withdrawn_at is null or exists (
                select 1 from pilot_private.knowledge_audit z
                where (z.university_id,z.document_id,z.version)=(c.university_id,c.document_id,c.version)
                    and z.action='announcement_withdrawn'))));
    if records='[]' and result?'error' then return result; end if;
    return jsonb_build_object('references',coalesce(result->'references','[]')||records);
end $$;

create function public.pilot_announcement_citation_image(p_university uuid,p_conversation uuid,p_turn integer,p_source uuid)
returns jsonb language plpgsql stable security definer set search_path='' as $$
declare entry jsonb; content bytea; content_type text;
begin
    entry:=public.pilot_knowledge_archive(p_university,p_conversation,array[p_turn],p_source,false)->'references'->0;
    if entry->>'kind' is distinct from 'announcement' or entry->>'has_poster' is distinct from 'true' then
        return jsonb_build_object('error','not_found');
    end if;
    select original,mime into content,content_type from pilot_private.announcement_versions
        where (university_id,document_id,version)=(p_university,(entry->>'document_id')::uuid,(entry->>'version')::integer);
    if not found and entry->>'version'='1' then
        select original,mime into content,content_type from pilot_private.event_posters
            where (university_id,event_id)=(p_university,(entry->>'document_id')::uuid);
    end if;
    if content is null then return jsonb_build_object('error','not_found'); end if;
    return jsonb_build_object('mime',content_type,'original',replace(encode(content,'base64'),chr(10),''));
end $$;

revoke all on function pilot_private.announcement_allowed(uuid,text),
    pilot_private.announcement_status(uuid,uuid,integer,timestamptz,timestamptz,timestamptz,timestamptz),
    pilot_private.announcement_generation(uuid,uuid,timestamptz),
    pilot_private.announcement_visible(uuid,uuid,integer,timestamptz) from public,anon,authenticated,service_role;
revoke all on function public.pilot_announcement_feed(uuid,boolean,uuid),
    public.pilot_announcement_save(uuid,uuid,integer,integer,text,text,text,boolean,uuid[],jsonb,boolean,text),
    public.pilot_announcement_publish(uuid,uuid,integer,timestamptz,timestamptz,boolean),
    public.pilot_announcement_transition(uuid,uuid,integer,text),public.pilot_announcement_dismiss(uuid,uuid,integer),
    public.pilot_announcement_image(uuid,uuid,integer,boolean),public.pilot_announcement_citation_image(uuid,uuid,integer,uuid),
    public.pilot_knowledge_material(uuid),public.pilot_knowledge_archive(uuid,uuid,integer[],uuid,boolean)
    from public,anon,authenticated,service_role;
grant execute on function public.pilot_announcement_feed(uuid,boolean,uuid),
    public.pilot_announcement_save(uuid,uuid,integer,integer,text,text,text,boolean,uuid[],jsonb,boolean,text),
    public.pilot_announcement_publish(uuid,uuid,integer,timestamptz,timestamptz,boolean),
    public.pilot_announcement_transition(uuid,uuid,integer,text),public.pilot_announcement_dismiss(uuid,uuid,integer),
    public.pilot_announcement_image(uuid,uuid,integer,boolean),public.pilot_announcement_citation_image(uuid,uuid,integer,uuid),
    public.pilot_knowledge_material(uuid),public.pilot_knowledge_archive(uuid,uuid,integer[],uuid,boolean)
    to authenticated;

-- Legacy API contracts remain addressable, with the same explicit grants as
-- Announcements. Once a legacy draft is adopted it cannot be changed via Events.
create function pilot_private.event_adopted(p_university uuid,p_event uuid)
returns boolean language sql stable set search_path='' as $$
    select exists(select 1 from pilot_private.announcement_drafts where (university_id,id)=(p_university,p_event))
        or exists(select 1 from pilot_private.announcement_versions where (university_id,document_id)=(p_university,p_event))
$$;
revoke all on function pilot_private.event_adopted(uuid,uuid) from public,anon,authenticated,service_role;

create function pilot_private.announcement_reader(p_university uuid)
returns boolean language sql stable security definer set search_path='' as $$
    select pilot_private.knowledge_allowed(p_university,'announcement_read')
$$;
revoke all on function pilot_private.announcement_reader(uuid) from public,anon,authenticated,service_role;
grant execute on function pilot_private.announcement_reader(uuid) to authenticated;
alter policy pilot_event_read on public.pilot_events using (
    pilot_private.announcement_reader(university_id)
    or (status='published' and pilot_private.active_role(university_id)='student'
        and pilot_private.source_visible(university_id,id,1)));
alter policy pilot_event_audit_read on public.pilot_event_audit using (pilot_private.announcement_reader(university_id));

alter function public.pilot_event_create(uuid,text,text,timestamptz,text) set schema pilot_private;
alter function public.pilot_event_upload(uuid,uuid,text,text) set schema pilot_private;
alter function public.pilot_event_transition(uuid,uuid,text) set schema pilot_private;
alter function public.pilot_event_poster(uuid,uuid) set schema pilot_private;
revoke all on function pilot_private.pilot_event_create(uuid,text,text,timestamptz,text),
    pilot_private.pilot_event_upload(uuid,uuid,text,text),pilot_private.pilot_event_transition(uuid,uuid,text),
    pilot_private.pilot_event_poster(uuid,uuid) from public,anon,authenticated,service_role;

create function public.pilot_event_create(p_university uuid,p_title text,p_venue text,p_starts_at timestamptz,p_description text)
returns jsonb language plpgsql security definer set search_path='' as $$
begin
    if not pilot_private.announcement_allowed(p_university,'announcement_write') then
        return jsonb_build_object('error','forbidden');
    end if;
    return pilot_private.pilot_event_create(p_university,p_title,p_venue,p_starts_at,p_description);
end $$;
create function public.pilot_event_upload(p_university uuid,p_event uuid,p_mime text,p_original text)
returns jsonb language plpgsql security definer set search_path='' as $$
begin
    if not pilot_private.announcement_allowed(p_university,'announcement_write') then
        return jsonb_build_object('error','forbidden');
    end if;
    perform pg_advisory_xact_lock(hashtextextended(p_university::text,220105));
    if pilot_private.event_adopted(p_university,p_event) then return jsonb_build_object('error','invalid_state'); end if;
    return pilot_private.pilot_event_upload(p_university,p_event,p_mime,p_original);
end $$;
create function public.pilot_event_transition(p_university uuid,p_event uuid,p_action text)
returns jsonb language plpgsql security definer set search_path='' as $$
begin
    if not pilot_private.announcement_allowed(p_university,
        case when p_action='cancel' then 'announcement_withdraw' else 'announcement_publish' end) then
        return jsonb_build_object('error','forbidden');
    end if;
    perform pg_advisory_xact_lock(hashtextextended(p_university::text,220105));
    if pilot_private.event_adopted(p_university,p_event) then return jsonb_build_object('error','invalid_state'); end if;
    return pilot_private.pilot_event_transition(p_university,p_event,p_action);
end $$;
create function public.pilot_event_poster(p_university uuid,p_event uuid)
returns jsonb language plpgsql security definer set search_path='' as $$
begin
    if pilot_private.active_role(p_university)='university_admin'
        and not pilot_private.announcement_allowed(p_university,'announcement_read') then
        return jsonb_build_object('error','forbidden');
    end if;
    -- Match the publication lock order before locking the event or source row.
    perform pg_advisory_xact_lock_shared(hashtextextended(p_university::text,220105));
    return pilot_private.pilot_event_poster(p_university,p_event);
end $$;

revoke all on function public.pilot_event_create(uuid,text,text,timestamptz,text),
    public.pilot_event_upload(uuid,uuid,text,text),public.pilot_event_transition(uuid,uuid,text),
    public.pilot_event_poster(uuid,uuid) from public,anon,authenticated,service_role;
grant execute on function public.pilot_event_create(uuid,text,text,timestamptz,text),
    public.pilot_event_upload(uuid,uuid,text,text),public.pilot_event_transition(uuid,uuid,text),
    public.pilot_event_poster(uuid,uuid) to authenticated;

commit;
