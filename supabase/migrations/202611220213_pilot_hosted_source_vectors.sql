begin;

-- Bounded, disposable cache. Never an authorization or evidence source.
create table pilot_private.hosted_source_vectors (
    university_id uuid not null references public.pilot_universities(id) on delete cascade,
    cache_key text not null check (cache_key ~ '^[a-f0-9]{64}$'),
    scope_guard text not null check (scope_guard ~ '^[a-f0-9]{64}$'),
    payload text not null check (octet_length(payload) between 80 and 4500000),
    saved_at timestamptz not null default clock_timestamp(),
    primary key (university_id,cache_key)
);
alter table pilot_private.hosted_source_vectors enable row level security;
revoke all on pilot_private.hosted_source_vectors from public,anon,authenticated,service_role;

create function public.pilot_hosted_source_snapshot(p_university uuid)
returns jsonb language plpgsql stable security definer set search_path='' as $$
declare source_versions jsonb; registry jsonb; body jsonb;
begin
    if pilot_private.active_role(p_university) is distinct from 'student' then
        return jsonb_build_object('error','forbidden');
    end if;
    registry:=public.pilot_current_chunk_registry(p_university);
    if registry ? 'error' then return registry; end if;
    select coalesce(jsonb_agg(to_jsonb(v) order by v.document_id,v.version),'[]'::jsonb)
    into source_versions from (
        select university_id, document_id, version, bundle_sha256, effective_at
        from public.pilot_source_versions
        where university_id=p_university and effective_at is not null
          and pilot_private.publication_admitted(p_university,document_id,version)
          and pilot_private.source_visible(p_university,document_id,version)
    ) v;
    body:=jsonb_build_object('versions',source_versions,'chunks',registry->'chunks');
    return body || jsonb_build_object('guard', encode(sha256(convert_to(body::text,'UTF8')),'hex'));
end $$;

create function public.pilot_hosted_source_cache(p_university uuid,p_worker text,p_guard text,
    p_key text,p_payload text default null)
returns jsonb language plpgsql security definer set search_path='' as $$
declare snapshot jsonb; value text;
begin
    if not pilot_private.ai_runtime_worker(p_worker)
        or pilot_private.active_role(p_university) is distinct from 'student' then
        return jsonb_build_object('error','forbidden');
    end if;
    if coalesce(p_key,'') !~ '^[a-f0-9]{64}$' or coalesce(p_guard,'') !~ '^[a-f0-9]{64}$'
        or p_payload is not null and (octet_length(p_payload) not between 80 and 4500000
            or p_payload !~ '^[A-Za-z0-9+/=]+$') then
        return jsonb_build_object('error','invalid_input');
    end if;
    snapshot:=public.pilot_hosted_source_snapshot(p_university);
    if snapshot->>'guard' is distinct from p_guard or jsonb_array_length(snapshot->'chunks')=0 then
        return jsonb_build_object('error','source_changed');
    end if;
    if p_payload is null then
        select payload into value from pilot_private.hosted_source_vectors
        where university_id=p_university and cache_key=p_key and scope_guard=p_guard
          and saved_at>statement_timestamp()-interval '30 days';
        return jsonb_build_object('payload',value);
    end if;
    -- Serialize cache insertion/eviction per tenant, never the answer path.
    perform pg_advisory_xact_lock(hashtextextended('pilot-cache:' || p_university::text,0));
    insert into pilot_private.hosted_source_vectors(university_id,cache_key,scope_guard,payload)
    values(p_university,p_key,p_guard,p_payload)
    on conflict(university_id,cache_key) do update
      set scope_guard=excluded.scope_guard,payload=excluded.payload,saved_at=excluded.saved_at;
    delete from pilot_private.hosted_source_vectors v
    where v.university_id=p_university and
      (v.saved_at<=statement_timestamp()-interval '30 days' or v.cache_key in (
       select cache_key from pilot_private.hosted_source_vectors
       where university_id=p_university order by saved_at desc,cache_key offset 8));
    return jsonb_build_object('stored',true);
end $$;

revoke all on function public.pilot_hosted_source_snapshot(uuid),
    public.pilot_hosted_source_cache(uuid,text,text,text,text) from public,anon,authenticated,service_role;
grant execute on function public.pilot_hosted_source_snapshot(uuid),
    public.pilot_hosted_source_cache(uuid,text,text,text,text) to authenticated;

commit;
