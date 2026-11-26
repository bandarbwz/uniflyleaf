begin;

-- Each edge retires exactly one immutable statement ID. Its successor must
-- have identical applicability. Other statements on the same page survive.
create table pilot_private.claim_replacements (
    university_id uuid not null, previous_claim uuid not null, replacement_claim uuid not null,
    document_id uuid not null, version integer not null, actor_id uuid not null,
    reason text not null check (char_length(btrim(reason)) between 1 and 1000),
    primary key(university_id,previous_claim,replacement_claim),
    foreign key(university_id,previous_claim) references public.pilot_source_chunks(university_id,id),
    foreign key(university_id,replacement_claim) references public.pilot_source_chunks(university_id,id),
    foreign key(university_id,document_id,version) references public.pilot_source_versions
);
alter table pilot_private.claim_replacements enable row level security;
revoke all on pilot_private.claim_replacements from public,anon,authenticated,service_role;

create function pilot_private.claim_current(u uuid,c uuid,moment timestamptz)
returns boolean language sql stable security definer set search_path='' as $$
    select not exists(select from pilot_private.claim_replacements r join public.pilot_source_versions v
        using(university_id,document_id,version) where r.university_id=u and r.previous_claim=c
        and greatest(v.published_at,v.effective_at)<=moment
        and (v.withdrawn_at is null or v.withdrawn_at>=greatest(v.published_at,v.effective_at)))
$$;
revoke all on function pilot_private.claim_current(uuid,uuid,timestamptz) from public,anon,authenticated,service_role;
-- The policy only needs visibility at the current statement time.
create function pilot_private.claim_visible(p_university uuid,p_id uuid)
returns boolean language sql stable security definer set search_path='' as $$
    select pilot_private.active_role(p_university) is not null
        and pilot_private.claim_current(p_university,p_id,statement_timestamp())
$$;
revoke all on function pilot_private.claim_visible(uuid,uuid) from public,anon,authenticated,service_role;
grant execute on function pilot_private.claim_visible(uuid,uuid) to authenticated;
create policy pilot_current_claims on public.pilot_source_chunks as restrictive for select to authenticated
    using(pilot_private.claim_visible(university_id,id));

-- Insert the decisions in the original publishing transaction. Every selected
-- pair must come from the worker-verified comparison and bind the exact
-- old and new version text. Direct callers cannot supply an unrelated claim.
create function pilot_private.apply_claim_replacements()
returns trigger language plpgsql set search_path='' as $$
declare flag jsonb; old_id uuid; new_id uuid; old_doc uuid; old_version integer;
begin
    if new.action<>'conflict_override' then return new; end if;
    for flag in select value from jsonb_array_elements(new.detail->'conflicts') loop
        if flag->>'resolution' is distinct from 'supersede' then continue; end if;
        old_id:=(flag->>'source_claim')::uuid; new_id:=(flag->>'proposed_claim')::uuid;
        old_doc:=(flag->>'source_id')::uuid; old_version:=(flag->>'source_version')::integer;
        if old_doc=new.document_id or not exists (
            select from pilot_private.knowledge_versions a join pilot_private.knowledge_versions b
                on a.university_id=b.university_id
            join pilot_private.academic_draft_scopes sa on (a.university_id,a.draft_id)=(sa.university_id,sa.draft_id)
            join pilot_private.academic_draft_scopes sb on (b.university_id,b.draft_id)=(sb.university_id,sb.draft_id)
            where (a.university_id,a.document_id,a.version)=(new.university_id,old_doc,old_version)
                and (b.document_id,b.version)=(new.document_id,new.version)
                and sa.targets=sb.targets and sa.student_audience=sb.student_audience
                and a.manifest::jsonb->'chunks' @> jsonb_build_array(jsonb_build_object('id',old_id,'text',flag->>'source_text','statement',true))
                and b.manifest::jsonb->'chunks' @> jsonb_build_array(jsonb_build_object('id',new_id,'text',flag->>'proposed_text','statement',true))
                and pilot_private.publication_admitted(new.university_id,old_doc,old_version)
                and pilot_private.claim_current(new.university_id,old_id,clock_timestamp())
        ) then raise exception 'Claim replacement binding changed' using errcode='40001'; end if;
        insert into pilot_private.claim_replacements values(new.university_id,old_id,new_id,new.document_id,
            new.version,new.actor_id,new.detail->>'reason');
    end loop;
    return new;
end $$;
revoke all on function pilot_private.apply_claim_replacements() from public,anon,authenticated,service_role;
create trigger publish_claim_replacements after insert on pilot_private.knowledge_audit
    for each row when (new.action='conflict_override') execute function pilot_private.apply_claim_replacements();

-- Keep the original manifest for historical citations. Current readers get a
-- verified projection when one or more statements have been replaced.
alter function public.pilot_knowledge_material(uuid) rename to knowledge_material_before_claims;
alter function public.knowledge_material_before_claims(uuid) set schema pilot_private;
revoke all on function pilot_private.knowledge_material_before_claims(uuid) from public,anon,authenticated,service_role;
create function public.pilot_knowledge_material(p_university uuid)
returns jsonb language plpgsql stable security definer set search_path='' as $$
declare result jsonb; item jsonb; selected jsonb; manifest jsonb; original text; projected text;
    digest text; entries jsonb:='[]';
begin
    result:=pilot_private.knowledge_material_before_claims(p_university);
    if result?'error' then return result; end if;
    for item in select value from jsonb_array_elements(result->'versions') loop
        original:=item->>'manifest';manifest:=original::jsonb;
        select bundle_sha256 into strict digest from public.pilot_source_versions
            where (university_id,document_id,version)=(p_university,(item->>'id')::uuid,(item->>'version')::int);
        if encode(sha256(convert_to(original,'UTF8')),'hex') is distinct from digest then
            return jsonb_build_object('error','knowledge_unavailable'); end if;
        if exists(select from pilot_private.claim_replacements r join public.pilot_source_chunks c
            on (c.university_id,c.id)=(r.university_id,r.previous_claim) where
            (c.university_id,c.document_id,c.version)=(p_university,(item->>'id')::uuid,(item->>'version')::int)) then
            select coalesce(jsonb_agg(part order by ord),'[]') into selected
                from jsonb_array_elements(manifest->'chunks') with ordinality x(part,ord)
                where pilot_private.claim_current(p_university,(part->>'id')::uuid,statement_timestamp());
            projected:=jsonb_set(manifest,'{chunks}',selected)::text;
            item:=item||jsonb_build_object('manifest',projected,'original_digest',digest,
                'projected_digest',encode(sha256(convert_to(projected,'UTF8')),'hex'));
        end if;
        entries:=entries||jsonb_build_array(item);
    end loop;
    return jsonb_build_object('versions',entries);
end $$;
revoke all on function public.pilot_knowledge_material(uuid) from public,anon,authenticated,service_role;
grant execute on function public.pilot_knowledge_material(uuid) to authenticated;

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
            and pilot_private.claim_current(p_university,c.id,at_time)
            and pilot_private.academic_source_allowed(c.university_id,c.document_id,c.version)
        order by c.document_id,c.version,c.id for share of v,c
    ) visible)=cardinality(p_sources);
end $$;

create or replace function public.pilot_academic_comparison(p_university uuid,p_draft uuid)
returns jsonb language plpgsql stable security definer set search_path='' as $$
begin
    if not pilot_private.knowledge_allowed(p_university,'knowledge_read') then return jsonb_build_object('error','forbidden'); end if;
    return jsonb_build_object(
        'legacy_preview',exists(select from pilot_private.legacy_preview_tenants where university_id=p_university),
        'draft',(select targets from pilot_private.academic_draft_scopes where university_id=p_university and draft_id=p_draft),
        'student_audience',coalesce((select student_audience from pilot_private.academic_draft_scopes where university_id=p_university and draft_id=p_draft),'all'),
        'entities',(select coalesce(jsonb_object_agg(id,parent_id),'{}') from pilot_private.academic_entities where university_id=p_university),
        'published',(select coalesce(jsonb_agg(jsonb_build_object('id',document_id,'version',version,'targets',targets,
            'student_audience',pilot_private.source_audience(university_id,document_id,version))),'[]')
            from pilot_private.academic_source_scopes where university_id=p_university)
    );
end $$;

create or replace function pilot_private.pilot_knowledge_publish(p_university uuid,p_id uuid,p_revision integer,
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
    if d.kind in ('image','pdf') and f.extraction is distinct from 'extracted' then
        return jsonb_build_object('error','knowledge_ocr_pending');
    end if;
    if coalesce(octet_length(p_manifest),0) not between 1 and 3200000 then
        return jsonb_build_object('error','invalid_input');
    end if;
    msg:=p_manifest::jsonb;
    parts:=msg->'chunks';
    if coalesce(jsonb_typeof(parts),'')<>'array' or jsonb_array_length(parts) not between 1 and 2000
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

commit;
