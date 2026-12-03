begin;

-- Delete only the authenticated student's conversation and its private content.
-- Accounting is intentionally not linked by a cascading FK: deleting chat history
-- must never erase an admitted attempt, refund a credit, or undo provider usage.
create function public.pilot_delete_conversation(p_university uuid, p_conversation uuid)
returns jsonb
language plpgsql security definer set search_path='' as $$
declare actor uuid:=auth.uid();
begin
    if p_conversation is null then return jsonb_build_object('error','invalid_input'); end if;
    if actor is null or pilot_private.active_role(p_university) is distinct from 'student'
        or not pilot_private.lock_chat_membership(p_university)
        or pilot_private.active_role(p_university) is distinct from 'student' then
        return jsonb_build_object('error','forbidden');
    end if;
    perform 1 from public.pilot_conversations
        where (university_id,owner_id,id)=(p_university,actor,p_conversation)
        for update;
    if not found then return jsonb_build_object('error','not_found'); end if;

    -- The account fence is shared with reserve/settlement. Don’t delete from
    -- another tab while a queued/active continuation can still append a turn.
    if exists (
        select 1 from pilot_private.inference_requests r
        where (r.university_id,r.owner_id,r.target_conversation)=(p_university,actor,p_conversation)
            and r.state in ('queued','active') and r.expires_at>clock_timestamp()
    ) then
        return jsonb_build_object('error','conversation_changed');
    end if;
    delete from public.pilot_conversations
        where (university_id,owner_id,id)=(p_university,actor,p_conversation);
    return jsonb_build_object('deleted',p_conversation);
end;
$$;

revoke all on function public.pilot_delete_conversation(uuid,uuid)
    from public,anon,authenticated,service_role;
grant execute on function public.pilot_delete_conversation(uuid,uuid) to authenticated;

commit;
