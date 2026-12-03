begin;

-- The pilot controls depend on 0101 and 0102. No publication schema is needed.
create table pilot_private.inference_control (
    singleton boolean primary key default true check (singleton),
    enabled boolean not null default false,
    worker_digest bytea check (octet_length(worker_digest)=32),
    student_daily integer not null default 1 check (student_daily between 1 and 100),
    platform_daily integer not null default 10 check (platform_daily between 0 and 10000),
    platform_rolling integer not null default 300 check (platform_rolling between 0 and 300000),
    active_limit integer not null default 1 check (active_limit between 1 and 20),
    waiting_limit integer not null default 1 check (waiting_limit between 0 and 20),
    starts_per_minute integer not null default 2 check (starts_per_minute between 1 and 100),
    queue_seconds integer not null default 8 check (queue_seconds between 1 and 15),
    lease_seconds integer not null default 90 check (lease_seconds between 60 and 180),
    check (not enabled or worker_digest is not null)
);
insert into pilot_private.inference_control default values;

create table pilot_private.inference_university_limits (
    university_id uuid primary key references public.pilot_universities(id),
    daily integer not null check (daily between 0 and 10000),
    rolling integer not null check (rolling between 0 and 300000)
);
create table pilot_private.inference_student_limits (
    owner_id uuid primary key references auth.users(id) on delete cascade,
    daily integer not null check (daily between 1 and 100)
);
create table pilot_private.inference_operator (
    owner_id uuid primary key references auth.users(id) on delete cascade
);
create table pilot_private.inference_provider_limits (
    provider text primary key check(provider in ('groq','gemini')),
    daily_requests integer not null check(daily_requests between 0 and 10000),
    daily_tokens integer not null check(daily_tokens between 0 and 200000000),
    reserved_tokens integer not null default 16384 check(reserved_tokens between 16384 and 32768)
);
insert into pilot_private.inference_provider_limits(provider,daily_requests,daily_tokens)
values ('groq',10,163840),('gemini',10,163840);

-- A key submitted before admission is also bound to its request content.
-- The bounded transient index allows retrying the same request after a quota reset.
create table pilot_private.inference_keys (
    owner_id uuid not null references auth.users(id) on delete cascade,
    university_id uuid not null references public.pilot_universities(id),
    request_key uuid not null,
    fingerprint text not null check(fingerprint ~ '^[0-9a-f]{64}$'),
    created_at timestamptz not null,
    primary key(owner_id,university_id,request_key)
);
create index inference_keys_expiration on pilot_private.inference_keys(created_at);

create table pilot_private.inference_requests (
    id uuid primary key default gen_random_uuid(),
    university_id uuid not null references public.pilot_universities(id),
    owner_id uuid references auth.users(id) on delete set null,
    request_key uuid not null,
    fingerprint text not null check(fingerprint ~ '^[0-9a-f]{64}$'),
    state text not null check(state in ('queued','active','completed','failed','expired')),
    admitted_at timestamptz not null,
    usage_day date not null,
    expires_at timestamptz not null,
    groq_tokens integer not null,
    gemini_tokens integer not null,
    answer_credit boolean not null default false,
    result_conversation uuid,
    result_turn integer,
    result_review text,
    evidence uuid[],
    failure text,
    unique(owner_id,university_id,request_key),
    check ((state='completed')=(result_turn is not null)),
    check (not answer_credit or state='completed')
);
create index inference_requests_time on pilot_private.inference_requests(admitted_at);
create index inference_requests_tenant_time on pilot_private.inference_requests(university_id,admitted_at);
create index inference_requests_student_day on pilot_private.inference_requests(owner_id,usage_day);
create index inference_requests_open on pilot_private.inference_requests(expires_at,state)
    where state in ('active','queued');
create table pilot_private.inference_dispatches (
    reservation_id uuid not null references pilot_private.inference_requests(id) on delete cascade,
    provider text not null check(provider in ('groq','gemini')),
    started_at timestamptz not null,
    reserved_tokens integer not null,
    measured_tokens integer check(measured_tokens>=0),
    reported boolean not null default false,
    primary key(reservation_id,provider)
);
create index inference_dispatch_time on pilot_private.inference_dispatches(provider,started_at);
create index inference_dispatch_starts on pilot_private.inference_dispatches(started_at);

create table pilot_private.inference_limit_requests (
    id uuid primary key default gen_random_uuid(),
    university_id uuid not null references public.pilot_universities(id),
    requested_by uuid references auth.users(id) on delete set null,
    daily integer not null check(daily between 1 and 10000),
    rolling integer not null check(rolling between 1 and 300000),
    created_at timestamptz not null default now(),
    resolved_at timestamptz
);
create unique index inference_one_open_limit_request on pilot_private.inference_limit_requests(university_id)
    where resolved_at is null;

do $$
declare t text;
begin
    foreach t in array array['inference_control','inference_university_limits','inference_student_limits',
        'inference_operator','inference_provider_limits','inference_keys','inference_requests',
        'inference_dispatches','inference_limit_requests'] loop
        execute format('alter table pilot_private.%I enable row level security',t);
        execute format('revoke all on pilot_private.%I from public,anon,authenticated',t);
        if exists(select 1 from pg_roles where rolname='service_role') then
            execute format('revoke all on pilot_private.%I from service_role',t);
        end if;
    end loop;
end $$;

-- A server-only capability on the authenticated request prevents browser RPCs from
-- reserving, dispatching, settling or fabricating successful turns. Keep the caller JWT.
create function pilot_private.usage_control(p_worker text)
returns pilot_private.inference_control language plpgsql set search_path='' as $$
declare control pilot_private.inference_control;
begin
    if auth.uid() is null or length(p_worker) not between 32 and 256 or p_worker is null then
        raise insufficient_privilege using message='Server authorization required';
    end if;
    -- A tuple version also fences stale transactions using repeatable read.
    update pilot_private.inference_control set singleton=true
        where singleton and worker_digest=sha256(convert_to(p_worker,'UTF8')) returning * into control;
    if not found then raise insufficient_privilege using message='Server authorization required'; end if;
    return control;
end $$;

create function pilot_private.usage_day(p_at timestamptz) returns date
language sql stable set search_path='' as $$
    select (p_at at time zone 'Asia/Kuala_Lumpur')::date
$$;
create function pilot_private.usage_reset(p_day date) returns timestamptz
language sql stable set search_path='' as $$
    select (p_day+1)::timestamp at time zone 'Asia/Kuala_Lumpur'
$$;
create function pilot_private.usage_retry(p_now timestamptz,p_at timestamptz) returns integer
language sql immutable set search_path='' as $$
    select greatest(1,ceil(extract(epoch from p_at-p_now))::integer)
$$;
create function pilot_private.usage_expire(p_now timestamptz) returns void
language sql set search_path='' as $$
    update pilot_private.inference_requests set state='expired', failure='reservation_expired'
    where state in ('active','queued') and expires_at<=p_now
$$;
create function pilot_private.usage_attempts(p_university uuid,p_now timestamptz,p_day date)
returns table(daily bigint,rolling bigint,oldest timestamptz)
language sql stable set search_path='' as $$
    select count(*) filter(where usage_day=p_day),count(*),min(admitted_at)
    from pilot_private.inference_requests
    where admitted_at>p_now-interval '720 hours'
      and (p_university is null or university_id=p_university)
$$;
create function pilot_private.usage_credits(p_owner uuid,p_day date,p_now timestamptz) returns bigint
language sql stable set search_path='' as $$
    select count(*) from pilot_private.inference_requests
    where owner_id=p_owner and usage_day=p_day
      and (answer_credit or (state in ('queued','active') and expires_at>p_now))
$$;
create function pilot_private.usage_provider(p_provider text,p_day date,p_now timestamptz)
returns table(requests bigint,tokens bigint)
language sql stable set search_path='' as $$
    select count(*),coalesce(sum(cost),0) from (
        select coalesce(measured_tokens,reserved_tokens) as cost
        from pilot_private.inference_dispatches
        where provider=p_provider
          and started_at>=pilot_private.usage_reset(p_day-1) and started_at<pilot_private.usage_reset(p_day)
        union all
        select case p_provider when 'groq' then r.groq_tokens else r.gemini_tokens end
        from pilot_private.inference_requests r
        where r.usage_day=p_day and r.state in ('active','queued') and r.expires_at>p_now
          and not exists(select 1 from pilot_private.inference_dispatches d
              where d.provider=p_provider and d.reservation_id=r.id)
    ) booked
$$;
create function pilot_private.usage_active_count(p_now timestamptz) returns bigint
language sql stable set search_path='' as $$
    select count(*) from pilot_private.inference_requests r where r.expires_at>p_now
      and (r.state='active' or (r.state='failed' and exists(
          select 1 from pilot_private.inference_dispatches d where d.reservation_id=r.id and not d.reported)))
$$;
create function pilot_private.usage_start_retry(p_now timestamptz,p_limit integer) returns integer
language sql stable set search_path='' as $$
    select case when count(*)>=p_limit then pilot_private.usage_retry(p_now,
        (array_agg(started_at order by started_at desc))[p_limit]+interval '60 seconds') else 0 end
    from pilot_private.inference_dispatches where started_at>p_now-interval '60 seconds'
$$;

create function public.pilot_usage_reserve(p_university uuid,p_worker text,p_key uuid,p_fingerprint text)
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
    select coalesce((select daily from pilot_private.inference_student_limits where owner_id=owner),control.student_daily)
    into student_limit;
    if pilot_private.usage_credits(owner,day_at,now_at)>=student_limit then
        return jsonb_build_object('error','student_quota','retry_after',pilot_private.usage_retry(now_at,reset_at));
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
        admitted_at,usage_day,expires_at,groq_tokens,gemini_tokens)
    values(p_university,owner,p_key,p_fingerprint,case when queueing then 'queued' else 'active' end,now_at,day_at,
        least(reset_at,now_at+make_interval(secs=>case when queueing then control.queue_seconds else control.lease_seconds end)),
        groq_plan,gemini_plan) returning * into existing;
    return jsonb_build_object('state',existing.state,'id',existing.id,'expires_at',existing.expires_at);
end $$;

create function public.pilot_usage_dispatch(p_university uuid,p_worker text,p_id uuid,p_provider text,
    p_evidence uuid[],p_tokens integer)
returns jsonb language plpgsql security definer set search_path='' as $$
declare
    control pilot_private.inference_control:=pilot_private.usage_control(p_worker);
    now_at timestamptz:=clock_timestamp();
    hold pilot_private.inference_requests;
    budget pilot_private.inference_provider_limits;
    stats record;
    retry integer;
    booked integer;
begin
    if not control.enabled then return jsonb_build_object('error','inference_disabled'); end if;
    if not pilot_private.lock_chat_membership(p_university) then return jsonb_build_object('error','forbidden'); end if;
    now_at:=clock_timestamp();
    perform pilot_private.usage_expire(now_at);
    select * into hold from pilot_private.inference_requests
    where id=p_id and owner_id=auth.uid() and university_id=p_university;
    if not found or hold.state not in ('active','queued') then
        return jsonb_build_object('error','reservation_expired');
    end if;
    if hold.state='queued' then
        if pilot_private.usage_active_count(now_at)>=control.active_limit
           or hold.id<>(select id from pilot_private.inference_requests where state='queued' order by admitted_at,id limit 1) then
            return jsonb_build_object('state','queued','expires_at',hold.expires_at);
        end if;
        update pilot_private.inference_requests set state='active',
            expires_at=least(pilot_private.usage_reset(hold.usage_day),now_at+make_interval(secs=>control.lease_seconds))
        where id=hold.id returning * into hold;
    end if;
    if p_provider is null then return jsonb_build_object('state','active'); end if;
    if coalesce(cardinality(p_evidence),0) not between 1 and 6 or p_tokens is null or p_tokens<=0
       or p_provider not in ('groq','gemini') then return jsonb_build_object('error','invalid_input'); end if;
    if not pilot_private.lock_chat_sources(p_university,p_evidence) then
        return jsonb_build_object('error','source_changed');
    end if;
    if exists(select 1 from pilot_private.inference_dispatches where reservation_id=p_id and provider=p_provider) then
        return jsonb_build_object('error','dispatch_conflict');
    end if;
    if pilot_private.active_role(p_university) is null then return jsonb_build_object('error','forbidden'); end if;
    now_at:=clock_timestamp();
    if now_at>=hold.expires_at or pilot_private.usage_day(now_at)<>hold.usage_day then
        return jsonb_build_object('error','reservation_expired');
    end if;
    retry:=pilot_private.usage_start_retry(now_at,control.starts_per_minute);
    if retry>0 then return jsonb_build_object('error','dispatch_rate','retry_after',retry); end if;
    select * into budget from pilot_private.inference_provider_limits where provider=p_provider;
    select * into stats from pilot_private.usage_provider(p_provider,hold.usage_day,now_at);
    booked:=case when p_provider='groq' then hold.groq_tokens else hold.gemini_tokens end;
    if budget.provider is null or p_tokens>booked or stats.requests>budget.daily_requests
       or stats.tokens-booked+p_tokens>budget.daily_tokens then
        return jsonb_build_object('error',p_provider||'_budget','retry_after',
            pilot_private.usage_retry(now_at,pilot_private.usage_reset(hold.usage_day)));
    end if;
    insert into pilot_private.inference_dispatches(reservation_id,provider,started_at,reserved_tokens)
    values(p_id,p_provider,now_at,p_tokens);
    return jsonb_build_object('state','dispatched','not_after',least(hold.expires_at,now_at+interval '5 seconds'));
end $$;

create function public.pilot_usage_provider_result(p_university uuid,p_worker text,p_id uuid,p_provider text,p_actual integer)
returns jsonb language plpgsql security definer set search_path='' as $$
begin
    perform pilot_private.usage_control(p_worker);
    if p_actual<0 or p_actual>10000000 then return jsonb_build_object('error','invalid_input'); end if;
    update pilot_private.inference_dispatches d set measured_tokens=p_actual,reported=true
    where d.reservation_id=p_id and d.provider=p_provider and not d.reported
      and exists(select 1 from pilot_private.inference_requests r
          where r.id=p_id and r.owner_id=auth.uid() and r.university_id=p_university);
    return jsonb_build_object('recorded',found);
end $$;

-- Retire the unmetered Phase 2 answer writer. The old transactional SQL is reused
-- by the worker-authorized settlement function below.
alter function public.pilot_append_turn(uuid,uuid,integer,text,text,text,uuid[],uuid[]) set schema pilot_private;
revoke all on function pilot_private.pilot_append_turn(uuid,uuid,integer,text,text,text,uuid[],uuid[]) from public,anon,authenticated;

create function public.pilot_usage_finish(p_university uuid,p_worker text,p_id uuid,p_conversation uuid,
    p_expected integer,p_question text,p_language text,p_status text,p_evidence uuid[],p_citations uuid[],p_review text)
returns jsonb language plpgsql security definer set search_path='' as $$
declare
    control pilot_private.inference_control:=pilot_private.usage_control(p_worker);
    now_at timestamptz:=clock_timestamp();
    hold pilot_private.inference_requests;
    response jsonb;
begin
    perform pilot_private.usage_expire(now_at);
    select * into hold from pilot_private.inference_requests
      where id=p_id and owner_id=auth.uid() and university_id=p_university;
    if not control.enabled or hold.failure='inference_disabled' then
        return jsonb_build_object('error','inference_disabled');
    end if;
    if hold.id is null or hold.state<>'active' then return jsonb_build_object('error','reservation_expired'); end if;
    if p_review is null or p_review not in ('none','reviewed','review_rejected','optional_review_unavailable',
        'conflict_abstained','conflict_review_unavailable') or (p_status='answered' and
            not exists(select 1 from pilot_private.inference_dispatches where reservation_id=p_id and provider='groq')) then
        return jsonb_build_object('error','invalid_input');
    end if;
    if not pilot_private.lock_chat_membership(p_university) then return jsonb_build_object('error','forbidden'); end if;
    if coalesce(cardinality(p_evidence),-1) not between 0 and 6 then return jsonb_build_object('error','invalid_input'); end if;
    if not pilot_private.lock_chat_sources(p_university,p_evidence) then return jsonb_build_object('error','source_changed'); end if;
    if clock_timestamp()>=hold.expires_at then return jsonb_build_object('error','reservation_expired'); end if;
    response:=pilot_private.pilot_append_turn(p_university,p_conversation,p_expected,p_question,p_language,p_status,p_evidence,p_citations);
    if response ? 'error' then return response; end if;
    if clock_timestamp()>=hold.expires_at then
        raise sqlstate 'PT409' using message='Pilot reservation elapsed during settlement';
    end if;
    update pilot_private.inference_requests set state='completed',answer_credit=(p_status='answered'),
        result_conversation=p_conversation,result_turn=(response->>'revision')::integer,result_review=p_review,evidence=p_evidence
      where id=p_id;
    return response;
end $$;

create function public.pilot_usage_fail(p_university uuid,p_worker text,p_id uuid,p_code text)
returns jsonb language plpgsql security definer set search_path='' as $$
begin
    perform pilot_private.usage_control(p_worker);
    update pilot_private.inference_requests set state='failed',
        failure=case when p_code in ('provider_timeout','provider_unavailable','provider_output','provider_input_limit',
            'provider_configuration','required_review_unavailable','source_changed','forbidden','conversation_changed',
            'dispatch_rate','groq_budget','gemini_budget','inference_disabled','capacity_busy','reservation_expired')
            then p_code else 'inference_failed' end
    where id=p_id and university_id=p_university and owner_id=auth.uid() and state in ('active','queued');
    return jsonb_build_object('released',found);
end $$;

create function public.pilot_usage_status(p_university uuid,p_admin boolean default false)
returns jsonb language plpgsql security definer set search_path='' as $$
declare
    role_name text:=pilot_private.active_role(p_university);
    now_at timestamptz:=clock_timestamp();
    day_at date:=pilot_private.usage_day(now_at);
    caps pilot_private.inference_control;
    limits pilot_private.inference_university_limits;
    stats record;
    platform_stats record;
    allowance integer;
    busy boolean;
    reason text;
begin
    if role_name is null or (p_admin and role_name<>'university_admin') then
        return jsonb_build_object('error','forbidden');
    end if;
    select * into caps from pilot_private.inference_control;
    select * into limits from pilot_private.inference_university_limits where university_id=p_university;
    select * into stats from pilot_private.usage_attempts(p_university,now_at,day_at);
    select * into platform_stats from pilot_private.usage_attempts(null,now_at,day_at);
    busy:=pilot_private.usage_active_count(now_at)>=caps.active_limit;
    allowance:=coalesce((select daily from pilot_private.inference_student_limits where owner_id=auth.uid()),caps.student_daily);
    reason:=case
        when not caps.enabled then 'Generation is paused.'
        when stats.daily>=coalesce(limits.daily,10) or stats.rolling>=coalesce(limits.rolling,300)
          or platform_stats.daily>=caps.platform_daily or platform_stats.rolling>=caps.platform_rolling
            then 'The pilot usage limit has been reached.'
        when exists(select 1 from pilot_private.inference_provider_limits l
            cross join lateral pilot_private.usage_provider(l.provider,day_at,now_at) u
            where u.requests>=l.daily_requests or u.tokens+l.reserved_tokens>l.daily_tokens)
            then 'The answer provider budget is temporarily unavailable.'
        when busy then 'The pilot is processing another request.'
        else null end;
    if p_admin then
        return jsonb_build_object('university_id',p_university,'daily_attempts',stats.daily,'daily_limit',coalesce(limits.daily,10),
            'rolling_attempts',stats.rolling,'rolling_limit',coalesce(limits.rolling,300),'next_reset',pilot_private.usage_reset(day_at),
            'limit_request_pending',exists(select 1 from pilot_private.inference_limit_requests
                where university_id=p_university and resolved_at is null));
    end if;
    return jsonb_build_object('daily_allowance',allowance,
        'remaining',greatest(0,allowance-pilot_private.usage_credits(auth.uid(),day_at,now_at)),
        'next_reset',pilot_private.usage_reset(day_at),'service_available',reason is null or busy and reason='The pilot is processing another request.',
        'capacity',case when reason is null then 'available' when busy and reason='The pilot is processing another request.' then 'busy' else 'unavailable' end,
        'reason',reason);
end $$;

create function public.pilot_usage_limit_request(p_university uuid,p_daily integer,p_rolling integer)
returns jsonb language plpgsql security definer set search_path='' as $$
begin
    if not pilot_private.lock_chat_membership(p_university)
       or pilot_private.active_role(p_university)<>'university_admin' then return jsonb_build_object('error','forbidden'); end if;
    if p_daily is null or p_daily not between 1 and 10000 or p_rolling is null or p_rolling not between 1 and 300000 then
        return jsonb_build_object('error','invalid_input');
    end if;
    insert into pilot_private.inference_limit_requests(university_id,requested_by,daily,rolling)
    values(p_university,auth.uid(),p_daily,p_rolling) on conflict do nothing;
    if not found then return jsonb_build_object('error','limit_request_pending'); end if;
    return jsonb_build_object('requested',true);
end $$;

create function public.pilot_usage_operator(p_enabled boolean default null)
returns jsonb language plpgsql security definer set search_path='' as $$
declare
    caps pilot_private.inference_control;
    now_at timestamptz:=clock_timestamp();
    day_at date:=pilot_private.usage_day(now_at);
    stats record;
    providers jsonb;
begin
    if coalesce(auth.jwt()->>'is_anonymous','false')<>'false'
       or not exists(select 1 from pilot_private.inference_operator where owner_id=auth.uid()) then
        return jsonb_build_object('error','forbidden');
    end if;
    if p_enabled is not null then
        update pilot_private.inference_control set enabled=p_enabled
        where singleton and (not p_enabled or worker_digest is not null);
        if not found then return jsonb_build_object('error','inference_disabled'); end if;
        if not p_enabled then
            update pilot_private.inference_requests set state='failed',failure='inference_disabled'
              where state in ('queued','active');
        end if;
    end if;
    select * into caps from pilot_private.inference_control;
    select * into stats from pilot_private.usage_attempts(null,now_at,day_at);
    select jsonb_object_agg(l.provider,jsonb_build_object('requests',u.requests,'tokens',u.tokens,
        'daily_request_limit',l.daily_requests,'daily_token_limit',l.daily_tokens)) into providers
    from pilot_private.inference_provider_limits l cross join lateral pilot_private.usage_provider(l.provider,day_at,now_at) u;
    return jsonb_build_object('enabled',caps.enabled,'providers',providers,'daily_attempts',stats.daily,
        'daily_limit',caps.platform_daily,'rolling_attempts',stats.rolling,'rolling_limit',caps.platform_rolling,
        'active_limit',caps.active_limit,'waiting_limit',caps.waiting_limit,'starts_per_minute',caps.starts_per_minute,
        'pending_limit_requests',(select coalesce(jsonb_agg(jsonb_build_object('university_id',r.university_id,
            'daily',r.daily,'rolling',r.rolling,'created_at',r.created_at) order by r.created_at),'[]'::jsonb)
                from pilot_private.inference_limit_requests r where resolved_at is null));
end $$;

do $$
declare f record;
begin
    for f in select n.nspname as schema_name,p.proname as function_name,pg_get_function_identity_arguments(p.oid) as args
        from pg_proc p join pg_namespace n on n.oid=p.pronamespace
        where (n.nspname='public' and left(p.proname,12)='pilot_usage_')
           or (n.nspname='pilot_private' and (left(p.proname,6)='usage_' or p.proname='pilot_append_turn')) loop
        execute format('revoke all on function %I.%I(%s) from public,anon,authenticated',f.schema_name,f.function_name,f.args);
        if exists(select 1 from pg_roles where rolname='service_role') then
            execute format('revoke all on function %I.%I(%s) from service_role',f.schema_name,f.function_name,f.args);
        end if;
        if f.schema_name='public' then
            execute format('grant execute on function %I.%I(%s) to authenticated',f.schema_name,f.function_name,f.args);
        end if;
    end loop;
end $$;

commit;
