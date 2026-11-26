begin;

-- A clarification starts its owned conversation but does not use a final
-- question allowance or a university answer credit. Operational admission,
-- abuse limits, and the commercial reserve/release audit remain unchanged.
create or replace function pilot_private.student_settlement() returns trigger
language plpgsql set search_path='' as $$
begin
    if new.state='completed' and old.state is distinct from 'completed' then
        if new.target_conversation is not null and new.result_conversation is distinct from new.target_conversation then
            raise sqlstate 'PT409' using message='Reservation conversation does not match';
        end if;
        new.question_charged:=exists(select 1 from public.pilot_turns t
            where (t.university_id,t.owner_id,t.conversation_id,t.turn)=
                  (new.university_id,new.owner_id,new.result_conversation,new.result_turn)
            and t.status in ('answered','missing_evidence','source_conflict'));
    end if;
    return new;
end $$;

create or replace function pilot_private.student_usage_counts(p_university uuid,p_user uuid,p_at timestamptz,p_conversation uuid)
returns table (period text,resets_at timestamptz,questions bigint,conversations bigint,counted boolean)
language sql stable set search_path='' as $$
    select w.period,w.resets_at,
           count(r.id) filter(where r.state <> 'completed' or r.question_charged),
           count(distinct coalesce(r.target_conversation,r.result_conversation,r.id)),
           coalesce(bool_or(p_conversation=coalesce(r.target_conversation,r.result_conversation)),false)
    from pilot_private.student_usage_windows(p_at) w
    left join pilot_private.inference_requests r on r.university_id=p_university and r.owner_id=p_user
       and r.admitted_at>=w.starts_at and r.admitted_at<w.resets_at
       and ((r.state='completed' and (r.question_charged or exists(
            select 1 from public.pilot_turns t
             where (t.university_id,t.owner_id,t.conversation_id,t.turn)=
                (r.university_id,r.owner_id,r.result_conversation,r.result_turn)
                  and t.status='academic_context_required'
        ))) or (r.state in ('active','queued') and r.expires_at>p_at))
    group by w.period,w.resets_at
$$;

commit;
