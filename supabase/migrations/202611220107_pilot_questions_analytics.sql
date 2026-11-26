begin;

alter table pilot_private.inference_requests
    add column no_eligible_knowledge boolean not null default false,
    add unique (university_id, id),
    add check (not no_eligible_knowledge or (state = 'completed' and not answer_credit));
create index pilot_analytics_admissions on pilot_private.inference_requests (university_id, usage_day, admitted_at, id);

create table pilot_private.analytics_permissions (
    university_id uuid not null,
    user_id uuid not null,
    permission text not null check (permission in ('analytics_read', 'knowledge_draft_create')),
    primary key (university_id, user_id, permission),
    foreign key (university_id, user_id)
        references public.pilot_memberships(university_id, user_id) on delete cascade
);

-- A Knowledge Base draft with an analytics origin. Future editor RPCs can use this
-- same ID, title and body after verifying the tenant and draft-edit permission.
create table pilot_private.knowledge_drafts (
    university_id uuid not null,
    id uuid not null default gen_random_uuid(),
    title text not null,
    body text not null default '',
    status text not null default 'draft' check (status = 'draft'),
    origin_request_id uuid,
    origin_reason text check (origin_reason in ('missing_knowledge', 'insufficient_evidence')),
    created_at timestamptz not null default statement_timestamp(),
    primary key (university_id, id),
    unique (university_id, origin_request_id),
    check ((origin_request_id is null) = (origin_reason is null)),
    foreign key (university_id, origin_request_id)
        references pilot_private.inference_requests(university_id, id) on delete cascade
);

alter table pilot_private.analytics_permissions enable row level security;
alter table pilot_private.knowledge_drafts enable row level security;
revoke all on pilot_private.analytics_permissions, pilot_private.knowledge_drafts
    from public, anon, authenticated, service_role;

create function pilot_private.analytics_allowed(p_university uuid, p_permission text)
returns boolean language sql stable set search_path = '' as $$
    select pilot_private.active_role(p_university) is not distinct from 'university_admin'
        and (
            exists (select 1 from pilot_private.dashboard_access
                    where university_id = p_university and user_id = auth.uid() and access_kind = 'owner')
            or exists (select 1 from pilot_private.analytics_permissions
                    where university_id = p_university and user_id = auth.uid() and permission = p_permission)
        )
$$;

-- The caller uses this entry only after its verified retrieval snapshot contains
-- no visible versions or chunks. Recheck visibility after settling the same turn.
create function public.pilot_usage_finish_without_knowledge(
    p_university uuid, p_worker text, p_id uuid, p_conversation uuid,
    p_expected integer, p_question text, p_language text
)
returns jsonb language plpgsql security definer set search_path = '' as $$
declare
    result jsonb;
begin
    result := public.pilot_usage_finish(p_university, p_worker, p_id, p_conversation,
        p_expected, p_question, p_language, 'missing_evidence', '{}', '{}', 'none');
    if result ? 'revision' and not exists (
        select 1 from public.pilot_source_versions v where v.university_id = p_university
            and v.withdrawn_at is null and v.published_at <= statement_timestamp()
    ) then
        update pilot_private.inference_requests set no_eligible_knowledge = true
        where university_id = p_university and owner_id = auth.uid() and id = p_id
            and state = 'completed' and not answer_credit;
    end if;
    return result;
end $$;

-- This projection intentionally has no question text, student identifiers, response
-- language, provider details, conversation IDs, or user-controlled strings.
create function pilot_private.analytics_outcomes(p_university uuid, p_from date, p_to date)
returns table (id uuid, admitted_at timestamptz, day date, outcome text, record_visible boolean)
language sql stable set search_path = '' as $$
    select r.id, r.admitted_at, r.usage_day,
        case
            when r.answer_credit then 'answered'
            when r.state = 'completed' and t.status = 'missing_evidence' then
                case when r.no_eligible_knowledge then 'missing_knowledge' else 'insufficient_evidence' end
            when r.state = 'completed' and t.status = 'source_conflict' then 'source_conflict'
            when r.state = 'completed' and t.status = 'unverified' then 'verification_failed'
            when r.state = 'completed' then 'outcome_unavailable'
            when r.failure in ('provider_timeout', 'provider_unavailable', 'provider_output',
                'provider_input_limit', 'provider_configuration', 'required_review_unavailable') then 'technical_failure'
            when r.state = 'expired' or r.failure = 'reservation_expired'
                or (r.state in ('queued', 'active') and r.expires_at <= statement_timestamp()) then 'expired'
            when r.state = 'failed' then 'other_failure'
            else 'in_progress'
        end,
        r.owner_id is not null and (r.state <> 'completed' or t.turn is not null)
    from pilot_private.inference_requests r
    left join public.pilot_turns t
        on (t.university_id, t.owner_id, t.conversation_id, t.turn)
            = (r.university_id, r.owner_id, r.result_conversation, r.result_turn)
    where r.university_id = p_university and r.usage_day between p_from and p_to
$$;

create function public.pilot_questions_analytics(p_university uuid, p_from date, p_to date,
    p_bucket text, p_status text, p_search text, p_after uuid)
returns jsonb language plpgsql stable security definer set search_path = '' as $$
declare
    result jsonb;
    today date := pilot_private.usage_day(statement_timestamp());
begin
    if not pilot_private.analytics_allowed(p_university, 'analytics_read') then
        return jsonb_build_object('error', 'forbidden');
    end if;
    p_to := coalesce(p_to, today);
    p_from := coalesce(p_from, p_to - 29);
    if not isfinite(p_from) or not isfinite(p_to) or p_from > p_to or p_to > today
        or p_from < p_to - 365
        or p_bucket is null or p_bucket not in ('day', 'week', 'month')
        or p_status is null or p_status not in ('all', 'knowledge_gap', 'answered', 'insufficient_evidence',
            'missing_knowledge', 'technical_failure', 'source_conflict', 'verification_failed',
            'outcome_unavailable', 'expired', 'other_failure', 'in_progress')
        or p_search is null or char_length(p_search) > 80 then
        return jsonb_build_object('error', 'invalid_input');
    end if;
    with outcomes as materialized (
        select * from pilot_private.analytics_outcomes(p_university, p_from, p_to)
    ), buckets as (
        select distinct date_trunc(p_bucket, (p_from + offset_day)::timestamp)::date as period
        from generate_series(0, p_to - p_from) as offsets(offset_day)
    ), activity as (
        select date_trunc(p_bucket, day::timestamp)::date as period, count(*) as received,
            count(*) filter (where outcome = 'answered') as answered
        from outcomes group by 1
    ), attention as (
        select * from outcomes where record_visible and outcome in ('missing_knowledge', 'insufficient_evidence')
        order by admitted_at desc, id desc limit 10
    ), filtered as (
        select * from outcomes where record_visible
          and (p_status = 'all' or p_status = outcome
            or (p_status = 'knowledge_gap' and outcome in ('missing_knowledge', 'insufficient_evidence')))
          and strpos(day::text || ' ' || replace(outcome, '_', ' ')
              || case outcome when 'source_conflict' then ' conflicting sources'
                  when 'expired' then ' request expired' else '' end
              || ' not yet classified question text withheld for privacy', lower(btrim(p_search))) > 0
    ), anchor as (
        select admitted_at, id from filtered where id = p_after
    ), page as (
        select * from filtered as f where p_after is null
            or (f.admitted_at, f.id) < (select a.admitted_at, a.id from anchor a)
        order by admitted_at desc, id desc limit 26
    ), visible_page as (
        select * from page order by admitted_at desc, id desc limit 25
    ), records as (
        select * from visible_page union select * from attention
    ), safe_records as (
        select r.id, jsonb_build_object('id', r.id, 'date', r.day, 'status', r.outcome,
            'draft_id', d.id) as item
        from records r left join pilot_private.knowledge_drafts d
            on d.university_id = p_university and d.origin_request_id = r.id
    )
    select jsonb_build_object(
        'period', jsonb_build_object('from', p_from, 'to', p_to, 'bucket', p_bucket),
        'counts', (select jsonb_build_object('received', count(*),
            'answered', count(*) filter (where outcome = 'answered'),
            'insufficient_evidence', count(*) filter (where outcome = 'insufficient_evidence'),
            'missing_knowledge', count(*) filter (where outcome = 'missing_knowledge'),
            'technical_failure', count(*) filter (where outcome = 'technical_failure')) from outcomes),
        'activity', (select jsonb_agg(jsonb_build_object('date', b.period,
            'received', coalesce(a.received, 0), 'answered', coalesce(a.answered, 0)) order by b.period)
            from buckets b left join activity a using (period)),
        'records', (select coalesce(jsonb_agg(s.item order by v.admitted_at desc, v.id desc), '[]')
            from visible_page v join safe_records s using (id)),
        'attention', (select coalesce(jsonb_agg(s.item order by v.admitted_at desc, v.id desc), '[]')
            from attention v join safe_records s using (id)),
        'next_cursor', (select case when (select count(*) from page) > 25
            then (select id from visible_page order by admitted_at, id limit 1) end),
        'can_create_draft', pilot_private.analytics_allowed(p_university, 'knowledge_draft_create')
    ) into result;
    return result;
end $$;

create function public.pilot_knowledge_draft_from_question(p_university uuid, p_request uuid)
returns jsonb language plpgsql security definer set search_path = '' as $$
declare
    reason text;
    draft uuid;
begin
    if not pilot_private.analytics_allowed(p_university, 'analytics_read')
        or not pilot_private.analytics_allowed(p_university, 'knowledge_draft_create') then
        return jsonb_build_object('error', 'forbidden');
    end if;
    if not pilot_private.lock_chat_membership(p_university) then
        return jsonb_build_object('error', 'forbidden');
    end if;
    perform 1 from pilot_private.dashboard_access
        where university_id = p_university and user_id = auth.uid() for share;
    perform 1 from pilot_private.analytics_permissions
        where university_id = p_university and user_id = auth.uid() order by permission for share;
    if not pilot_private.analytics_allowed(p_university, 'analytics_read')
        or not pilot_private.analytics_allowed(p_university, 'knowledge_draft_create') then
        return jsonb_build_object('error', 'forbidden');
    end if;
    select case when r.no_eligible_knowledge then 'missing_knowledge' else 'insufficient_evidence' end
        into reason
    from pilot_private.inference_requests r
    join public.pilot_turns t on (t.university_id, t.owner_id, t.conversation_id, t.turn)
        = (r.university_id, r.owner_id, r.result_conversation, r.result_turn)
    where r.university_id = p_university and r.id = p_request and r.state = 'completed'
        and t.status = 'missing_evidence'
    for share of r, t;
    if not found then
        return jsonb_build_object('error', 'draft_unavailable');
    end if;
    insert into pilot_private.knowledge_drafts (university_id, title, origin_request_id, origin_reason)
        values (p_university, 'Review university knowledge gap', p_request, reason)
        on conflict (university_id, origin_request_id) do nothing;
    select id into draft from pilot_private.knowledge_drafts
        where university_id = p_university and origin_request_id = p_request;
    return jsonb_build_object('id', draft, 'status', 'draft');
end $$;

revoke all on function pilot_private.analytics_allowed(uuid, text), pilot_private.analytics_outcomes(uuid, date, date)
    from public, anon, authenticated, service_role;
revoke all on function public.pilot_usage_finish_without_knowledge(uuid,text,uuid,uuid,integer,text,text),
    public.pilot_questions_analytics(uuid,date,date,text,text,text,uuid),
    public.pilot_knowledge_draft_from_question(uuid,uuid) from public, anon, authenticated, service_role;
grant execute on function public.pilot_usage_finish_without_knowledge(uuid,text,uuid,uuid,integer,text,text),
    public.pilot_questions_analytics(uuid,date,date,text,text,text,uuid),
    public.pilot_knowledge_draft_from_question(uuid,uuid) to authenticated;

commit;
