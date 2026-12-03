begin;

-- The normal authenticated source table is unchanged. This closed metadata
-- RPC batches version eligibility for newly admitted Owner publications only.
-- Authoritative source locks and permission rechecks at dispatch/settlement
-- remain in place.
create function public.pilot_current_chunk_registry(p_university uuid)
returns jsonb language plpgsql stable security definer set search_path='' as $$
declare rows jsonb;
begin
    if pilot_private.active_role(p_university) is null then
        return jsonb_build_object('error','forbidden');
    end if;
    if exists(select from pilot_private.legacy_preview_tenants l where l.university_id=p_university) then
        return jsonb_build_object('error','knowledge_unavailable');
    end if;

    with eligible_versions as materialized (
        select v.document_id, v.version
        from public.pilot_source_versions v
        where v.university_id=p_university and v.effective_at is not null
            and pilot_private.publication_admitted(p_university,v.document_id,v.version)
            and pilot_private.source_visible(p_university,v.document_id,v.version)
    ), registered as (
        select c.id,c.university_id,c.document_id,c.version,c.pdf_page
        from eligible_versions v join public.pilot_source_chunks c
            on c.university_id=p_university and (c.document_id,c.version)=(v.document_id,v.version)
        where pilot_private.claim_current(p_university,c.id,statement_timestamp())
    )
    select coalesce(jsonb_agg(to_jsonb(r) order by r.id),'[]'::jsonb) into rows from registered r;

    -- Membership and the university contract can expire while the bounded
    -- table read runs. Check the same wall-clock predicate before returning.
    if pilot_private.active_role(p_university) is null then
        return jsonb_build_object('error','forbidden');
    end if;
    return jsonb_build_object('chunks',rows);
end $$;

revoke all on function public.pilot_current_chunk_registry(uuid) from public,anon,authenticated,service_role;
grant execute on function public.pilot_current_chunk_registry(uuid) to authenticated;

commit;
