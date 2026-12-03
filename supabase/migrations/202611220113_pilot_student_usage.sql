begin;

create table pilot_private.student_usage_limits (
    university_id uuid not null references public.pilot_universities(id),
    user_id uuid,
    limits jsonb not null,
    unique nulls not distinct (university_id,user_id),
    foreign key (university_id,user_id)
      references public.pilot_memberships(university_id,user_id) on delete cascade
);
alter table pilot_private.student_usage_limits enable row level security;
revoke all on pilot_private.student_usage_limits from public,anon,authenticated,service_role;

alter table pilot_private.inference_requests
    add column target_conversation uuid,
    add column question_charged boolean not null default false;
create index inference_requests_student_tenant_time on pilot_private.inference_requests(university_id,owner_id,admitted_at);

-- Derive historical charges only when the persisted outcome proves it was a
-- substantive question. Provider failures and ambiguous historical rows remain free.
update pilot_private.inference_requests r set question_charged=true
from public.pilot_turns t where (t.university_id,t.owner_id,t.conversation_id,t.turn)=
    (r.university_id,r.owner_id,r.result_conversation,r.result_turn)
    and r.state='completed' and t.status in ('answered','missing_evidence','source_conflict','academic_context_required');

create function pilot_private.student_settlement() returns trigger
language plpgsql set search_path='' as $$
begin
    if new.state='completed' and old.state is distinct from 'completed' then
        if new.target_conversation is not null and new.result_conversation is distinct from new.target_conversation then
            raise sqlstate 'PT409' using message='Reservation conversation does not match';
        end if;
        new.question_charged:=exists(select 1 from public.pilot_turns t
            where (t.university_id,t.owner_id,t.conversation_id,t.turn)=
                  (new.university_id,new.owner_id,new.result_conversation,new.result_turn)
            and t.status in ('answered','missing_evidence','source_conflict','academic_context_required'));
    end if;
    return new;
end $$;
create trigger pilot_student_settlement before update of state on pilot_private.inference_requests
    for each row execute function pilot_private.student_settlement();

create function pilot_private.student_usage_windows(p_at timestamptz)
returns table (period text, starts_at timestamptz, resets_at timestamptz)
language sql stable set search_path='' as $$
    select distinct_period.kind,
       date_trunc(distinct_period.kind,p_at at time zone 'Asia/Kuala_Lumpur') at time zone 'Asia/Kuala_Lumpur',
       (date_trunc(distinct_period.kind,p_at at time zone 'Asia/Kuala_Lumpur')+distinct_period.span)
           at time zone 'Asia/Kuala_Lumpur'
    from (values ('day',interval '1 day'),('week',interval '1 week'),('month',interval '1 month'))
         distinct_period(kind,span)
$$;

create function pilot_private.student_usage_policy(p_university uuid,p_user uuid)
returns jsonb language sql stable set search_path='' as $$
    select jsonb_build_object('configured',d.limits is not null or i.limits is not null,
         'defaults',coalesce(d.limits,'{}'),'overrides',coalesce(i.limits,'{}'),
         'effective',jsonb_build_object(
            'questions_day',coalesce(l.daily,c.student_daily),'questions_week',null,'questions_month',null,
            'conversations_day',null,'conversations_week',null,'conversations_month',null)
            ||coalesce(d.limits,'{}')||coalesce(i.limits,'{}'),'timezone','Asia/Kuala_Lumpur')
    from pilot_private.inference_control c
    left join pilot_private.inference_student_limits l on l.owner_id=p_user
    left join pilot_private.student_usage_limits d on d.university_id=p_university and d.user_id is null
    left join pilot_private.student_usage_limits i on (i.university_id,i.user_id)=(p_university,p_user)
$$;

create function pilot_private.student_usage_counts(p_university uuid,p_user uuid,p_at timestamptz,p_conversation uuid)
returns table (period text,resets_at timestamptz,questions bigint,conversations bigint,counted boolean)
language sql stable set search_path='' as $$
    select w.period,w.resets_at,count(r.id),count(distinct coalesce(r.target_conversation,r.result_conversation,r.id)),
           coalesce(bool_or(p_conversation=coalesce(r.target_conversation,r.result_conversation)),false)
    from pilot_private.student_usage_windows(p_at) w
    left join pilot_private.inference_requests r on r.university_id=p_university and r.owner_id=p_user
       and r.admitted_at>=w.starts_at and r.admitted_at<w.resets_at
       and ((r.state='completed' and r.question_charged) or (r.state in ('active','queued') and r.expires_at>p_at))
    group by w.period,w.resets_at
$$;

create function pilot_private.student_usage_snapshot(p_university uuid,p_user uuid)
returns jsonb language sql stable set search_path='' as $$
    select pilot_private.student_usage_policy(p_university,p_user)||jsonb_build_object('periods',
        case when p_user is null then '{}'::jsonb else (
            select jsonb_object_agg(period,jsonb_build_object('questions',questions,'conversations',conversations,'resets_at',resets_at))
            from pilot_private.student_usage_counts(p_university,p_user,statement_timestamp(),null)
        ) end)
$$;

create function pilot_private.student_usage_block(p_university uuid,p_user uuid,p_at timestamptz,
    p_conversation uuid,p_limits jsonb) returns jsonb
language plpgsql stable set search_path='' as $$
declare usage record; allowed integer;
begin
    for usage in select * from pilot_private.student_usage_counts(p_university,p_user,p_at,p_conversation)
        order by resets_at,period loop
        allowed:=(p_limits->>('questions_'||usage.period))::integer;
        if allowed is not null and usage.questions>=allowed then
            return jsonb_build_object('error','question_quota','period',usage.period,
                'retry_after',pilot_private.usage_retry(p_at,usage.resets_at));
        end if;
        allowed:=(p_limits->>('conversations_'||usage.period))::integer;
        if allowed is not null and usage.conversations>=allowed and not usage.counted then
            return jsonb_build_object('error','conversation_quota','period',usage.period,
                'retry_after',pilot_private.usage_retry(p_at,usage.resets_at));
        end if;
    end loop;
    return null;
end $$;

create function public.pilot_student_limits(p_university uuid,p_student uuid)
returns jsonb language plpgsql stable security definer set search_path='' as $$
begin
    if not pilot_private.student_permission(p_university,'student_limits') then return jsonb_build_object('error','forbidden'); end if;
    if p_student is not null and not exists(select 1 from public.pilot_memberships
        where (university_id,user_id)=(p_university,p_student) and role='student') then
        return jsonb_build_object('error','membership_unavailable');
    end if;
    return pilot_private.student_usage_snapshot(p_university,p_student);
end $$;

create function public.pilot_student_limits_save(p_university uuid,p_student uuid,p_limits jsonb)
returns jsonb language plpgsql security definer set search_path='' as $$
declare previous jsonb;
begin
    if not pilot_private.student_permission(p_university,'student_limits') then return jsonb_build_object('error','forbidden'); end if;
    -- Updates race with admission on the same tuple and never reset the ledger.
    update pilot_private.inference_control set singleton=true where singleton;
    if not found or not pilot_private.student_admin_lock(p_university,'student_limits') then
        return jsonb_build_object('error','forbidden');
    end if;
    if coalesce(jsonb_typeof(p_limits),'')<>'object' or p_limits-array[
        'questions_day','questions_week','questions_month','conversations_day','conversations_week','conversations_month']<>'{}'::jsonb then
        return jsonb_build_object('error','invalid_input');
    end if;
    if exists(select 1 from jsonb_each(p_limits) p where p.value<>'null'::jsonb
        and p.value::text !~ '^(0|[1-9][0-9]{0,3}|10000)$') then return jsonb_build_object('error','invalid_input'); end if;
    if p_student is not null then
        perform 1 from public.pilot_memberships where (university_id,user_id)=(p_university,p_student) and role='student' for share;
        if not found then return jsonb_build_object('error','membership_unavailable'); end if;
    end if;
    select limits into previous from pilot_private.student_usage_limits
        where university_id=p_university and user_id is not distinct from p_student;
    if p_student is not null and p_limits='{}'::jsonb then
        delete from pilot_private.student_usage_limits where (university_id,user_id)=(p_university,p_student);
    else
        insert into pilot_private.student_usage_limits values(p_university,p_student,p_limits)
        on conflict (university_id,user_id) do update set limits=excluded.limits;
    end if;
    perform pilot_private.student_audit(p_university,p_student,'usage_limits_changed',
        jsonb_build_object('before',previous,'after',p_limits));
    return pilot_private.student_usage_snapshot(p_university,p_student);
end $$;
-- The original admission transaction owns both provider safeguards and student holds.
create function pilot_private.reserve_student_question(p_university uuid,p_worker text,p_key uuid,p_fingerprint text,
    p_conversation uuid,p_bind boolean)
returns jsonb language plpgsql security definer set search_path='' as $$
declare
    control pilot_private.inference_control:=pilot_private.usage_control(p_worker);
    now_at timestamptz:=clock_timestamp();
    day_at date:=pilot_private.usage_day(now_at);
    reset_at timestamptz:=pilot_private.usage_reset(day_at);
    owner uuid:=auth.uid();
    existing pilot_private.inference_requests;
    pinned_content text;
    local_limits pilot_private.inference_university_limits;
    budget pilot_private.inference_provider_limits;
    stats record;
    student_limit integer;
    groq_plan integer;
    gemini_plan integer;
    active_count integer;
    queue_count integer;
    queueing boolean;
    start_retry integer;
    student_policy jsonb;
    blocked jsonb;
    target uuid;
begin
    if p_fingerprint is null or p_fingerprint !~ '^[0-9a-f]{64}$' or p_key is null then
        return jsonb_build_object('error','invalid_input');
    end if;
    if not pilot_private.lock_chat_membership(p_university) then
        return jsonb_build_object('error','forbidden');
    end if;
    now_at:=clock_timestamp();
    day_at:=pilot_private.usage_day(now_at);
    reset_at:=pilot_private.usage_reset(day_at);
    perform pilot_private.usage_expire(now_at);
    select * into existing from pilot_private.inference_requests
    where owner_id=owner and university_id=p_university and request_key=p_key;
    if found then
        if existing.fingerprint<>p_fingerprint then return jsonb_build_object('error','idempotency_conflict'); end if;
        if existing.state='completed' then
            if not pilot_private.lock_chat_sources(p_university,existing.evidence) then
                return jsonb_build_object('error','source_changed');
            end if;
            return jsonb_build_object('state','replay','conversation_id',existing.result_conversation,
                'turn',existing.result_turn,'review',existing.result_review,'evidence',existing.evidence);
        end if;
        if existing.state in ('active','queued') then
            return jsonb_build_object('error','in_progress','retry_after',1);
        end if;
        return jsonb_build_object('error',coalesce(existing.failure,'reservation_expired'));
    end if;
    delete from pilot_private.inference_keys where created_at<=now_at-interval '48 hours';
    select fingerprint into pinned_content from pilot_private.inference_keys
    where owner_id=owner and university_id=p_university and request_key=p_key;
    if found and pinned_content<>p_fingerprint then
        return jsonb_build_object('error','idempotency_conflict');
    end if;
    if not found then
        if (select count(*) from pilot_private.inference_keys where owner_id=owner
            and created_at>=pilot_private.usage_reset(day_at-1))>=128 then
            return jsonb_build_object('error','request_key_limit','retry_after',pilot_private.usage_retry(now_at,reset_at));
        end if;
        insert into pilot_private.inference_keys values(owner,p_university,p_key,p_fingerprint,now_at);
    end if;
    if not control.enabled then return jsonb_build_object('error','inference_disabled'); end if;
    student_policy:=pilot_private.student_usage_policy(p_university,owner);
    if p_bind then
        if p_conversation is not null and not exists (
            select 1 from public.pilot_conversations where (university_id,owner_id,id)=(p_university,owner,p_conversation)
        ) then return jsonb_build_object('error','conversation_unavailable'); end if;
        target:=coalesce(p_conversation,gen_random_uuid());
    end if;
    if pilot_private.active_role(p_university)='student' and (student_policy->>'configured')::boolean then
        if not p_bind then return jsonb_build_object('error','invalid_input'); end if;
        blocked:=pilot_private.student_usage_block(p_university,owner,now_at,target,student_policy->'effective');
        if blocked is not null then return blocked; end if;
    else
        select coalesce((select daily from pilot_private.inference_student_limits where owner_id=owner),
            control.student_daily) into student_limit;
        if pilot_private.usage_credits(owner,day_at,now_at)>=student_limit then
            return jsonb_build_object('error','student_quota','retry_after',pilot_private.usage_retry(now_at,reset_at));
        end if;
    end if;
    select * into local_limits from pilot_private.inference_university_limits where university_id=p_university;
    select * into stats from pilot_private.usage_attempts(p_university,now_at,day_at);
    if stats.daily>=coalesce(local_limits.daily,10) then
        return jsonb_build_object('error','university_quota','retry_after',pilot_private.usage_retry(now_at,reset_at));
    end if;
    if stats.rolling>=coalesce(local_limits.rolling,300) then
        return jsonb_build_object('error','university_rolling_quota','retry_after',
            case when stats.rolling=coalesce(local_limits.rolling,300) and stats.oldest is not null
                then pilot_private.usage_retry(now_at,stats.oldest+interval '720 hours') end);
    end if;
    select * into stats from pilot_private.usage_attempts(null,now_at,day_at);
    if stats.daily>=control.platform_daily then
        return jsonb_build_object('error','platform_quota','retry_after',pilot_private.usage_retry(now_at,reset_at));
    end if;
    if stats.rolling>=control.platform_rolling then
        return jsonb_build_object('error','platform_rolling_quota','retry_after',
            case when stats.rolling=control.platform_rolling and stats.oldest is not null
                then pilot_private.usage_retry(now_at,stats.oldest+interval '720 hours') end);
    end if;
    for budget in select * from pilot_private.inference_provider_limits order by provider loop
        select * into stats from pilot_private.usage_provider(budget.provider,day_at,now_at);
        if stats.requests>=budget.daily_requests or stats.tokens+budget.reserved_tokens>budget.daily_tokens then
            return jsonb_build_object('error',budget.provider||'_budget',
                'retry_after',pilot_private.usage_retry(now_at,reset_at));
        end if;
        if budget.provider='groq' then groq_plan:=budget.reserved_tokens;
        else gemini_plan:=budget.reserved_tokens; end if;
    end loop;
    if groq_plan is null or gemini_plan is null then return jsonb_build_object('error','inference_disabled'); end if;
    start_retry:=pilot_private.usage_start_retry(now_at,control.starts_per_minute);
    if start_retry>0 then return jsonb_build_object('error','dispatch_rate','retry_after',start_retry); end if;
    active_count:=pilot_private.usage_active_count(now_at);
    select count(*) into queue_count from pilot_private.inference_requests where state='queued' and expires_at>now_at;
    queueing:=active_count>=control.active_limit or queue_count>0;
    if queueing and queue_count>=control.waiting_limit then
        return jsonb_build_object('error','capacity_busy','retry_after',1);
    end if;
    insert into pilot_private.inference_requests(university_id,owner_id,request_key,fingerprint,state,
        admitted_at,usage_day,expires_at,groq_tokens,gemini_tokens,target_conversation)
    values(p_university,owner,p_key,p_fingerprint,case when queueing then 'queued' else 'active' end,now_at,day_at,
        least(reset_at,now_at+make_interval(secs=>case when queueing then control.queue_seconds else control.lease_seconds end)),
        groq_plan,gemini_plan,target) returning * into existing;
    return jsonb_build_object('state',existing.state,'id',existing.id,'expires_at',existing.expires_at)
        ||case when p_bind then jsonb_build_object('conversation_id',target) else '{}'::jsonb end;
end $$;


create or replace function public.pilot_usage_reserve(p_university uuid,p_worker text,p_key uuid,p_fingerprint text)
returns jsonb language sql security definer set search_path='' as $$
    select pilot_private.reserve_student_question(p_university,p_worker,p_key,p_fingerprint,null,false)
$$;
create function public.pilot_usage_reserve_chat(p_university uuid,p_worker text,p_key uuid,p_fingerprint text,p_conversation uuid)
returns jsonb language sql security definer set search_path='' as $$
    select pilot_private.reserve_student_question(p_university,p_worker,p_key,p_fingerprint,p_conversation,true)
$$;

alter function public.pilot_usage_status(uuid,boolean) set schema pilot_private;
revoke all on function pilot_private.pilot_usage_status(uuid,boolean) from public,anon,authenticated,service_role;
create function public.pilot_usage_status(p_university uuid,p_admin boolean default false)
returns jsonb language plpgsql stable security definer set search_path='' as $$
declare result jsonb; usage jsonb; maximum integer;
begin
    result:=pilot_private.pilot_usage_status(p_university,p_admin);
    if p_admin or result?'error' or pilot_private.active_role(p_university) is distinct from 'student' then
        return result;
    end if;
    usage:=pilot_private.student_usage_snapshot(p_university,auth.uid());
    if not coalesce((usage->>'configured')::boolean,false) then return result; end if;
    maximum:=(usage#>>'{effective,questions_day}')::integer;
    return result||jsonb_build_object('daily_allowance',maximum,'remaining',
        case when maximum is not null then greatest(0,maximum-(usage#>>'{periods,day,questions}')::integer) end,
        'student_limits',usage);
end $$;

revoke all on function pilot_private.student_settlement(),pilot_private.student_usage_windows(timestamptz),
    pilot_private.student_usage_policy(uuid,uuid),pilot_private.student_usage_counts(uuid,uuid,timestamptz,uuid),
    pilot_private.student_usage_snapshot(uuid,uuid),pilot_private.student_usage_block(uuid,uuid,timestamptz,uuid,jsonb),
    pilot_private.reserve_student_question(uuid,text,uuid,text,uuid,boolean)
    from public,anon,authenticated,service_role;
revoke all on function public.pilot_student_limits(uuid,uuid),public.pilot_student_limits_save(uuid,uuid,jsonb),
    public.pilot_usage_reserve_chat(uuid,text,uuid,text,uuid),public.pilot_usage_status(uuid,boolean)
    from public,anon,authenticated,service_role;
grant execute on function public.pilot_student_limits(uuid,uuid),public.pilot_student_limits_save(uuid,uuid,jsonb),
    public.pilot_usage_reserve_chat(uuid,text,uuid,text,uuid),public.pilot_usage_status(uuid,boolean) to authenticated;
commit;
