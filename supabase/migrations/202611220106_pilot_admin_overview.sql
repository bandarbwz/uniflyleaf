begin;

create table pilot_private.dashboard_access (
    university_id uuid not null,
    user_id uuid not null,
    access_kind text not null check (access_kind in ('owner', 'overview_read')),
    primary key (university_id, user_id),
    foreign key (university_id, user_id)
        references public.pilot_memberships(university_id, user_id) on delete cascade
);
alter table pilot_private.dashboard_access enable row level security;
revoke all on pilot_private.dashboard_access from public, anon, authenticated, service_role;

create function public.pilot_admin_overview(p_university uuid)
returns jsonb language plpgsql stable security definer set search_path = '' as $$
declare
    now_at timestamptz := statement_timestamp();
    today date := pilot_private.usage_day(now_at);
    summary jsonb;
begin
    if pilot_private.active_role(p_university) is distinct from 'university_admin'
        or not exists (
            select 1 from pilot_private.dashboard_access
            where university_id = p_university and user_id = auth.uid()
        )
    then
        return jsonb_build_object('error', 'forbidden');
    end if;

    -- Completed reservations verify admission and exclude technical failures.
    -- An evidence gap is counted only while its explicitly classified turn is retained.
    with outcomes as (
        select r.usage_day,
            count(*) filter (where r.answer_credit) as answered,
            count(*) filter (where t.status = 'missing_evidence') as unanswered
        from pilot_private.inference_requests r
        left join public.pilot_turns t
            on (t.university_id, t.owner_id, t.conversation_id, t.turn)
                = (r.university_id, r.owner_id, r.result_conversation, r.result_turn)
            and not r.answer_credit
        where r.university_id = p_university and r.state = 'completed'
            and r.usage_day between today - 6 and today
        group by r.usage_day
    ), days as (
        select today - 6 + offset_day as day,
            coalesce(answered, 0) as answered,
            coalesce(unanswered, 0) as unanswered
        from generate_series(0, 6) offsets(offset_day)
        left join outcomes on usage_day = today - 6 + offset_day
    )
    select jsonb_build_object(
        'university', (select display_name from public.pilot_universities where id = p_university),
        'credit_balance', null,
        'active_students', (select active from pilot_private.seats(p_university, 'student', now_at)),
        'answered', sum(answered),
        'unanswered', sum(unanswered),
        'activity', jsonb_agg(jsonb_build_object(
            'day', day, 'answered', answered, 'unanswered', unanswered
        ) order by day)
    ) into summary from days;
    return summary;
end $$;

revoke all on function public.pilot_admin_overview(uuid) from public, anon, authenticated, service_role;
grant execute on function public.pilot_admin_overview(uuid) to authenticated;

commit;
