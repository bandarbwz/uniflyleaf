begin;

-- A trusted app worker proposes only source IDs. The transaction reads and
-- cites their exact current wording with the student's existing scope and quota.
create function public.pilot_usage_finish_local_evidence(
    p_university uuid,p_worker text,p_id uuid,p_conversation uuid,p_expected integer,
    p_question text,p_language text,p_sources uuid[]
) returns jsonb language plpgsql security definer set search_path='' as $$
declare
    control pilot_private.inference_control:=pilot_private.usage_control(p_worker);
    hold pilot_private.inference_requests;
    quote record;
    n integer:=0;
    response jsonb;
    refs jsonb;
    answer text:='From the published university sources:';
begin
    perform pilot_private.usage_expire(clock_timestamp());
    select * into hold from pilot_private.inference_requests r
      where r.id=p_id and r.owner_id=auth.uid() and r.university_id=p_university for update;
    if not control.enabled or hold.failure='inference_disabled' then
        return jsonb_build_object('error','inference_disabled');
    end if;
    if hold.id is null or hold.state<>'active' or hold.expires_at<=clock_timestamp() then
        return jsonb_build_object('error','reservation_expired');
    end if;
    if pilot_private.active_role(p_university) is distinct from 'student'
        or not pilot_private.lock_chat_membership(p_university) then
        return jsonb_build_object('error','forbidden');
    end if;
    if p_conversation is null or hold.target_conversation is distinct from p_conversation
        or p_language is distinct from 'en' or coalesce(cardinality(p_sources),0) not between 1 and 6
        or (select count(distinct s) from unnest(p_sources) s)<>cardinality(p_sources)
        or exists(select from pilot_private.inference_dispatches where reservation_id=p_id) then
        return jsonb_build_object('error','invalid_input');
    end if;
    if not pilot_private.commercial_hold_current(hold,clock_timestamp()) then
        return jsonb_build_object('error','subscription_changed');
    end if;
    if not pilot_private.lock_chat_sources(p_university,p_sources) then
        return jsonb_build_object('error','source_changed');
    end if;
    for quote in
        select c.id,k.manifest::jsonb->>'kind' kind,part.entry->>'text' wording
        from unnest(p_sources) with ordinality requested(id,position)
        join public.pilot_source_chunks c on c.id=requested.id and c.university_id=p_university
        join pilot_private.knowledge_versions k using(university_id,document_id,version)
        cross join lateral jsonb_array_elements(k.manifest::jsonb->'chunks') part(entry)
        where part.entry->>'id'=c.id::text
          and pilot_private.academic_source_allowed(c.university_id,c.document_id,c.version)
          and pilot_private.knowledge_version_current(c.university_id,c.document_id,c.version,clock_timestamp())
        order by requested.position
    loop
        if quote.kind not in ('image','pdf','instruction') or length(quote.wording) not between 8 and 1350
           or quote.wording ~* '(@|https?://|[0-9][0-9 ()+-]{6,21}[0-9]|head[s]? of programme[s]?|official contact[s]?)' then
            return jsonb_build_object('error','invalid_input');
        end if;
        n:=n+1;
        answer:=answer||E'\n\n'||btrim(quote.wording)||' ['||n::text||']';
    end loop;
    if n<>cardinality(p_sources) or octet_length(answer)>8400 then
        return jsonb_build_object('error','source_changed');
    end if;
    if clock_timestamp()>=hold.expires_at then return jsonb_build_object('error','reservation_expired'); end if;
    response:=pilot_private.pilot_append_turn(p_university,p_conversation,p_expected,p_question,
        p_language,'answered',p_sources,p_sources);
    if response?'error' then return response; end if;
    refs:=public.pilot_knowledge_archive(p_university,p_conversation,array[(response->>'revision')::integer],null,false)->'references';
    if jsonb_typeof(refs) is distinct from 'array' or jsonb_array_length(refs)<>n
        or exists(select from jsonb_array_elements(refs) r where r->'historical' is distinct from 'false'::jsonb)
        or (select array_agg((r->>'id')::uuid order by (r->>'position')::int)
            from jsonb_array_elements(refs) r) is distinct from p_sources then
        raise sqlstate 'UFD01' using message='Current source changed during settlement';
    end if;
    insert into pilot_private.final_answers(university_id,owner_id,conversation_id,turn,text)
        values(p_university,auth.uid(),p_conversation,(response->>'revision')::integer,answer);
    update pilot_private.inference_requests set state='completed',answer_credit=false,
        result_conversation=p_conversation,result_turn=(response->>'revision')::integer,
        result_review='published_evidence',evidence=p_sources where id=p_id;
    return response||jsonb_build_object('references',refs,'answer',answer,'review','published_evidence');
exception when sqlstate 'UFD01' then return jsonb_build_object('error','source_changed');
    when sqlstate 'UFC01' then return jsonb_build_object('error','subscription_changed');
end $$;
revoke all on function public.pilot_usage_finish_local_evidence(uuid,text,uuid,uuid,integer,text,text,uuid[])
    from public,anon,authenticated,service_role;
grant execute on function public.pilot_usage_finish_local_evidence(uuid,text,uuid,uuid,integer,text,text,uuid[])
    to authenticated;
notify pgrst, 'reload schema';
commit;
