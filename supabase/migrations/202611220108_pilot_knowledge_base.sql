begin;

alter table pilot_private.knowledge_drafts
    add column kind text not null default 'instruction' check (kind in ('instruction', 'pdf', 'image')),
    add column revision integer not null default 1 check (revision > 0),
    add column updated_at timestamptz,
    add column created_by uuid references auth.users(id) on delete set null,
    add column updated_by uuid references auth.users(id) on delete set null;
update pilot_private.knowledge_drafts set updated_at = created_at;
alter table pilot_private.knowledge_drafts
    alter column updated_at set not null,
    alter column updated_at set default statement_timestamp(),
    alter column created_by set default auth.uid(),
    alter column updated_by set default auth.uid();

create table pilot_private.knowledge_permissions (
    university_id uuid not null,
    user_id uuid not null,
    permission text not null check (permission in ('knowledge_read', 'knowledge_write')),
    primary key (university_id, user_id, permission),
    foreign key (university_id, user_id)
        references public.pilot_memberships(university_id, user_id) on delete cascade
);

create table pilot_private.knowledge_draft_files (
    university_id uuid not null,
    draft_id uuid not null,
    mime text not null,
    original bytea not null,
    sha256_digest bytea generated always as (sha256(original)) stored,
    extraction text not null check (extraction in ('extracted', 'ocr_pending')),
    pages jsonb not null check (jsonb_typeof(pages) = 'array' and octet_length(pages::text) <= 3000000),
    primary key (university_id, draft_id),
    foreign key (university_id, draft_id)
        references pilot_private.knowledge_drafts(university_id, id) on delete cascade,
    check (
      (mime = 'application/pdf' and octet_length(original) between 8 and 20971520
        and jsonb_array_length(pages) between 1 and 400)
      or (mime in ('image/png', 'image/jpeg') and octet_length(original) between 8 and 2097152
        and extraction = 'ocr_pending' and pages = '[]')
    )
);

-- Only the validated local HTTP upload path has this independent capability.
-- No key or digest is seeded in the migration.
create table pilot_private.knowledge_upload_config (
    singleton boolean primary key default true check (singleton),
    worker_digest bytea not null check (octet_length(worker_digest) = 32)
);

alter table pilot_private.knowledge_permissions enable row level security;
alter table pilot_private.knowledge_draft_files enable row level security;
alter table pilot_private.knowledge_upload_config enable row level security;
revoke all on pilot_private.knowledge_permissions, pilot_private.knowledge_draft_files,
    pilot_private.knowledge_upload_config from public, anon, authenticated, service_role;

create function pilot_private.knowledge_allowed(p_university uuid, p_permission text)
returns boolean language sql stable set search_path = '' as $$
    select pilot_private.active_role(p_university) is not distinct from 'university_admin'
        and (
            exists (select 1 from pilot_private.dashboard_access
                    where university_id = p_university and user_id = auth.uid() and access_kind = 'owner')
            or exists (select 1 from pilot_private.knowledge_permissions
                    where university_id = p_university and user_id = auth.uid() and permission = p_permission)
        )
$$;

create function pilot_private.knowledge_lock_editor(p_university uuid)
returns boolean language plpgsql set search_path = '' as $$
begin
    if not pilot_private.knowledge_allowed(p_university, 'knowledge_read')
        or not pilot_private.knowledge_allowed(p_university, 'knowledge_write')
        or not pilot_private.lock_chat_membership(p_university) then
        return false;
    end if;
    perform 1 from pilot_private.dashboard_access
        where university_id = p_university and user_id = auth.uid() for share;
    perform 1 from pilot_private.knowledge_permissions
        where university_id = p_university and user_id = auth.uid() order by permission for share;
    return pilot_private.knowledge_allowed(p_university, 'knowledge_read')
        and pilot_private.knowledge_allowed(p_university, 'knowledge_write');
end $$;

create function public.pilot_knowledge_access(p_university uuid)
returns jsonb language plpgsql stable security definer set search_path = '' as $$
begin
    if not pilot_private.knowledge_allowed(p_university, 'knowledge_read') then
        return jsonb_build_object('error', 'forbidden');
    end if;
    return jsonb_build_object('can_write', pilot_private.knowledge_allowed(p_university, 'knowledge_write'));
end $$;

-- Register metadata is read here under the university KB permission; no row in
-- the registry is updated. All file/body fields are excluded from the list.
create function public.pilot_knowledge_catalog(p_university uuid)
returns jsonb language plpgsql stable security definer set search_path = '' as $$
begin
    if not pilot_private.knowledge_allowed(p_university, 'knowledge_read') then
        return jsonb_build_object('error', 'forbidden');
    end if;
    return jsonb_build_object(
        'can_write', pilot_private.knowledge_allowed(p_university, 'knowledge_write'),
        'drafts', (select coalesce(jsonb_agg(jsonb_build_object(
            'id', d.id, 'title', d.title, 'kind', d.kind, 'status', d.status,
            'created_at', d.created_at, 'updated_at', d.updated_at, 'origin_reason', d.origin_reason,
            'extraction', f.extraction
        ) order by d.updated_at desc, d.id), '[]')
            from pilot_private.knowledge_drafts d left join pilot_private.knowledge_draft_files f
              on (f.university_id, f.draft_id) = (d.university_id, d.id)
            where d.university_id = p_university),
        'registered', (select coalesce(jsonb_agg(jsonb_build_object(
            'id', v.document_id, 'version', v.version, 'digest', v.bundle_sha256,
            'status', case when v.withdrawn_at is null then 'published' else 'withdrawn' end,
            'created_at', v.published_at, 'updated_at', coalesce(v.withdrawn_at, v.published_at),
            'event_title', e.title
        ) order by coalesce(v.withdrawn_at, v.published_at) desc, v.document_id, v.version desc), '[]')
            from public.pilot_source_versions v left join public.pilot_events e
              on (e.university_id, e.id) = (v.university_id, v.document_id)
            where v.university_id = p_university
              and (v.withdrawn_at is not null or v.published_at <= statement_timestamp()))
    );
end $$;

create function public.pilot_knowledge_record(p_university uuid, p_id uuid)
returns jsonb language plpgsql stable security definer set search_path = '' as $$
declare
    result jsonb;
begin
    if not pilot_private.knowledge_allowed(p_university, 'knowledge_read') then
        return jsonb_build_object('error', 'forbidden');
    end if;
    select jsonb_build_object(
        'id', d.id, 'title', d.title, 'body', d.body, 'kind', d.kind, 'status', d.status,
        'revision', d.revision, 'created_at', d.created_at, 'updated_at', d.updated_at,
        'origin_reason', d.origin_reason, 'author_recorded', d.created_by is not null,
        'mine', d.created_by is not distinct from auth.uid(), 'mime', f.mime,
        'pages', coalesce(f.pages, '[]'), 'extraction', f.extraction
    ) into result
    from pilot_private.knowledge_drafts d left join pilot_private.knowledge_draft_files f
      on (f.university_id, f.draft_id) = (d.university_id, d.id)
    where d.university_id = p_university and d.id = p_id;
    return coalesce(result, jsonb_build_object('error', 'knowledge_unavailable'));
end $$;

create function public.pilot_knowledge_file(p_university uuid, p_id uuid)
returns jsonb language plpgsql stable security definer set search_path = '' as $$
declare
    result jsonb;
begin
    if not pilot_private.knowledge_allowed(p_university, 'knowledge_read') then
        return jsonb_build_object('error', 'forbidden');
    end if;
    select jsonb_build_object('mime', mime, 'original', encode(original, 'base64')) into result
    from pilot_private.knowledge_draft_files where university_id = p_university and draft_id = p_id;
    return coalesce(result, jsonb_build_object('error', 'knowledge_unavailable'));
end $$;

create function public.pilot_knowledge_save(p_university uuid, p_id uuid, p_revision integer,
    p_kind text, p_title text, p_body text, p_file jsonb, p_worker text)
returns jsonb language plpgsql security definer set search_path = '' as $$
declare
    new_id uuid;
    old_draft pilot_private.knowledge_drafts;
    file_data bytea;
    file_mime text;
    file_pages jsonb;
    file_extraction text;
begin
    if not pilot_private.knowledge_lock_editor(p_university) then
        return jsonb_build_object('error', 'forbidden');
    end if;
    if p_kind is null or p_kind not in ('instruction', 'pdf', 'image')
        or p_title is null or char_length(btrim(p_title)) not between 1 and 160
        or p_body is null or char_length(p_body) > 40000
        or (p_kind <> 'instruction' and p_body <> '')
        or (p_kind = 'instruction' and p_file is not null)
        or (p_id is null and (p_revision is not null or (p_kind <> 'instruction' and p_file is null))) then
        return jsonb_build_object('error', 'invalid_input');
    end if;
    if p_file is not null then
        if p_worker is null or char_length(p_worker) not between 24 and 128 or not exists (
            select 1 from pilot_private.knowledge_upload_config
            where worker_digest = sha256(convert_to(p_worker, 'UTF8'))
        ) then
            return jsonb_build_object('error', 'forbidden');
        end if;
        file_mime := p_file->>'mime';
        file_extraction := p_file->>'extraction';
        file_pages := p_file->'pages';
        if coalesce(jsonb_typeof(p_file->'original'), '') <> 'string'
            or coalesce(jsonb_typeof(file_pages), '') <> 'array'
            or octet_length(file_pages::text) > 3000000
            or coalesce(file_extraction, '') not in ('extracted', 'ocr_pending')
            or (p_kind = 'pdf' and (file_mime is distinct from 'application/pdf'
                or length(p_file->>'original') > 27962028))
            or (p_kind = 'image' and (coalesce(file_mime, '') not in ('image/png', 'image/jpeg')
                or length(p_file->>'original') > 2796204)) then
            return jsonb_build_object('error', 'invalid_input');
        end if;
        begin
            file_data := decode(p_file->>'original', 'base64');
        exception when invalid_parameter_value then
            return jsonb_build_object('error', 'invalid_input');
        end;
    end if;
    if p_id is null then
        insert into pilot_private.knowledge_drafts (university_id, kind, title, body)
            values (p_university, p_kind, btrim(p_title), p_body) returning id into new_id;
    else
        select * into old_draft from pilot_private.knowledge_drafts
            where university_id = p_university and id = p_id for update;
        if not found then return jsonb_build_object('error', 'knowledge_unavailable'); end if;
        if old_draft.status <> 'draft' or old_draft.revision is distinct from p_revision then
            return jsonb_build_object('error', 'knowledge_changed');
        end if;
        if old_draft.kind <> p_kind then return jsonb_build_object('error', 'invalid_input'); end if;
        update pilot_private.knowledge_drafts set title = btrim(p_title), body = p_body,
            updated_at = clock_timestamp(), updated_by = auth.uid(), revision = revision + 1
            where university_id = p_university and id = p_id;
        new_id := p_id;
    end if;
    if p_file is not null then
        insert into pilot_private.knowledge_draft_files (university_id, draft_id, mime, original, extraction, pages)
            values (p_university, new_id, file_mime, file_data, file_extraction, file_pages)
        on conflict (university_id, draft_id) do update set
            (mime, original, extraction, pages) = (excluded.mime, excluded.original, excluded.extraction, excluded.pages);
    end if;
    return jsonb_build_object('id', new_id);
end $$;

create function public.pilot_knowledge_delete(p_university uuid, p_id uuid, p_revision integer)
returns jsonb language plpgsql security definer set search_path = '' as $$
declare
    old_draft pilot_private.knowledge_drafts;
begin
    if not pilot_private.knowledge_lock_editor(p_university) then
        return jsonb_build_object('error', 'forbidden');
    end if;
    select * into old_draft from pilot_private.knowledge_drafts
        where university_id = p_university and id = p_id for update;
    if not found then return jsonb_build_object('error', 'knowledge_unavailable'); end if;
    if old_draft.status <> 'draft' or old_draft.revision is distinct from p_revision then
        return jsonb_build_object('error', 'knowledge_changed');
    end if;
    delete from pilot_private.knowledge_drafts where university_id = p_university and id = p_id;
    return jsonb_build_object('deleted', true);
end $$;

revoke all on function pilot_private.knowledge_allowed(uuid,text), pilot_private.knowledge_lock_editor(uuid)
    from public, anon, authenticated, service_role;
revoke all on function public.pilot_knowledge_access(uuid), public.pilot_knowledge_catalog(uuid),
    public.pilot_knowledge_record(uuid,uuid), public.pilot_knowledge_file(uuid,uuid),
    public.pilot_knowledge_save(uuid,uuid,integer,text,text,text,jsonb,text),
    public.pilot_knowledge_delete(uuid,uuid,integer) from public, anon, authenticated, service_role;
grant execute on function public.pilot_knowledge_access(uuid), public.pilot_knowledge_catalog(uuid),
    public.pilot_knowledge_record(uuid,uuid), public.pilot_knowledge_file(uuid,uuid),
    public.pilot_knowledge_save(uuid,uuid,integer,text,text,text,jsonb,text),
    public.pilot_knowledge_delete(uuid,uuid,integer) to authenticated;

commit;
