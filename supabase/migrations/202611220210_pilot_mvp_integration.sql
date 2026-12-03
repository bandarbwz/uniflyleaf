-- Consolidate the locally approved UniFlyleaf MVP integration.
begin;

-- Read the immutable commercial journals through the tenant audit projection.
-- Historical entries are already visible. New inserts carry a transaction ID so
-- that pagination cannot pick up an older-timestamped event committed mid-page.
alter table pilot_private.platform_audit add column recorded_xid xid8;
alter table pilot_private.platform_audit alter column recorded_xid set default pg_current_xact_id();
alter table pilot_private.commercial_credit_events add column recorded_xid xid8;
alter table pilot_private.commercial_credit_events alter column recorded_xid set default pg_current_xact_id();
create index platform_audit_by_tenant on pilot_private.platform_audit(university_id,occurred_at desc,id desc)
    where university_id is not null;
create index commercial_credit_audit_by_tenant
    on pilot_private.commercial_credit_events(university_id,occurred_at desc,id desc)
    where action in ('consume','expire');

create function pilot_private.audit_commercial_values(p_data jsonb)
returns jsonb language sql immutable set search_path='' as $$
    select nullif(
        pilot_private.audit_fields(p_data,array['revision','student_seats','admin_seats','allocation',
            'allocated','consumed','reserved','available','expired'],'integer')
        ||pilot_private.audit_fields(p_data,array['period_id'],'uuid')
        ||jsonb_strip_nulls(jsonb_build_object(
            'state',case when p_data->>'state' in ('draft','confirmed','suspended') then p_data->>'state' end,
            'status',case when p_data->>'status' in ('setup_only','active','suspended') then p_data->>'status' end,
            'starts_on',case when p_data->>'starts_on' ~ '^[0-9]{4}-[0-9]{2}-[0-9]{2}$' then p_data->>'starts_on' end,
            'ends_on',case when p_data->>'ends_on' ~ '^[0-9]{4}-[0-9]{2}-[0-9]{2}$' then p_data->>'ends_on' end,
            'adjusted',case when jsonb_typeof(p_data->'adjusted')='number'
                     and p_data->>'adjusted' ~ '^-?[0-9]{1,12}$' then p_data->'adjusted' end
        )), '{}'::jsonb)
$$;

alter view pilot_private.audit_actions rename to audit_actions_before_commercial;
create view pilot_private.audit_actions as
select code,category,resource,label from pilot_private.audit_actions_before_commercial
union all select * from (values
    ('subscription_created','Subscription','Contract','Subscription created'),
    ('subscription_amended','Subscription','Contract','Subscription amended'),
    ('subscription_renewed','Subscription','Contract','Subscription renewed'),
    ('seat_allowance_changed','Subscription','Contracted seats','Contracted seats changed'),
    ('university_suspend','Onboarding','University','University suspended'),
    ('university_reactivate','Onboarding','University','University reactivated'),
    ('credit_adjusted','AI Credits','Credit ledger','AI credit balance adjusted'),
    ('credit_consumed','AI Credits','Credit ledger','AI answer credit consumed'),
    ('credit_expired','AI Credits','Credit ledger','Unused AI credits expired')
) as actions(code,category,resource,label);

create function pilot_private.audit_source_key(p_rank integer)
returns text language sql immutable set search_path='' as $$
    select case p_rank when 1 then 'event' when 2 then 'knowledge' when 3 then 'platform' when 4 then 'credit' end
$$;

create or replace view pilot_private.audit_records as
select a.university_id,a.id,2 as source_rank,a.document_id as resource_id,a.draft_id,a.version,a.occurred_at,
    case when a.actor_role_at_event='student' or a.action in ('student_invitation_accepted',
        'student_registration_requested','student_registration_automatically_approved') then null
        else coalesce(a.recorded_actor_id,a.actor_id) end as actor_id,
    a.actor_role_at_event as actor_role,a.recorded_xid,a.detail,
    case when a.action in ('publish','replace') and v.effective_at>v.published_at then a.action||'_scheduled'
         when a.action in ('publish','replace') and v.effective_at is null then a.action||'_timing_unavailable'
         else a.action end as action
from pilot_private.knowledge_audit a
left join public.pilot_source_versions v on a.action in ('publish','replace')
    and (v.university_id,v.document_id,v.version)=(a.university_id,a.document_id,a.version)
union all
select e.university_id,e.id,1,e.event_id,null::uuid,null::integer,e.occurred_at,
    coalesce(e.recorded_actor_id,e.actor_id),e.actor_role_at_event,e.recorded_xid,'{}'::jsonb,'event_'||e.action
from public.pilot_event_audit e
union all
select a.university_id,a.id,3,
    coalesce((pilot_private.audit_commercial_values(a.after_state)->>'period_id')::uuid,a.university_id),
    null::uuid,null::integer,a.occurred_at,null::uuid,'platform_owner'::text,a.recorded_xid,
    jsonb_strip_nulls(jsonb_build_object(
        'before',pilot_private.audit_commercial_values(a.before_state),
        'after',pilot_private.audit_commercial_values(a.after_state))),
    a.action
from pilot_private.platform_audit a
where a.university_id is not null and a.action in ('subscription_created','subscription_amended','subscription_renewed',
    'seat_allowance_changed','credit_adjusted','university_suspend','university_reactivate')
union all
select e.university_id,e.id,4,e.period_id,null::uuid,null::integer,e.occurred_at,
    null::uuid,'system'::text,e.recorded_xid,jsonb_build_object('units',e.units),
    case e.action when 'consume' then 'credit_consumed' else 'credit_expired' end
from pilot_private.commercial_credit_events e
where e.action in ('consume','expire');

create or replace function pilot_private.audit_projection(p_record pilot_private.audit_records,p_detail boolean)
returns jsonb language sql stable set search_path='' as $$
    select jsonb_build_object('id',pilot_private.audit_source_key(p_record.source_rank)||'-'||p_record.id,
        'original_id',p_record.id::text,'source',case p_record.source_rank when 1 then 'pilot_event_audit'
            when 2 then 'knowledge_audit' when 3 then 'platform_audit' when 4 then 'commercial_credit_events' end,
        'occurred_at',p_record.occurred_at,'action',coalesce(a.code,
            case when p_record.action in ('publish_timing_unavailable','replace_timing_unavailable') then p_record.action else 'other' end),
        'action_label',coalesce(a.label,case p_record.action when 'publish_timing_unavailable' then 'Knowledge publication'
            when 'replace_timing_unavailable' then 'Knowledge version replaced' else 'Historical administrative action' end),
        'category',coalesce(a.category,case when p_record.action in ('publish_timing_unavailable','replace_timing_unavailable')
            then 'Knowledge Base' else 'Other' end),
        'resource',coalesce(a.resource,case when p_record.action in ('publish_timing_unavailable','replace_timing_unavailable')
            then 'Knowledge source' end),
        'resource_id',p_record.resource_id,'draft_id',p_record.draft_id,'version',p_record.version,
        'actor_id',p_record.actor_id,'actor_role',p_record.actor_role)
        ||case when p_detail and p_record.source_rank in (3,4) then jsonb_build_object('details',p_record.detail)
            when p_detail then jsonb_build_object('details',
            pilot_private.audit_details(case when a.code is not null then a.code else
                case p_record.action when 'publish_timing_unavailable' then 'publish'
                when 'replace_timing_unavailable' then 'replace' end end,p_record.detail))
            else '{}'::jsonb end
    from (select 1) base left join pilot_private.audit_actions a on a.code=p_record.action
$$;

create or replace function public.pilot_audit_list(p_university uuid,p_filters jsonb,p_limit integer,p_cursor jsonb)
returns jsonb language plpgsql stable security definer set search_path='' set timezone='UTC' as $$
declare
    boundary pg_snapshot;
    cursor_time timestamptz;
    cursor_rank integer;
    cursor_id bigint;
    search_term text;
    category_filter text;
    action_filter text;
    actor_filter uuid;
    first_day date;
    last_day date;
    from_time timestamptz;
    before_time timestamptz;
    entries jsonb;
    next_position jsonb;
    fetched integer;
begin
    if not pilot_private.knowledge_allowed(p_university,'audit_read') then
        return jsonb_build_object('error','forbidden');
    end if;
    if p_limit is null or p_limit not between 1 and 50 or jsonb_typeof(p_filters) is distinct from 'object'
        or octet_length(p_filters::text)>1200 or p_filters-array['q','category','action','actor','from','to']<>'{}' then
        return jsonb_build_object('error','invalid_input');
    end if;
    search_term:=lower(nullif(p_filters->>'q',''));
    category_filter:=nullif(p_filters->>'category','');
    action_filter:=nullif(p_filters->>'action','');
    if char_length(search_term)>100 or char_length(category_filter)>80 or char_length(action_filter)>80
        or (p_filters ? 'from' and (p_filters->>'from') !~ '^[0-9]{4}-[0-9]{2}-[0-9]{2}$')
        or (p_filters ? 'to' and (p_filters->>'to') !~ '^[0-9]{4}-[0-9]{2}-[0-9]{2}$') then
        return jsonb_build_object('error','invalid_input');
    end if;
    begin
        actor_filter:=(p_filters->>'actor')::uuid;
        first_day:=(p_filters->>'from')::date;
        last_day:=(p_filters->>'to')::date;
        if first_day>last_day then return jsonb_build_object('error','invalid_input'); end if;
        from_time:=first_day::timestamp at time zone 'Asia/Kuala_Lumpur';
        before_time:=(last_day+1)::timestamp at time zone 'Asia/Kuala_Lumpur';
    exception when invalid_text_representation or invalid_datetime_format or datetime_field_overflow then
        return jsonb_build_object('error','invalid_input');
    end;
    if p_cursor is null then
        boundary:=pg_current_snapshot();
    else
        if jsonb_typeof(p_cursor) is distinct from 'object' or octet_length(p_cursor::text)>24576
            or p_cursor->>'tenant' is distinct from p_university::text or p_cursor->'filters' is distinct from p_filters then
            return jsonb_build_object('error','audit_cursor_invalid');
        end if;
        begin
            boundary:=(p_cursor->>'snapshot')::pg_snapshot;
            cursor_time:=(p_cursor->>'at')::timestamptz;
            cursor_rank:=(p_cursor->>'rank')::integer;
            cursor_id:=(p_cursor->>'id')::bigint;
        exception when data_exception then
            return jsonb_build_object('error','audit_cursor_invalid');
        end;
        if boundary is null or not (
            (cursor_time is null and cursor_rank is null and cursor_id is null)
            or (cursor_time is not null and isfinite(cursor_time) and cursor_rank in (1,2,3,4) and cursor_id>0
                and cursor_rank is not null and cursor_id is not null)
        ) then
            return jsonb_build_object('error','audit_cursor_invalid');
        end if;
    end if;

    with picked as materialized (
        select r from pilot_private.audit_records r
        left join pilot_private.audit_actions a on a.code=r.action
        cross join lateral (select
            coalesce(a.category,case when r.action in ('publish_timing_unavailable','replace_timing_unavailable')
                then 'Knowledge Base' else 'Other' end) as category,
            coalesce(a.code,case when r.action in ('publish_timing_unavailable','replace_timing_unavailable')
                then r.action else 'other' end) as code) labels
        where r.university_id=p_university
            and (r.recorded_xid is null or pg_visible_in_snapshot(r.recorded_xid,boundary))
            and (cursor_time is null or (r.occurred_at,r.source_rank,r.id)<(cursor_time,cursor_rank,cursor_id))
            and (category_filter is null or labels.category=category_filter)
            and (action_filter is null or labels.code=action_filter)
            and (actor_filter is null or r.actor_id=actor_filter)
            and (from_time is null or r.occurred_at>=from_time)
            and (before_time is null or r.occurred_at<before_time)
            and (search_term is null or strpos(lower(concat_ws(' ',labels.code,labels.category,a.label,a.resource,
                r.resource_id,r.draft_id,r.actor_id,r.actor_role,
                pilot_private.audit_source_key(r.source_rank)||'-'||r.id)),search_term)>0)
        order by r.occurred_at desc,r.source_rank desc,r.id desc
        limit p_limit+1
    ), numbered as (
        select r,row_number() over (order by (r).occurred_at desc,(r).source_rank desc,(r).id desc) as row_number
        from picked
    )
    select coalesce(jsonb_agg(pilot_private.audit_projection(r,false) order by row_number)
        filter (where row_number<=p_limit),'[]'),
        (jsonb_agg(jsonb_build_object('tenant',p_university,'filters',p_filters,'snapshot',boundary::text,
            'at',(r).occurred_at,'rank',(r).source_rank,'id',(r).id::text))
            filter (where row_number=p_limit))->0,
        count(*) into entries,next_position,fetched from numbered;
    return jsonb_build_object('items',entries,'next_cursor',case when fetched>p_limit then next_position end,
        'page_cursor',jsonb_build_object('tenant',p_university,'filters',p_filters,'snapshot',boundary::text,
            'at',cursor_time,'rank',cursor_rank,'id',cursor_id::text),
        'timezone','Asia/Kuala_Lumpur','actions',(select jsonb_agg(jsonb_build_object('code',code,'label',label,'category',category)
            order by category,label) from (
                select code,label,category from pilot_private.audit_actions
                union all values ('other','Historical administrative action','Other'),
                    ('publish_timing_unavailable','Knowledge publication','Knowledge Base'),
                    ('replace_timing_unavailable','Knowledge version replaced','Knowledge Base')
            ) actions));
end $$;

create or replace function public.pilot_audit_record(p_university uuid,p_source text,p_id bigint)
returns jsonb language plpgsql stable security definer set search_path='' set timezone='UTC' as $$
declare record pilot_private.audit_records;
begin
    if not pilot_private.knowledge_allowed(p_university,'audit_read') then
        return jsonb_build_object('error','forbidden');
    end if;
    select r.* into record from pilot_private.audit_records r where r.university_id=p_university and r.id=p_id
        and pilot_private.audit_source_key(r.source_rank)=p_source;
    if not found then return jsonb_build_object('error','audit_unavailable'); end if;
    return pilot_private.audit_projection(record,true);
end $$;

revoke all on pilot_private.audit_actions,pilot_private.audit_actions_before_commercial,pilot_private.audit_records
    from public,anon,authenticated,service_role;
revoke all on function pilot_private.audit_source_key(integer),pilot_private.audit_commercial_values(jsonb)
    from public,anon,authenticated,service_role;

-- Contract terms remain append-only. Historical versions without a recorded
-- subscription plan remain unknown rather than being assigned invented tiers.
alter table pilot_private.subscription_versions add column plan_name text
    check (plan_name is null or (char_length(plan_name) between 1 and 120
        and plan_name=btrim(plan_name) and plan_name !~ '[[:cntrl:]]'));

create or replace view pilot_private.subscription_current as
    select distinct on (p.id) p.id,p.university_id,p.renewed_from,v.revision,v.reference,v.value,
           v.currency,v.starts_on,v.ends_on,v.student_seats,v.admin_seats,v.allocation,v.state,v.notes,v.occurred_at,
           v.plan_name
    from pilot_private.subscription_periods p join pilot_private.subscription_versions v on v.period_id=p.id
    order by p.id,v.revision desc;


create or replace function pilot_private.contract_audit_fields(p_term pilot_private.subscription_current) returns jsonb
language sql stable set search_path='' as $$
    select case when p_term.id is null then '{}'::jsonb else jsonb_build_object(
        'period_id',p_term.id,'revision',p_term.revision,'state',p_term.state,'starts_on',p_term.starts_on,
        'ends_on',p_term.ends_on,'student_seats',p_term.student_seats,'admin_seats',p_term.admin_seats,
        'allocation',p_term.allocation,'value',p_term.value,'currency',p_term.currency,'plan_name',p_term.plan_name) end
$$;

create or replace function pilot_private.save_platform_contract(p_university uuid,p_data jsonb,p_reason text)
returns jsonb language plpgsql set search_path='' as $$
declare previous pilot_private.subscription_current; next_term pilot_private.subscription_current;
    item public.pilot_universities; term_id uuid; source_id uuid; next_revision integer;
    first_date date; last_date date; term_state text; reference text; notes text; plan text;
    cost numeric; currency text; students integer; admins integer; credits integer; moment timestamptz;
    verb text;
begin
    if jsonb_typeof(p_data) is distinct from 'object' or not p_data ?& array[
        'period_id','renewed_from','revision','starts_on','ends_on','value','student_seats','admin_seats',
        'allocation','state','reference','currency','notes','confirm','reason'] then
        return jsonb_build_object('error','invalid_input');
    end if;
    begin
        term_id:=(p_data->>'period_id')::uuid; source_id:=(p_data->>'renewed_from')::uuid;
        first_date:=(p_data->>'starts_on')::date; last_date:=(p_data->>'ends_on')::date;
        cost:=(p_data->>'value')::numeric; students:=(p_data->>'student_seats')::integer;
        admins:=(p_data->>'admin_seats')::integer; credits:=(p_data->>'allocation')::integer;
        next_revision:=(p_data->>'revision')::integer+1;
    exception when data_exception then return jsonb_build_object('error','invalid_input'); end;
    term_state:=p_data->>'state'; reference:=btrim(p_data->>'reference');
    currency:=p_data->>'currency'; notes:=p_data->>'notes';
    -- An omitted field is backward compatible. Explicit null leaves the plan
    -- unrecorded. Contract amendments may name or correct the plan.
    if p_data?'plan_name' then
        if jsonb_typeof(p_data->'plan_name') not in ('string','null') then
            return jsonb_build_object('error','invalid_input');
        end if;
        plan:=btrim(p_data->>'plan_name');
        if plan is not null and (char_length(plan) not between 1 and 120 or plan ~ '[[:cntrl:]]') then
            return jsonb_build_object('error','invalid_input');
        end if;
    end if;
    if first_date is null or last_date is null or first_date<date '2000-01-01' or last_date>date '2200-12-31'
        or last_date<first_date or coalesce(term_state,'') not in ('draft','confirmed','suspended')
        or coalesce(length(reference),0) not between 1 and 120 or coalesce(currency,'') !~ '^[A-Z]{3}$'
        or cost is null or cost<0 or cost>=1000000000000 or scale(cost)>2
        or students is null or students not between 0 and 100000 or admins is null or admins not between 1 and 100000
        or credits is null or credits not between 0 and 10000000 or notes is null or length(notes)>2000
        or next_revision is null or next_revision<1 then return jsonb_build_object('error','invalid_input'); end if;
    item:=pilot_private.lock_platform_university(p_university);
    if item.id is null then return jsonb_build_object('error','university_unavailable'); end if;
    moment:=clock_timestamp();
    if term_id is not null then
        select * into previous from pilot_private.subscription_current where id=term_id and university_id=p_university;
        if not found then return jsonb_build_object('error','subscription_unavailable'); end if;
        if next_revision<>previous.revision+1 or source_id is distinct from previous.renewed_from then
            return jsonb_build_object('error','revision_conflict');
        end if;
        if previous.state<>'draft' and (
            previous.ends_on<pilot_private.contract_day(moment) or term_state='draft' or credits<>previous.allocation
            or first_date<>previous.starts_on or last_date<>previous.ends_on) then
            return jsonb_build_object('error','invalid_subscription_transition');
        end if;
    elsif next_revision<>1 then
        return jsonb_build_object('error','revision_conflict');
    end if;
    if (previous.state is null or previous.state='draft') and
        (term_state='suspended' or (term_state='confirmed' and last_date<pilot_private.contract_day(moment))) then
        return jsonb_build_object('error','invalid_subscription_transition');
    end if;
    if source_id is not null and not exists(select 1 from pilot_private.subscription_current v
        where v.id=source_id and v.university_id=p_university and v.state<>'draft' and v.ends_on<first_date) then
        return jsonb_build_object('error','invalid_subscription_transition');
    end if;
    if not p_data?'plan_name' then
        if term_id is not null then
            plan:=previous.plan_name;
        elsif source_id is not null then
            select plan_name into plan from pilot_private.subscription_current
            where id=source_id and university_id=p_university;
        end if;
    end if;
    if term_state<>'draft' and (
        not pilot_private.contract_fits(p_university,students,admins,moment)
    ) then return jsonb_build_object('error','seat_reduction'); end if;
    if term_state<>'draft' and exists(select 1 from pilot_private.subscription_current v where v.university_id=p_university
        and v.id is distinct from term_id and v.state<>'draft' and first_date<=v.ends_on and v.starts_on<=last_date) then
        return jsonb_build_object('error','subscription_overlap');
    end if;
    if term_id is null then
        insert into pilot_private.subscription_periods(university_id,renewed_from) values(p_university,source_id)
            on conflict(university_id,renewed_from) do nothing returning id into term_id;
        if term_id is null then return jsonb_build_object('error','revision_conflict'); end if;
    end if;
    insert into pilot_private.subscription_versions(period_id,revision,reference,value,currency,starts_on,ends_on,
        student_seats,admin_seats,allocation,state,notes,actor_id,plan_name)
    values(term_id,next_revision,reference,cost,currency,first_date,last_date,students,admins,credits,term_state,notes,auth.uid(),plan);
    select * into next_term from pilot_private.subscription_current where id=term_id;
    if term_state='confirmed' and coalesce(previous.state,'draft')='draft' then
        insert into pilot_private.commercial_credit_events(university_id,period_id,action,units,actor_id,reason)
            values(p_university,term_id,'allocate',credits,auth.uid(),p_reason);
    end if;
    if previous.state in ('confirmed','suspended') and previous.state<>term_state
        and pilot_private.contract_day(moment) between first_date and last_date then
        update public.pilot_universities set contract_epoch=contract_epoch+1 where id=p_university;
    end if;
    verb:=case when next_revision=1 and source_id is not null then 'subscription_renewed'
        when next_revision=1 then 'subscription_created' else 'subscription_amended' end;
    perform pilot_private.audit_platform(p_university,null,verb,p_reason,
        pilot_private.contract_audit_fields(previous),pilot_private.contract_audit_fields(next_term));
    if previous.id is not null and (previous.student_seats,previous.admin_seats)<>(students,admins) then
        perform pilot_private.audit_platform(p_university,null,'seat_allowance_changed',p_reason,
            jsonb_build_object('student_seats',previous.student_seats,'admin_seats',previous.admin_seats),
            jsonb_build_object('student_seats',students,'admin_seats',admins));
    end if;
    perform pilot_private.close_expired_credits(p_university,moment);
    return jsonb_build_object('status','saved','period_id',term_id,'revision',next_revision);
end $$;

create or replace function pilot_private.subscription_snapshot(p_university uuid,p_at timestamptz) returns jsonb
language sql stable set search_path='' as $$
    select jsonb_build_object('status',pilot_private.contract_state(v.state,v.starts_on,v.ends_on,p_at),
        'plan_name',v.plan_name,'starts_on',v.starts_on,'ends_on',v.ends_on,'contracted_student_seats',v.student_seats,
        'contracted_admin_seats',v.admin_seats,'credits',pilot_private.credit_balance(v.id,p_at))
    from pilot_private.subscription_current v where v.university_id=p_university
    order by case
       when v.state<>'draft' and pilot_private.contract_day(p_at) between v.starts_on and v.ends_on then 0
       when v.state<>'draft' and v.starts_on>pilot_private.contract_day(p_at) then 1
       when v.state<>'draft' then 2 else 3 end,
       case when v.starts_on>pilot_private.contract_day(p_at) then v.starts_on end,
       v.ends_on desc,v.id limit 1
$$;

create or replace function pilot_private.platform_overview(p_at timestamptz) returns jsonb
language sql stable set search_path='' as $$
    with current_contracts as (
        select id,student_seats,admin_seats from pilot_private.subscription_current
        where pilot_private.contract_state(state,starts_on,ends_on,p_at)='active'
    )
    select jsonb_build_object(
        'total_universities',(select count(*) from public.pilot_universities),
        'active_universities',(select count(*) from public.pilot_universities u where u.status='active'
            and pilot_private.university_contract_eligible(u.id,p_at)),
        'onboarding_universities',(select count(*) from pilot_private.university_onboarding
            where status in ('owner_invitation_pending','setup_in_progress')),
        'awaiting_activation',(select count(*) from pilot_private.university_onboarding where status='awaiting_final_activation'),
        'suspended_universities',(select count(*) from public.pilot_universities where status='suspended'),
        'pending_applications',(select count(*) from pilot_private.university_applications
            where status in ('submitted','under_review')),
        'active_students',(select count(distinct m.user_id) from public.pilot_memberships m join public.pilot_universities u on u.id=m.university_id
            where u.status='active' and m.status='active' and m.role='student' and (m.expires_at is null or m.expires_at>p_at)
                and pilot_private.university_contract_eligible(u.id,p_at)),
        'active_administrators',(select count(distinct m.user_id) from public.pilot_memberships m join public.pilot_universities u on u.id=m.university_id
            where u.status='active' and m.status='active' and m.role='university_admin' and (m.expires_at is null or m.expires_at>p_at)
                and pilot_private.university_contract_eligible(u.id,p_at)),
        'subscriptions',(select coalesce(jsonb_object_agg(status,total),'{}') from (
            select pilot_private.contract_state(state,starts_on,ends_on,p_at) as status,count(*) as total
            from pilot_private.subscription_current group by 1) v),
        'contracted_student_seats',(select coalesce(sum(student_seats),0) from current_contracts),
        'contracted_admin_seats',(select coalesce(sum(admin_seats),0) from current_contracts),
        'credits',(select jsonb_build_object('allocated',coalesce(sum((b->>'allocated')::bigint),0),
            'adjusted',coalesce(sum((b->>'adjusted')::bigint),0),
            'consumed',coalesce(sum((b->>'consumed')::bigint),0),'reserved',coalesce(sum((b->>'reserved')::bigint),0),
            'available',coalesce(sum((b->>'available')::bigint),0)) from (
                select pilot_private.credit_balance(id,p_at) b from current_contracts) v),
        'usage',pilot_private.platform_outcomes(null,p_at))
$$;

create or replace function pilot_private.onboarding_requirements(p_university uuid)
returns jsonb language sql stable set search_path='' as $$
    select jsonb_build_object(
        'branding',exists(select 1 from pilot_private.branding_state where university_id=p_university and published_version is not null),
        -- Setup needs at least one usable publication. A general source needs
        -- no academic catalogue. A scoped one needs at least one active
        -- faculty/programme/intake path which a student can actually claim.
        'knowledge',exists(select 1 from pilot_private.knowledge_versions k
            left join pilot_private.academic_source_scopes s
                using(university_id,document_id,version)
            where k.university_id=p_university
                and pilot_private.knowledge_version_current(k.university_id,k.document_id,k.version,clock_timestamp())
                and pilot_private.publication_admitted(k.university_id,k.document_id,k.version)
                and (coalesce(cardinality(s.targets),0)=0 or exists(
                    select 1 from pilot_private.academic_entities intake
                    join pilot_private.academic_entities programme
                        on (programme.university_id,programme.id)=(intake.university_id,intake.parent_id)
                    where intake.university_id=k.university_id and intake.kind='intake'
                        and s.targets && array[intake.id,programme.id,programme.parent_id]
                        and pilot_private.academic_entity_active(k.university_id,intake.id)
                ))),
        'students',exists(select 1 from pilot_private.student_registration_settings where university_id=p_university)
            and exists(select 1 from pilot_private.student_usage_limits where university_id=p_university and user_id is null))
$$;

-- Use observable language signals, independently of the limited topic taxonomy.
-- No raw question, contact details or generated classification text is returned.
create function pilot_private.analytics_question_language(p_question text,p_original text)
returns text language plpgsql immutable set search_path='' as $$
declare
    q text:=lower(normalize(coalesce(p_question,''), NFKC));
    arabic integer;
    english integer;
    latin_words integer;
begin
    q:=regexp_replace(q,'(?:https?://|www\.)[^[:space:]]+|[a-z0-9._%+\-]+@[a-z0-9.\-]+[.][a-z]{2,}','','g');
    q:=regexp_replace(q,'[؟?.؛][[:space:]]*(?:اسمي|بريدي|ايميلي|رقم هاتفي|رقم الطالب|my name is|my email|my phone|my student id)[[:space:]]+.*$','','n');
    arabic:=char_length(regexp_replace(q,'[^ء-غف-يٱ-ۓ]','','g'));
    select count(*) filter (where m[1]=any(array[
        'can','could','do','does','how','what','when','where','which','will','would','should','why',
        'the','for','and','need','apply','request','submit','change','take','my','please'])),
        count(*) into english,latin_words
    from regexp_matches(q,'\y([a-z]{2,})\y','g') matches(m);
    if arabic>=5 and latin_words>=3 and english>=2 then return 'Mixed language'; end if;
    return p_original;
end $$;

-- Retain the authoritative accepted-request ledger and the existing private topic taxonomy.
create or replace function pilot_private.analytics_classified_outcomes(p_university uuid,p_from date,p_to date)
returns table (id uuid,admitted_at timestamptz,day date,outcome text,record_visible boolean,
    topic text,original_language text,summary text)
language sql stable set search_path='' as $$
    select a.id,a.admitted_at,a.day,
      case when a.outcome in ('missing_knowledge','insufficient_evidence')
        and (traits.value->>'nonacademic')::boolean then 'nonacademic' else a.outcome end,
      a.record_visible,traits.value->>'topic',
      case when (traits.value->>'nonacademic')::boolean is not true
        then pilot_private.analytics_question_language(t.question,traits.value->>'original_language') end,
      traits.value->>'summary'
    from pilot_private.analytics_outcomes(p_university,p_from,p_to) a
    join pilot_private.inference_requests r on (r.university_id,r.id)=(p_university,a.id)
    left join public.pilot_turns t
      on (t.university_id,t.owner_id,t.conversation_id,t.turn)
        = (r.university_id,r.owner_id,r.result_conversation,r.result_turn)
    cross join lateral (select pilot_private.analytics_question_traits(t.question) as value) traits
$$;
revoke all on function pilot_private.analytics_question_language(text,text)
    from public,anon,authenticated,service_role;

-- The same lifecycle rules that govern delivery determine the published count.
create function pilot_private.overview_knowledge_status(p_university uuid,p_at timestamptz)
returns jsonb language sql stable set search_path='' as $$
    select jsonb_build_object(
        'drafts',d.drafts,'in_review',d.in_review,'approved',d.approved,
        'published',v.published,'scheduled',v.scheduled,'expired',v.expired,
        'withdrawn',v.withdrawn,'superseded',v.superseded)
    from (
        select count(*) filter(where status='draft') as drafts,
               count(*) filter(where status='in_review') as in_review,
               count(*) filter(where status='approved') as approved
        from pilot_private.knowledge_drafts where university_id=p_university
    ) d cross join (
        select count(*) filter(where state='published') as published,
               count(*) filter(where state='scheduled') as scheduled,
               count(*) filter(where state='expired') as expired,
               count(*) filter(where state='withdrawn') as withdrawn,
               count(*) filter(where state='superseded') as superseded
        from (
            select case
                when s.withdrawn_at is not null and s.withdrawn_at<=p_at then 'withdrawn'
                when greatest(s.published_at,s.effective_at)>p_at then 'scheduled'
                when pilot_private.knowledge_version_current(s.university_id,s.document_id,s.version,p_at)
                    then 'published'
                when s.expires_at<=p_at then 'expired'
                else 'superseded' end as state
            from pilot_private.knowledge_versions k
            join public.pilot_source_versions s using(university_id,document_id,version)
            where k.university_id=p_university
        ) classified
    ) v
$$;

-- Produce only allowlisted audit labels. No actors, identifiers, titles or free-form details.
create function pilot_private.overview_recent_activity(p_university uuid,p_at timestamptz)
returns jsonb language sql stable set search_path='' as $$
    select coalesce(jsonb_agg(jsonb_build_object(
        'category',projection.entry->>'category','label',projection.entry->>'action_label',
        'at',a.occurred_at) order by a.occurred_at desc,a.source_rank desc,a.id desc),'[]')
    from (
        select r as audit_record,r.occurred_at,r.source_rank,r.id from pilot_private.audit_records r
        where r.university_id=p_university and r.occurred_at<=p_at and r.source_rank<4
            and r.actor_role is distinct from 'student' and r.action not in (
                'student_invitation_accepted','student_registration_requested','student_registration_automatically_approved')
        order by r.occurred_at desc,r.source_rank desc,r.id desc
        limit 5
    ) a
    cross join lateral (select pilot_private.audit_projection(a.audit_record,false) as entry) projection
$$;
revoke all on function pilot_private.overview_knowledge_status(uuid,timestamptz),
    pilot_private.overview_recent_activity(uuid,timestamptz) from public,anon,authenticated,service_role;

create or replace function pilot_private.analytics_without_exact_translation(p_university uuid, p_from date, p_to date,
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
            'outcome_unavailable', 'expired', 'other_failure', 'in_progress', 'academic_context_required', 'nonacademic')
        or p_search is null or char_length(p_search) > 80 then
        return jsonb_build_object('error', 'invalid_input');
    end if;
    with outcomes as materialized (
        select * from pilot_private.analytics_classified_outcomes(p_university, p_from, p_to)
    ), outcome_counts as (
        select outcome,count(*) as ct from outcomes group by outcome
    ), languages as (
        select original_language,count(*) as ct from outcomes
        where record_visible and outcome<>'nonacademic' group by original_language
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
              || ' ' || lower(concat_ws(' ', topic, original_language, summary))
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
            'draft_id', d.id, 'topic', r.topic, 'original_language', r.original_language, 'summary', r.summary) as item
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
        'outcomes',(select coalesce(jsonb_object_agg(outcome,ct),'{}') from outcome_counts),
        'language_coverage',(select jsonb_build_object('classified',coalesce(sum(ct) filter(where original_language is not null),0),
            'unclassified',coalesce(sum(ct) filter(where original_language is null),0),
            'eligible',coalesce(sum(ct),0)) from languages),
        'activity', (select jsonb_agg(jsonb_build_object('date', b.period,
            'received', coalesce(a.received, 0), 'answered', coalesce(a.answered, 0)) order by b.period)
            from buckets b left join activity a using (period)),
        'records', (select coalesce(jsonb_agg(s.item order by v.admitted_at desc, v.id desc), '[]')
            from visible_page v join safe_records s using (id)),
        'topics', (select coalesce(jsonb_agg(jsonb_build_object('label', g.topic, 'count', g.count)
            order by g.count desc, g.topic), '[]') from (
                select topic, count(*) from outcomes where topic is not null and record_visible group by topic
            ) g),
        'languages',(select coalesce(jsonb_agg(jsonb_build_object('label',original_language,'count',ct)
            order by ct desc,original_language) filter(where original_language is not null),'[]') from languages),
        'attention', (select coalesce(jsonb_agg(s.item order by v.admitted_at desc, v.id desc), '[]')
            from attention v join safe_records s using (id)),
        'next_cursor', (select case when (select count(*) from page) > 25
            then (select id from visible_page order by admitted_at, id limit 1) end),
        'can_create_draft', pilot_private.analytics_allowed(p_university, 'knowledge_draft_create')
    ) into result;
    return result;
end $$;

create or replace function public.pilot_admin_overview(p_university uuid)
returns jsonb language plpgsql stable security definer set search_path='' as $$
declare
    baseline jsonb:=pilot_private.dashboard_without_classified_topics(p_university);
    moment timestamptz:=statement_timestamp();
    today date:=pilot_private.usage_day(moment);
    may_see_topics boolean;
    activity jsonb;
    topics jsonb;
    missing bigint;
    admitted bigint;
    dispositions jsonb;
begin
    if baseline?'error' then return baseline; end if;
    may_see_topics:=pilot_private.analytics_allowed(p_university,'analytics_read');
    with outcomes as materialized (
        select * from pilot_private.analytics_classified_outcomes(p_university,today-6,today)
    ), outcome_counts as (
        select outcome,count(*) as ct from outcomes group by outcome
    ), day_counts as (
        select day,count(*) filter(where outcome in ('missing_knowledge','insufficient_evidence')) as missing
        from outcomes group by day
    ), topic_counts as (
        select topic,count(*) as ct from outcomes
        where may_see_topics and topic is not null and record_visible
        group by topic
    ), ranked as (
        select topic,ct,row_number() over (order by ct desc,topic) as rank from topic_counts
    ), limited as (
        select topic,ct,rank from ranked where rank<=4
        union all select 'Other classified topics',sum(ct),5 from ranked where rank>4 having count(*)>0
    )
    select (select jsonb_agg(entry||jsonb_build_object('unanswered',coalesce(day_counts.missing,0)) order by ord)
             from jsonb_array_elements(baseline->'activity') with ordinality daily(entry,ord)
             left join day_counts on day_counts.day=(entry->>'day')::date),
           (select coalesce(sum(day_counts.missing),0) from day_counts),
           (select coalesce(jsonb_agg(jsonb_build_object('id',topic,'label',topic,'count',ct) order by rank),'[]') from limited),
           (select coalesce(sum(ct),0) from outcome_counts),
           (select coalesce(jsonb_object_agg(outcome,ct),'{}') from outcome_counts)
      into activity,missing,topics,admitted,dispositions;
    baseline:=baseline||jsonb_build_object('unanswered',missing,'received',admitted,'activity',activity,
        'topics',topics,'outcomes',dispositions,'commercial_seats',
        coalesce(baseline->'commercial_seats',pilot_private.platform_seats(p_university,moment)));
    if pilot_private.knowledge_allowed(p_university,'knowledge_read') then
        baseline:=baseline||jsonb_build_object('knowledge_status',pilot_private.overview_knowledge_status(p_university,moment));
    end if;
    if pilot_private.knowledge_allowed(p_university,'audit_read') then
        baseline:=baseline||jsonb_build_object('recent_activity',pilot_private.overview_recent_activity(p_university,moment));
    end if;
    return baseline;
end $$;

create or replace function pilot_private.finish_platform_answer(p_university uuid,p_worker text,p_id uuid,p_conversation uuid,
    p_expected integer,p_question text,p_language text,p_status text,p_evidence uuid[],p_citations uuid[],p_review text,p_final_answer text)
returns jsonb language plpgsql security definer set search_path='' as $$
declare
    control pilot_private.inference_control:=pilot_private.usage_control(p_worker);
    now_at timestamptz:=clock_timestamp();
    hold pilot_private.inference_requests;
    response jsonb;
    archive jsonb;
begin
    perform pilot_private.usage_expire(now_at);
    select * into hold from pilot_private.inference_requests
      where id=p_id and owner_id=auth.uid() and university_id=p_university;
    if not control.enabled or hold.failure='inference_disabled' then
        return jsonb_build_object('error','inference_disabled');
    end if;
    if hold.id is null or hold.state<>'active' then return jsonb_build_object('error','reservation_expired'); end if;
    if not pilot_private.lock_chat_membership(p_university) then return jsonb_build_object('error','forbidden'); end if;
    if not pilot_private.commercial_hold_current(hold,clock_timestamp()) then
        return jsonb_build_object('error','subscription_changed');
    end if;
    if p_review is null or p_review not in ('none','reviewed','review_rejected','optional_review_unavailable',
        'conflict_abstained','conflict_review_unavailable') or (p_status='answered' and
            not exists(select 1 from pilot_private.inference_dispatches where reservation_id=p_id and provider='groq')) then
        return jsonb_build_object('error','invalid_input');
    end if;
    if (p_final_answer is not null and (p_status is distinct from 'answered'
        or octet_length(p_final_answer)>65536 or length(btrim(p_final_answer))=0))
        or (hold.commercial_period_id is not null and p_status='answered' and p_final_answer is null) then
        return jsonb_build_object('error','invalid_input');
    end if;
    if coalesce(cardinality(p_evidence),-1) not between 0 and 6 then return jsonb_build_object('error','invalid_input'); end if;
    if not pilot_private.lock_chat_sources(p_university,p_evidence) then return jsonb_build_object('error','source_changed'); end if;
    if clock_timestamp()>=hold.expires_at then return jsonb_build_object('error','reservation_expired'); end if;
    response:=pilot_private.pilot_append_turn(p_university,p_conversation,p_expected,p_question,p_language,p_status,p_evidence,p_citations);
    if response ? 'error' then return response; end if;
    -- Resolve newly persisted managed citations under the existing membership
    -- and source locks. The answer and credit must not commit without these
    -- authorized, exact references. Original files remain separate reads.
    if exists (
        select 1 from public.pilot_source_chunks c join public.pilot_source_versions v
        using(university_id,document_id,version)
        where c.university_id=p_university and c.id=any(p_citations) and v.effective_at is not null
    ) then
        archive:=public.pilot_knowledge_archive(p_university,p_conversation,
            array[(response->>'revision')::integer],null,false);
        if jsonb_typeof(archive->'references') is distinct from 'array' or exists (
            select 1 from public.pilot_source_chunks c join public.pilot_source_versions v
            using(university_id,document_id,version)
            where c.university_id=p_university and c.id=any(p_citations) and v.effective_at is not null
              and not exists (
                  select 1 from jsonb_array_elements(archive->'references') refs(entry)
                  where entry->'id'=to_jsonb(c.id) and entry->'document_id'=to_jsonb(c.document_id)
                    and entry->'version'=to_jsonb(c.version) and entry->'page'=to_jsonb(c.pdf_page)
                    and entry->'historical'='false'::jsonb
              )
        ) then
            -- Catching this below rolls back the append and its citations too.
            raise sqlstate 'UFD01' using message='Authorized answer references changed during settlement';
        end if;
        response:=response||jsonb_build_object('references',archive->'references');
    end if;
    if clock_timestamp()>=hold.expires_at then
        raise sqlstate 'PT409' using message='Pilot reservation elapsed during settlement';
    end if;
    if p_final_answer is not null and hold.commercial_period_id is not null then
        insert into pilot_private.final_answers(university_id,owner_id,conversation_id,turn,text)
            values(p_university,auth.uid(),p_conversation,(response->>'revision')::integer,p_final_answer);
    end if;
    update pilot_private.inference_requests set state='completed',answer_credit=(p_status='answered'),
        result_conversation=p_conversation,result_turn=(response->>'revision')::integer,result_review=p_review,evidence=p_evidence
      where id=p_id;
    return response;
exception when sqlstate 'UFC01' then return jsonb_build_object('error','subscription_changed');
    when sqlstate 'UFC03' then return jsonb_build_object('error','invalid_input');
    when sqlstate 'UFD01' then return jsonb_build_object('error','source_changed');
end $$;

commit;
