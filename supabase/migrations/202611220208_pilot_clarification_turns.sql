begin;

-- A pending question keeps its first turn as the root throughout its clarification.
-- Existing rows can still be read even if their original reason was never recorded.
alter table public.pilot_turns
    add column clarification_reason text,
    add column clarification_origin_turn integer,
    add check (clarification_reason is null or
        (status='academic_context_required' and clarification_origin_turn is not null
         and clarification_reason in ('programme','programme_ambiguous','student_audience','audience_confirmation'))),
    add check (clarification_origin_turn is null or clarification_origin_turn between 1 and turn),
    add foreign key (university_id,owner_id,conversation_id,clarification_origin_turn)
        references public.pilot_turns(university_id,owner_id,conversation_id,turn);

create function public.pilot_usage_finish_context(
    p_university uuid,p_worker text,p_id uuid,p_conversation uuid,p_expected integer,p_question text,p_language text,
    p_status text,p_evidence uuid[],p_citations uuid[],p_review text,p_final_answer text,
    p_reason text,p_origin_turn integer,p_no_eligible_knowledge boolean
) returns jsonb language plpgsql security definer set search_path='' as $$
declare result jsonb; revision integer;
begin
    -- Serialize validation with dispatch and settlement on the same existing worker fence.
    perform pilot_private.usage_control(p_worker);
    if pilot_private.active_role(p_university) is null then return jsonb_build_object('error','forbidden'); end if;
    if p_no_eligible_knowledge is null or p_status is null or p_expected is null or p_expected<0
       or (p_origin_turn is not null and p_origin_turn not between 1 and p_expected)
       or (p_reason is not null and p_reason not in ('programme','programme_ambiguous','student_audience','audience_confirmation'))
       or ((p_status='academic_context_required') <> (p_reason is not null))
       or (p_reason is null and p_origin_turn is null)
       or (p_reason is not null and (p_final_answer is not null or p_evidence is distinct from '{}'::uuid[]
            or p_citations is distinct from '{}'::uuid[] or p_review is distinct from 'none' or exists(
                select from pilot_private.inference_dispatches d join pilot_private.inference_requests r
                  on r.id=d.reservation_id where r.id=p_id and r.university_id=p_university and r.owner_id=auth.uid())))
       or (p_no_eligible_knowledge and (p_status<>'missing_evidence' or p_final_answer is not null
            or p_evidence is distinct from '{}'::uuid[] or p_citations is distinct from '{}'::uuid[] or p_review is distinct from 'none')) then
        return jsonb_build_object('error','invalid_input');
    end if;

    -- Only the most recent pending step of this student's conversation can be continued.
    -- Legacy pending turns can become roots without rewriting history.
    if p_origin_turn is not null and not exists(
        select from public.pilot_turns previous
        join public.pilot_turns root on (root.university_id,root.owner_id,root.conversation_id,root.turn)=
            (previous.university_id,previous.owner_id,previous.conversation_id,p_origin_turn)
        where (previous.university_id,previous.owner_id,previous.conversation_id,previous.turn)=
            (p_university,auth.uid(),p_conversation,p_expected)
          and previous.status='academic_context_required' and root.status='academic_context_required'
          and coalesce(previous.clarification_origin_turn,previous.turn)=root.turn
          and coalesce(root.clarification_origin_turn,root.turn)=root.turn
    ) then return jsonb_build_object('error','conversation_changed'); end if;

    if p_no_eligible_knowledge then
        result:=public.pilot_usage_finish_without_knowledge(p_university,p_worker,p_id,p_conversation,
            p_expected,p_question,p_language);
    else
        result:=pilot_private.finish_platform_answer(p_university,p_worker,p_id,p_conversation,p_expected,
            p_question,p_language,p_status,p_evidence,p_citations,p_review,p_final_answer);
    end if;
    if result?'error' then return result; end if;
    revision:=(result->>'revision')::integer;
    update public.pilot_turns set clarification_reason=p_reason,
        clarification_origin_turn=coalesce(p_origin_turn,revision)
    where (university_id,owner_id,conversation_id,turn)=(p_university,auth.uid(),p_conversation,revision);
    if not found then raise sqlstate 'PT409' using message='Clarification turn changed during settlement'; end if;
    return result;
end $$;

revoke all on function public.pilot_usage_finish_context(uuid,text,uuid,uuid,integer,text,text,text,uuid[],uuid[],text,text,text,integer,boolean)
    from public,anon,authenticated,service_role;
grant execute on function public.pilot_usage_finish_context(uuid,text,uuid,uuid,integer,text,text,text,uuid[],uuid[],text,text,text,integer,boolean)
    to authenticated;

commit;
