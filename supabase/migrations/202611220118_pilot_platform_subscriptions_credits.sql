begin;

create table pilot_private.legacy_pilot_access (
    university_id uuid primary key references public.pilot_universities(id)
);
insert into pilot_private.legacy_pilot_access select id from public.pilot_universities where status <> 'setup_only';

alter table public.pilot_universities add column contract_epoch bigint not null default 0;
create table pilot_private.final_answers (
    university_id uuid not null,
    owner_id uuid not null,
    conversation_id uuid not null,
    turn integer not null,
    text text not null check(length(btrim(text))>0 and octet_length(text)<=65536),
    primary key(university_id,owner_id,conversation_id,turn),
    foreign key(university_id,owner_id,conversation_id,turn)
        references public.pilot_turns(university_id,owner_id,conversation_id,turn) on delete cascade
);
alter table pilot_private.final_answers enable row level security;
revoke all on pilot_private.final_answers from public,anon,authenticated,service_role;

create table pilot_private.subscription_periods (
    id uuid primary key default gen_random_uuid(),
    university_id uuid not null references public.pilot_universities(id),
    renewed_from uuid,
    unique (university_id,id),
    unique (university_id,renewed_from),
    foreign key (university_id,renewed_from) references pilot_private.subscription_periods(university_id,id)
);
create table pilot_private.subscription_versions (
    period_id uuid not null references pilot_private.subscription_periods(id),
    revision integer not null check(revision>0),
    reference text not null check(length(reference) between 1 and 120),
    value numeric(14,2) not null check(value>=0),
    currency text not null check(currency ~ '^[A-Z]{3}$'),
    starts_on date not null,
    ends_on date not null check(ends_on>=starts_on),
    student_seats integer not null check(student_seats between 0 and 100000),
    admin_seats integer not null check(admin_seats between 1 and 100000),
    allocation integer not null check(allocation between 0 and 10000000),
    state text not null check(state in ('draft','confirmed','suspended')),
    notes text not null check(length(notes)<=2000),
    actor_id uuid not null,
    occurred_at timestamptz not null default clock_timestamp(),
    primary key(period_id,revision)
);
create view pilot_private.subscription_current as
    select distinct on (p.id) p.id,p.university_id,p.renewed_from,v.revision,v.reference,v.value,
           v.currency,v.starts_on,v.ends_on,v.student_seats,v.admin_seats,v.allocation,v.state,v.notes,v.occurred_at
    from pilot_private.subscription_periods p join pilot_private.subscription_versions v on v.period_id=p.id
    order by p.id,v.revision desc;

alter table pilot_private.inference_requests add column commercial_period_id uuid,
    add column commercial_epoch bigint,
    add foreign key (university_id,commercial_period_id)
        references pilot_private.subscription_periods(university_id,id);
create index pilot_commercial_holds on pilot_private.inference_requests(commercial_period_id,expires_at)
    where state in ('active','queued') and commercial_period_id is not null;

create table pilot_private.commercial_credit_events (
    id bigint generated always as identity primary key,
    university_id uuid not null,
    period_id uuid not null,
    request_id uuid references pilot_private.inference_requests(id),
    action text not null check(action in ('allocate','adjust','reserve','consume','release','expire')),
    units bigint not null,
    actor_id uuid,
    reason text not null,
    occurred_at timestamptz not null default clock_timestamp(),
    foreign key (university_id,period_id) references pilot_private.subscription_periods(university_id,id),
    check ((action in ('reserve','consume','release'))=(request_id is not null)),
    check ((action in ('reserve','consume','release') and units=1) or
           (action in ('allocate','expire') and units>=0) or (action='adjust' and units<>0))
);
create index pilot_credit_period on pilot_private.commercial_credit_events(period_id,id);
create unique index pilot_credit_reserve_once on pilot_private.commercial_credit_events(request_id)
    where action='reserve';
create unique index pilot_credit_terminal_once on pilot_private.commercial_credit_events(request_id)
    where action in ('consume','release');
create unique index pilot_credit_period_once on pilot_private.commercial_credit_events(period_id,action)
    where action in ('allocate','expire');

create table pilot_private.platform_audit (
    id bigint generated always as identity primary key,
    university_id uuid references public.pilot_universities(id),
    application_id uuid references pilot_private.university_applications(id),
    actor_id uuid not null,
    action text not null,
    reason text not null check(length(reason)<=500),
    before_state jsonb not null default '{}',
    after_state jsonb not null default '{}',
    occurred_at timestamptz not null default clock_timestamp()
);
alter table pilot_private.platform_onboarding_audit add column platform_audit_id bigint unique
    references pilot_private.platform_audit(id);

create table pilot_private.platform_application_notes (
    id bigint generated always as identity primary key,
    application_id uuid not null references pilot_private.university_applications(id),
    actor_id uuid not null,
    note text not null check(length(btrim(note)) between 1 and 1500),
    occurred_at timestamptz not null default clock_timestamp()
);

do $$
declare item text;
begin
    foreach item in array array['legacy_pilot_access','subscription_periods','subscription_versions',
        'commercial_credit_events','platform_audit','platform_application_notes'] loop
        execute format('alter table pilot_private.%I enable row level security',item);
        execute format('revoke all on pilot_private.%I from public,anon,authenticated,service_role',item);
    end loop;
end $$;

create function pilot_private.commercial_immutable() returns trigger
language plpgsql set search_path='' as $$
begin
    raise insufficient_privilege using message='Historical platform records are append-only';
end $$;
create trigger platform_audit_immutable before update or delete on pilot_private.platform_audit
    for each row execute function pilot_private.commercial_immutable();
create trigger platform_onboarding_audit_immutable before update or delete on pilot_private.platform_onboarding_audit
    for each row execute function pilot_private.commercial_immutable();
create trigger platform_contract_version_immutable before update or delete on pilot_private.subscription_versions
    for each row execute function pilot_private.commercial_immutable();
create trigger platform_credit_events_immutable before update or delete on pilot_private.commercial_credit_events
    for each row execute function pilot_private.commercial_immutable();
create trigger platform_application_notes_immutable before update or delete on pilot_private.platform_application_notes
    for each row execute function pilot_private.commercial_immutable();

create function pilot_private.contract_day(p_at timestamptz) returns date
language sql immutable set search_path='' as $$
    select (p_at at time zone 'Asia/Kuala_Lumpur')::date
$$;
create function pilot_private.contract_end(p_date date) returns timestamptz
language sql immutable set search_path='' as $$
    select ((p_date+1)::timestamp at time zone 'Asia/Kuala_Lumpur')
$$;
create function pilot_private.contract_state(p_state text,p_start date,p_end date,p_at timestamptz) returns text
language sql stable set search_path='' as $$
    select case when p_state='draft' then 'draft'
        when p_end<pilot_private.contract_day(p_at) then 'expired'
        when p_state='suspended' then 'suspended'
        when p_start>pilot_private.contract_day(p_at) then 'scheduled' else 'active' end
$$;
create function pilot_private.effective_subscription(p_university uuid,p_at timestamptz)
returns pilot_private.subscription_current language sql stable set search_path='' as $$
    select v.* from pilot_private.subscription_current v
    where v.university_id=p_university and v.state='confirmed'
        and pilot_private.contract_day(p_at) between v.starts_on and v.ends_on
    order by v.starts_on desc limit 1
$$;
create function pilot_private.university_contract_eligible(p_university uuid,p_at timestamptz) returns boolean
language sql stable set search_path='' as $$
    select (pilot_private.effective_subscription(p_university,p_at)).id is not null
        or (exists(select 1 from pilot_private.legacy_pilot_access where university_id=p_university)
            and not exists(select 1 from pilot_private.subscription_current v where v.university_id=p_university
                and v.state<>'draft' and v.starts_on<=pilot_private.contract_day(p_at)))
$$;

create or replace function pilot_private.active_role(p_university uuid)
returns text language sql security definer set search_path='' as $$
    select m.role from public.pilot_memberships m join public.pilot_universities u on u.id=m.university_id
    where (m.university_id,m.user_id)=(p_university,auth.uid())
        and coalesce(auth.jwt()->>'is_anonymous','false')='false'
        and m.status='active' and (m.expires_at is null or m.expires_at>clock_timestamp())
        and ((u.status='active' and pilot_private.university_contract_eligible(u.id,clock_timestamp()))
          or (u.status='setup_only' and m.role='university_admin' and exists(
            select 1 from pilot_private.dashboard_access d where
                (d.university_id,d.user_id,d.access_kind)=(m.university_id,m.user_id,'owner'))))
$$;

create function pilot_private.contract_seat_limits(p_university uuid,p_at timestamptz)
returns public.pilot_entitlements language sql stable set search_path='' as $$
    select e.university_id,least(e.rollout_seat_cap,v.students),least(e.admin_seat_cap,v.admins)
    from public.pilot_entitlements e
    cross join lateral (select min(student_seats) as students,min(admin_seats) as admins
        from pilot_private.subscription_current s
        where s.university_id=e.university_id and s.state<>'draft' and s.ends_on>=pilot_private.contract_day(p_at)
    ) v where e.university_id=p_university
$$;
create function pilot_private.lock_contract_capacity(p_university uuid,p_setup boolean)
returns public.pilot_entitlements language plpgsql set search_path='' as $$
declare university_status text;
begin
    update pilot_private.platform_student_capacity set singleton=true where singleton;
    if not found then raise exception 'Pilot seat lock unavailable'; end if;
    select u.status into university_status
    from public.pilot_universities u join public.pilot_entitlements e on e.university_id=u.id
    where u.id=p_university for update of e for share of u;
    if (university_status='active' and pilot_private.university_contract_eligible(p_university,clock_timestamp()))
        or (p_setup and university_status='setup_only' and pilot_private.team_is_owner(p_university)) then
        return pilot_private.contract_seat_limits(p_university,clock_timestamp());
    end if;
    return null;
end $$;
create or replace function pilot_private.lock_capacity(p_university uuid) returns public.pilot_entitlements
language sql set search_path='' as $$
    select * from pilot_private.lock_contract_capacity(p_university,false)
$$;
create or replace function pilot_private.lock_setup_capacity(p_university uuid) returns public.pilot_entitlements
language sql set search_path='' as $$
    select * from pilot_private.lock_contract_capacity(p_university,true)
$$;
create or replace function pilot_private.student_capacity(p_university uuid,p_at timestamptz)
returns jsonb language sql stable set search_path='' as $$
    select jsonb_build_object('allowance',e.rollout_seat_cap,'occupied',t.active,'reserved',t.reserved,
        'available',greatest(0,e.rollout_seat_cap-t.active-t.reserved),
        'admissible',greatest(0,least(e.rollout_seat_cap-t.active-t.reserved,cap.rollout_student_cap-g.active-g.reserved)))
    from pilot_private.contract_seat_limits(p_university,p_at) e
    cross join pilot_private.platform_student_capacity cap
    cross join lateral pilot_private.seats(p_university,'student',p_at) t
    cross join lateral pilot_private.seats(null,'student',p_at) g where cap.singleton
$$;

create function pilot_private.platform_seats(p_university uuid,p_at timestamptz) returns jsonb
language sql stable set search_path='' as $$
    select jsonb_build_object('student',jsonb_build_object('contracted',v.student_seats,'pilot_limit',raw.rollout_seat_cap,
        'effective_limit',limits.rollout_seat_cap,'occupied',s.active,'reserved',s.reserved,
        'available',case when u.status='setup_only' or (u.status='active' and pilot_private.university_contract_eligible(u.id,p_at))
            then greatest(0,least(limits.rollout_seat_cap-s.active-s.reserved,cap.rollout_student_cap-g.active-g.reserved))
            else 0 end),
        'administrator',jsonb_build_object('contracted',v.admin_seats,'pilot_limit',raw.admin_seat_cap,
        'effective_limit',limits.admin_seat_cap,'occupied',a.active,'reserved',a.reserved,
        'available',case when u.status='setup_only' or (u.status='active' and pilot_private.university_contract_eligible(u.id,p_at))
            then greatest(0,limits.admin_seat_cap-a.active-a.reserved) else 0 end))
    from public.pilot_entitlements raw join public.pilot_universities u on u.id=raw.university_id
    cross join pilot_private.platform_student_capacity cap
    cross join lateral pilot_private.contract_seat_limits(p_university,p_at) limits
    left join lateral pilot_private.effective_subscription(p_university,p_at) v on true
    cross join lateral pilot_private.seats(p_university,'student',p_at) s
    cross join lateral pilot_private.seats(p_university,'university_admin',p_at) a
    cross join lateral pilot_private.seats(null,'student',p_at) g
    where raw.university_id=p_university and cap.singleton
$$;

create function pilot_private.credit_balance(p_period uuid,p_at timestamptz) returns jsonb
language sql stable set search_path='' as $$
    select jsonb_build_object('allocated',t.allocated,'adjusted',t.adjusted,'consumed',t.consumed,
        'reserved',h.reserved,'expired',t.expired,'available',
        case when pilot_private.contract_state(v.state,v.starts_on,v.ends_on,p_at)='active'
            and u.status='active' then greatest(0,t.allocated+t.adjusted-t.consumed-h.reserved-t.expired) else 0 end)
    from pilot_private.subscription_current v join public.pilot_universities u on u.id=v.university_id
    cross join lateral (
        select coalesce(sum(units) filter(where action='allocate'),0) as allocated,
            coalesce(sum(units) filter(where action='adjust'),0) as adjusted,
            coalesce(sum(units) filter(where action='consume'),0) as consumed,
            coalesce(sum(units) filter(where action='expire'),0) as expired
        from pilot_private.commercial_credit_events where period_id=v.id
    ) t
    cross join lateral (
        select count(*) as reserved from pilot_private.inference_requests r
        where r.commercial_period_id=v.id and r.commercial_epoch=u.contract_epoch
            and r.state in ('active','queued') and r.expires_at>p_at
            and pilot_private.contract_state(v.state,v.starts_on,v.ends_on,p_at)='active' and u.status='active'
    ) h where v.id=p_period
$$;

create function pilot_private.close_expired_credits(p_university uuid,p_at timestamptz) returns void
language plpgsql set search_path='' as $$
declare period record; balance jsonb;
begin
    for period in
        select v.id,v.university_id from pilot_private.subscription_current v
        where v.state<>'draft' and v.ends_on<pilot_private.contract_day(p_at)
            and (p_university is null or v.university_id=p_university)
            and not exists(select 1 from pilot_private.commercial_credit_events e where e.period_id=v.id and e.action='expire')
        order by v.university_id,v.ends_on,v.id
    loop
        perform 1 from public.pilot_universities where id=period.university_id for update;
        balance:=pilot_private.credit_balance(period.id,p_at);
        insert into pilot_private.commercial_credit_events(university_id,period_id,action,units,reason)
        values(period.university_id,period.id,'expire',
            greatest(0,(balance->>'allocated')::bigint+(balance->>'adjusted')::bigint-(balance->>'consumed')::bigint),
            'Unused credits expired at the end of the contract period')
        on conflict do nothing;
    end loop;
end $$;

create function pilot_private.commercial_hold_current(p_request pilot_private.inference_requests,p_at timestamptz)
returns boolean language sql stable set search_path='' as $$
    select exists(select 1 from public.pilot_universities u where u.id=p_request.university_id and u.status='active'
        and pilot_private.university_contract_eligible(u.id,p_at)
        and p_request.commercial_period_id is not distinct from (pilot_private.effective_subscription(u.id,p_at)).id
        and (p_request.commercial_period_id is null or p_request.commercial_epoch=u.contract_epoch))
$$;

create function pilot_private.guard_commercial_request() returns trigger
language plpgsql set search_path='' as $$
declare moment timestamptz:=clock_timestamp(); term pilot_private.subscription_current; available bigint;
begin
    if tg_op='INSERT' then
        term:=pilot_private.effective_subscription(new.university_id,moment);
        if term.id is null then
            if not pilot_private.university_contract_eligible(new.university_id,moment) then
                raise sqlstate 'UFC01' using message='Subscription unavailable';
            end if;
            return new;
        end if;
        available:=(pilot_private.credit_balance(term.id,moment)->>'available')::bigint;
        if coalesce(available,0)<1 then raise sqlstate 'UFC02' using message='University credit balance exhausted'; end if;
        new.commercial_period_id:=term.id;
        select contract_epoch into new.commercial_epoch from public.pilot_universities where id=new.university_id;
        new.expires_at:=least(new.expires_at,pilot_private.contract_end(term.ends_on));
    elsif new.state in ('active','completed') and old.state is distinct from new.state then
        if not pilot_private.commercial_hold_current(old,moment) then
            raise sqlstate 'UFC01' using message='Subscription changed during inference';
        end if;
        if old.commercial_period_id is not null then
            term:=pilot_private.effective_subscription(old.university_id,moment);
            new.expires_at:=least(new.expires_at,pilot_private.contract_end(term.ends_on));
            if old.expires_at<=moment then raise sqlstate 'UFC01' using message='Commercial reservation expired'; end if;
            if new.state='completed' and new.answer_credit and not exists(
                select 1 from public.pilot_turns t join pilot_private.final_answers f using(university_id,owner_id,conversation_id,turn)
                where (t.university_id,t.owner_id,t.conversation_id,t.turn)=
                    (old.university_id,old.owner_id,new.result_conversation,new.result_turn)
                    and t.status='answered' and t.citation_count>0
            ) then
                raise sqlstate 'UFC03' using message='Commercial settlement requires a saved verified answer';
            end if;
        end if;
    end if;
    return new;
end $$;
create trigger pilot_commercial_admission before insert or update of state
    on pilot_private.inference_requests for each row execute function pilot_private.guard_commercial_request();

create function pilot_private.record_commercial_request() returns trigger
language plpgsql set search_path='' as $$
declare kind text; note text;
begin
    if new.commercial_period_id is null then return new; end if;
    if tg_op='INSERT' then
        kind:='reserve'; note:='Inference request admitted';
    elsif old.state in ('active','queued') and new.state in ('completed','failed','expired') then
        if new.state='completed' and new.answer_credit then
            kind:='consume'; note:='Verified final answer saved';
        else
            kind:='release';
            note:=case new.state when 'completed' then 'Completed without a successful answer'
                when 'expired' then 'Reservation expired' else 'Inference request failed' end;
        end if;
    else
        return new;
    end if;
    insert into pilot_private.commercial_credit_events(university_id,period_id,request_id,action,units,actor_id,reason)
    values(new.university_id,new.commercial_period_id,new.id,kind,1,new.owner_id,note);
    return new;
end $$;
create trigger pilot_commercial_bookkeeping after insert or update of state
    on pilot_private.inference_requests for each row execute function pilot_private.record_commercial_request();

create function pilot_private.lock_platform_university(p_university uuid) returns public.pilot_universities
language plpgsql set search_path='' as $$
declare item public.pilot_universities;
begin
    update pilot_private.platform_student_capacity set singleton=true where singleton;
    if not found then raise exception 'Pilot seat lock unavailable'; end if;
    select * into item from public.pilot_universities where id=p_university for update;
    return item;
end $$;
create function pilot_private.audit_platform(p_university uuid,p_application uuid,p_action text,p_reason text,
    p_before jsonb,p_after jsonb) returns bigint language sql set search_path='' as $$
    insert into pilot_private.platform_audit(university_id,application_id,actor_id,action,reason,before_state,after_state)
    values(p_university,p_application,auth.uid(),p_action,p_reason,p_before,p_after) returning id
$$;
create function pilot_private.contract_audit_fields(p_term pilot_private.subscription_current) returns jsonb
language sql stable set search_path='' as $$
    select case when p_term.id is null then '{}'::jsonb else jsonb_build_object(
        'period_id',p_term.id,'revision',p_term.revision,'state',p_term.state,'starts_on',p_term.starts_on,
        'ends_on',p_term.ends_on,'student_seats',p_term.student_seats,'admin_seats',p_term.admin_seats,
        'allocation',p_term.allocation,'value',p_term.value,'currency',p_term.currency) end
$$;
create function pilot_private.contract_fits(p_university uuid,p_students integer,p_admins integer,p_at timestamptz)
returns boolean language sql stable set search_path='' as $$
    select (select active+reserved<=p_students from pilot_private.seats(p_university,'student',p_at))
       and (select active+reserved<=p_admins from pilot_private.seats(p_university,'university_admin',p_at))
$$;

create function pilot_private.save_platform_contract(p_university uuid,p_data jsonb,p_reason text)
returns jsonb language plpgsql set search_path='' as $$
declare previous pilot_private.subscription_current; next_term pilot_private.subscription_current;
    item public.pilot_universities; term_id uuid; source_id uuid; next_revision integer;
    first_date date; last_date date; term_state text; reference text; notes text;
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
        student_seats,admin_seats,allocation,state,notes,actor_id)
    values(term_id,next_revision,reference,cost,currency,first_date,last_date,students,admins,credits,term_state,notes,auth.uid());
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

create or replace function pilot_private.university_contract_eligible(p_university uuid,p_at timestamptz) returns boolean
language sql stable set search_path='' as $$
    select exists(select 1 from pilot_private.effective_subscription(p_university,p_at) v
            where v.id is not null and pilot_private.contract_fits(p_university,v.student_seats,v.admin_seats,p_at))
        or (exists(select 1 from pilot_private.legacy_pilot_access where university_id=p_university)
            and not exists(select 1 from pilot_private.subscription_current v where v.university_id=p_university
                and v.state<>'draft' and v.starts_on<=pilot_private.contract_day(p_at)))
$$;

create function pilot_private.adjust_platform_credits(p_university uuid,p_period uuid,p_units integer,p_reason text)
returns jsonb language plpgsql set search_path='' as $$
declare item public.pilot_universities; term pilot_private.subscription_current;
    before_balance jsonb; after_balance jsonb; moment timestamptz;
begin
    if p_units is null or p_units=0 or p_units not between -10000000 and 10000000 then
        return jsonb_build_object('error','invalid_input');
    end if;
    item:=pilot_private.lock_platform_university(p_university);
    if item.id is null then return jsonb_build_object('error','university_unavailable'); end if;
    moment:=clock_timestamp();
    select * into term from pilot_private.subscription_current where (id,university_id)=(p_period,p_university);
    if term.id is null or term.state='draft' or term.ends_on<pilot_private.contract_day(moment) then
        return jsonb_build_object('error','subscription_unavailable');
    end if;
    before_balance:=pilot_private.credit_balance(p_period,moment);
    if (before_balance->>'allocated')::bigint+(before_balance->>'adjusted')::bigint
          -(before_balance->>'consumed')::bigint-(before_balance->>'reserved')::bigint+p_units<0 then
        return jsonb_build_object('error','credit_adjustment_exceeds_balance');
    end if;
    insert into pilot_private.commercial_credit_events(university_id,period_id,action,units,actor_id,reason)
        values(p_university,p_period,'adjust',p_units,auth.uid(),p_reason);
    after_balance:=pilot_private.credit_balance(p_period,moment);
    perform pilot_private.audit_platform(p_university,null,'credit_adjusted',p_reason,
        before_balance||jsonb_build_object('period_id',p_period),after_balance||jsonb_build_object('period_id',p_period));
    return jsonb_build_object('status','saved','balance',after_balance);
end $$;

create function pilot_private.set_platform_university_status(p_university uuid,p_action text,p_reason text)
returns jsonb language plpgsql set search_path='' as $$
declare item public.pilot_universities; next_status text; registration uuid;
begin
    item:=pilot_private.lock_platform_university(p_university);
    if item.id is null then return jsonb_build_object('error','university_unavailable'); end if;
    select university_id into registration from pilot_private.university_onboarding where university_id=p_university
        and status='activated';
    if p_action='suspend' and item.status='active' then
        next_status:='suspended';
    elsif p_action='reactivate' and item.status='suspended' then
        if not pilot_private.university_contract_eligible(p_university,clock_timestamp()) then
            return jsonb_build_object('error','subscription_ineligible');
        end if;
        if not exists(select 1 from pilot_private.legacy_pilot_access where university_id=p_university)
           and (registration is null or not exists(
            select 1 from public.pilot_memberships m join pilot_private.dashboard_access d using(university_id,user_id)
            where m.university_id=p_university and m.role='university_admin' and m.status='active' and d.access_kind='owner'
                and (m.expires_at is null or m.expires_at>clock_timestamp()))) then
            return jsonb_build_object('error','onboarding_incomplete');
        end if;
        if registration is not null then
            perform pg_advisory_xact_lock(hashtextextended(p_university::text,220105));
            if pilot_private.onboarding_requirements(p_university)<>'{"branding":true,"knowledge":true,"students":true}'::jsonb then
                return jsonb_build_object('error','onboarding_incomplete');
            end if;
        end if;
        next_status:='active';
    else
        return jsonb_build_object('error','invalid_state');
    end if;
    update public.pilot_universities set status=next_status,contract_epoch=contract_epoch+1 where id=p_university;
    perform pilot_private.audit_platform(p_university,null,'university_'||p_action,p_reason,
        jsonb_build_object('status',item.status),jsonb_build_object('status',next_status));
    return jsonb_build_object('status','updated','access_status',next_status);
end $$;

create function pilot_private.record_application_note(p_application uuid,p_note text,p_reason text)
returns jsonb language plpgsql set search_path='' as $$
declare note_id bigint;
begin
    if coalesce(length(btrim(p_note)),0) not between 1 and 1500 then return jsonb_build_object('error','invalid_input'); end if;
    perform 1 from pilot_private.university_applications where id=p_application for update;
    if not found then return jsonb_build_object('error','onboarding_unavailable'); end if;
    insert into pilot_private.platform_application_notes(application_id,actor_id,note)
        values(p_application,auth.uid(),btrim(p_note)) returning id into note_id;
    perform pilot_private.audit_platform(null,p_application,'application_note_added',p_reason,'{}',
        jsonb_build_object('note_id',note_id));
    return jsonb_build_object('status','saved');
end $$;

create function pilot_private.run_platform_onboarding(p_application uuid,p_action text,p_slug text,p_worker text,p_reason text)
returns jsonb language plpgsql security definer set search_path='' as $$
declare application pilot_private.university_applications; setup pilot_private.university_onboarding;
    prior_state jsonb; after_state jsonb; audit_id bigint; tenant uuid; invitation uuid; token text; moment timestamptz; requirements jsonb; preexisting public.pilot_invitations;
begin
    if not pilot_private.is_platform_owner() or not coalesce(pilot_private.onboarding_worker(p_worker),false) then
        return jsonb_build_object('error','forbidden');
    end if;
    -- Share the ordering of contract mutations and existing invitation/seat locks.
    update pilot_private.platform_student_capacity set singleton=true where singleton;
    if not found then raise exception 'Pilot seat lock unavailable'; end if;
    select * into application from pilot_private.university_applications where id=p_application for update;
    if not found then return jsonb_build_object('error','onboarding_unavailable'); end if;
    select * into setup from pilot_private.university_onboarding where application_id=p_application for update;
    tenant:=setup.university_id;
    prior_state:=jsonb_strip_nulls(jsonb_build_object('application_status',application.status,
        'onboarding_status',setup.status,'access_status',(select status from public.pilot_universities where id=tenant)));

    if p_action='review' and application.status='submitted' then
        update pilot_private.university_applications set status='under_review' where id=p_application;
    elsif p_action in ('approve','reject') and application.status='under_review' then
        update pilot_private.university_applications set status=case when p_action='approve' then 'approved' else 'rejected' end
            where id=p_application;
    elsif p_action='provision' and application.kind='application' and application.status='approved' and tenant is null then
        if p_slug is null or length(p_slug)>63 or p_slug !~ '^[a-z0-9]+(-[a-z0-9]+)*$' then
            return jsonb_build_object('error','invalid_input');
        end if;
        insert into public.pilot_universities(slug,display_name,status) values(p_slug,application.details->>'university','setup_only')
            on conflict (slug) do nothing returning id into tenant;
        if tenant is null then return jsonb_build_object('error','onboarding_slug_taken'); end if;
        insert into public.pilot_entitlements(university_id) values(tenant);
        insert into pilot_private.university_onboarding(university_id,application_id) values(tenant,p_application);
        perform pilot_private.onboarding_audit(tenant,'university_provisioned');
    elsif p_action in ('invite_owner','resend_owner','revoke_owner') and setup.status='owner_invitation_pending' then
        perform 1 from public.pilot_entitlements where university_id=tenant for update;
        if exists(select 1 from pilot_private.dashboard_access where university_id=tenant and access_kind='owner') then
            return jsonb_build_object('error','invalid_state');
        end if;
        select * into preexisting from public.pilot_invitations where university_id=tenant and role='university_owner'
            and accepted_at is null and revoked_at is null for update;
        if (p_action='invite_owner')=(preexisting.id is not null) then return jsonb_build_object('error','invalid_state'); end if;
        moment:=clock_timestamp();
        if p_action='revoke_owner' then
            update public.pilot_invitations set revoked_at=moment,revoked_by=auth.uid() where id=preexisting.id;
        else
            if (select active+reserved from pilot_private.seats(tenant,'university_admin',moment))
                -(case when preexisting.expires_at>moment then 1 else 0 end)
                >=(pilot_private.contract_seat_limits(tenant,moment)).admin_seat_cap then
                return jsonb_build_object('error','seat_limit');
            end if;
            token:=replace(gen_random_uuid()::text||gen_random_uuid()::text,'-','');
            if preexisting.id is null then
                insert into public.pilot_invitations(university_id,email,role,token_hash,created_by,issued_by_platform,created_at,expires_at)
                    values(tenant,application.details->>'email','university_owner',sha256(convert_to(token,'UTF8')),
                        auth.uid(),true,moment,moment+interval '7 days') returning id into invitation;
            else
                invitation:=preexisting.id;
                update public.pilot_invitations set token_hash=sha256(convert_to(token,'UTF8')),expires_at=moment+interval '7 days'
                    where id=invitation;
            end if;
            perform pilot_private.queue_invitation(invitation,token);
        end if;
        perform pilot_private.onboarding_audit(tenant,'onboarding_'||p_action);
    elsif p_action='activate' and setup.status='awaiting_final_activation' then
        -- Mutations in the existing modules lock the university before source metadata.
        perform 1 from public.pilot_universities where id=tenant and status='setup_only' for update;
        if not found then return jsonb_build_object('error','invalid_state'); end if;
        perform pg_advisory_xact_lock(hashtextextended(tenant::text,220105));
        requirements:=pilot_private.onboarding_requirements(tenant);
        if requirements<>'{"branding":true,"knowledge":true,"students":true}'::jsonb then
            return jsonb_build_object('error','onboarding_incomplete');
        end if;
        if not exists(select 1 from public.pilot_memberships m join pilot_private.dashboard_access d using(university_id,user_id)
            where m.university_id=tenant and m.role='university_admin' and m.status='active' and d.access_kind='owner'
                and (m.expires_at is null or m.expires_at>clock_timestamp())) then
            return jsonb_build_object('error','onboarding_incomplete');
        end if;
        if (pilot_private.effective_subscription(tenant,clock_timestamp())).id is null
            or not pilot_private.university_contract_eligible(tenant,clock_timestamp()) then
            return jsonb_build_object('error','subscription_ineligible');
        end if;
        update public.pilot_universities set status='active',contract_epoch=contract_epoch+1 where id=tenant;
        update pilot_private.university_onboarding set status='activated',activated_at=clock_timestamp() where university_id=tenant;
        perform pilot_private.onboarding_audit(tenant,'university_activated');
    else
        return jsonb_build_object('error','invalid_state');
    end if;
    select jsonb_strip_nulls(jsonb_build_object('application_status',r.status,'onboarding_status',o.status,
        'access_status',u.status)) into after_state
    from pilot_private.university_applications r left join pilot_private.university_onboarding o on o.application_id=r.id
    left join public.pilot_universities u on u.id=o.university_id where r.id=p_application;
    audit_id:=pilot_private.audit_platform(tenant,p_application,p_action,p_reason,prior_state,after_state);
    insert into pilot_private.platform_onboarding_audit(application_id,university_id,actor_id,action,platform_audit_id)
        values(p_application,tenant,auth.uid(),p_action,audit_id);
    return jsonb_build_object('status','updated','university_id',tenant);
end $$;

create or replace function public.pilot_contexts()
returns jsonb language sql stable security definer set search_path='' as $$
    select case when auth.uid() is null or coalesce(auth.jwt()->>'is_anonymous','false')<>'false'
      then jsonb_build_object('error','forbidden')
      else jsonb_build_object('contexts',
        case when pilot_private.is_platform_owner() then
            jsonb_build_array(jsonb_build_object('id','platform','role','platform_owner','name','Platform Owner'))
        else '[]'::jsonb end ||coalesce((
            select jsonb_agg(to_jsonb(c) order by c.name,c.id) from (
                select u.id, u.display_name as name, u.slug,
                    case when pilot_private.team_is_owner(u.id) then 'university_owner' else m.role end as role,
                    o.status as onboarding_status
                from public.pilot_memberships m join public.pilot_universities u on u.id=m.university_id
                left join pilot_private.university_onboarding o on o.university_id=u.id
                where m.user_id=auth.uid() and pilot_private.active_role(u.id) is not null
            ) c),'[]'),
        'restrictions',coalesce((
            select jsonb_agg(jsonb_build_object('status',case when r.status='rejected' then 'rejected'
                when m.status<>'active' then m.status when u.status='suspended' then 'university_suspended'
                when u.status<>'active' then 'inactive'
                when not pilot_private.university_contract_eligible(u.id,clock_timestamp()) then case
                    when exists(select 1 from pilot_private.subscription_current v where v.university_id=u.id
                        and v.state='suspended' and pilot_private.contract_day(clock_timestamp()) between v.starts_on and v.ends_on)
                        then 'subscription_suspended'
                    when not exists(select 1 from pilot_private.subscription_current v where v.university_id=u.id
                        and v.state='confirmed' and pilot_private.contract_day(clock_timestamp()) between v.starts_on and v.ends_on)
                        and exists(select 1 from pilot_private.subscription_current v where v.university_id=u.id
                            and v.state<>'draft' and v.ends_on<pilot_private.contract_day(clock_timestamp()))
                        then 'subscription_expired'
                    else 'subscription_unavailable' end
                else 'expired' end,'name',u.display_name) order by u.display_name)
            from public.pilot_memberships m join public.pilot_universities u on u.id=m.university_id
            left join pilot_private.student_registrations r
                on (r.university_id,r.user_id)=(m.university_id,m.user_id)
            where m.user_id=auth.uid() and pilot_private.active_role(u.id) is null),'[]')) end
$$;

create or replace function public.pilot_platform_onboarding(p_application uuid,p_action text,p_slug text,p_worker text)
returns jsonb language sql security definer set search_path='' as $$
    select pilot_private.run_platform_onboarding(p_application,p_action,p_slug,p_worker,'Local onboarding operation')
$$;

create table pilot_private.platform_command_keys (
    actor_id uuid not null,key uuid not null,digest bytea not null,result jsonb not null,
    primary key(actor_id,key)
);
alter table pilot_private.platform_command_keys enable row level security;
revoke all on pilot_private.platform_command_keys from public,anon,authenticated,service_role;

create function public.pilot_platform_write(p_action text,p_target uuid,p_data jsonb,p_key uuid,p_worker text)
returns jsonb language plpgsql security definer set search_path='' as $$
declare outcome jsonb; prior pilot_private.platform_command_keys; fingerprint bytea; reason text;
begin
    if not pilot_private.is_platform_owner() then return jsonb_build_object('error','forbidden'); end if;
    reason:=btrim(p_data->>'reason');
    if p_target is null or p_key is null or p_action is null or jsonb_typeof(p_data) is distinct from 'object'
        or p_data->'confirm' is distinct from 'true'::jsonb or coalesce(length(reason),0) not between 3 and 500 then
        return jsonb_build_object('error','invalid_input');
    end if;
    fingerprint:=sha256(convert_to(jsonb_build_array(p_action,p_target,p_data)::text,'UTF8'));
    perform pg_advisory_xact_lock(hashtextextended(auth.uid()::text||p_key::text,220118));
    select * into prior from pilot_private.platform_command_keys where actor_id=auth.uid() and key=p_key;
    if prior.key is not null then
        if prior.digest<>fingerprint then return jsonb_build_object('error','idempotency_conflict'); end if;
        return prior.result;
    end if;
    if p_action='contract_save' then
        outcome:=pilot_private.save_platform_contract(p_target,p_data,reason);
    elsif p_action='credit_adjust' then
        begin
            outcome:=pilot_private.adjust_platform_credits(p_target,(p_data->>'period_id')::uuid,(p_data->>'units')::integer,reason);
        exception when data_exception then return jsonb_build_object('error','invalid_input'); end;
    elsif p_action in ('suspend','reactivate') then
        outcome:=pilot_private.set_platform_university_status(p_target,p_action,reason);
    elsif p_action='application_note' then
        outcome:=pilot_private.record_application_note(p_target,p_data->>'note',reason);
    elsif p_action in ('review','approve','reject','provision','invite_owner','resend_owner','revoke_owner','activate') then
        outcome:=pilot_private.run_platform_onboarding(p_target,p_action,p_data->>'slug',p_worker,reason);
    else
        return jsonb_build_object('error','invalid_input');
    end if;
    if not outcome?'error' then
        insert into pilot_private.platform_command_keys values(auth.uid(),p_key,fingerprint,outcome);
    end if;
    return outcome;
end $$;

create function pilot_private.subscription_snapshot(p_university uuid,p_at timestamptz) returns jsonb
language sql stable set search_path='' as $$
    select jsonb_build_object('status',pilot_private.contract_state(v.state,v.starts_on,v.ends_on,p_at),
        'starts_on',v.starts_on,'ends_on',v.ends_on,'contracted_student_seats',v.student_seats,
        'contracted_admin_seats',v.admin_seats,'credits',pilot_private.credit_balance(v.id,p_at))
    from pilot_private.subscription_current v where v.university_id=p_university
    order by case
       when v.state<>'draft' and pilot_private.contract_day(p_at) between v.starts_on and v.ends_on then 0
       when v.state<>'draft' and v.starts_on>pilot_private.contract_day(p_at) then 1
       when v.state<>'draft' then 2 else 3 end,
       case when v.starts_on>pilot_private.contract_day(p_at) then v.starts_on end,
       v.ends_on desc,v.id limit 1
$$;
create function pilot_private.platform_outcomes(p_university uuid,p_at timestamptz) returns jsonb
language sql stable set search_path='' as $$
    select jsonb_build_object('accepted_attempts',count(*),
        'successful_answers',count(*) filter(where state='completed' and answer_credit),
        'unanswered',count(*) filter(where state='completed' and not answer_credit),
        'technical_failures',count(*) filter(where state='failed' and failure in (
            'provider_timeout','provider_unavailable','provider_output','provider_input_limit',
            'provider_configuration','required_review_unavailable','inference_failed')))
    from pilot_private.inference_requests where (p_university is null or university_id=p_university)
        and admitted_at>=p_at-interval '30 days'
$$;
create function pilot_private.platform_overview(p_at timestamptz) returns jsonb
language sql stable set search_path='' as $$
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
        'credits',(select jsonb_build_object('allocated',coalesce(sum((b->>'allocated')::bigint),0),
            'consumed',coalesce(sum((b->>'consumed')::bigint),0),'reserved',coalesce(sum((b->>'reserved')::bigint),0),
            'available',coalesce(sum((b->>'available')::bigint),0)) from (
                select pilot_private.credit_balance(id,p_at) b from pilot_private.subscription_current
                where pilot_private.contract_state(state,starts_on,ends_on,p_at)='active') v),
        'usage',pilot_private.platform_outcomes(null,p_at))
$$;
create view pilot_private.platform_audit_read as
    select 'platform'::text as source,id,university_id,application_id,actor_id,action,reason,before_state,after_state,occurred_at
        from pilot_private.platform_audit
    union all
    select 'onboarding',id,university_id,application_id,actor_id,action,null,'{}'::jsonb,'{}'::jsonb,occurred_at
        from pilot_private.platform_onboarding_audit where platform_audit_id is null;

create function public.pilot_platform_read(p_view text,p_filter jsonb)
returns jsonb language plpgsql security definer set search_path='' as $$
declare answer jsonb; moment timestamptz:=clock_timestamp(); term_id uuid; at_university uuid;
    hint text; status_filter text; skip integer; offset_count integer;
begin
    if not pilot_private.is_platform_owner() then return jsonb_build_object('error','forbidden'); end if;
    if jsonb_typeof(p_filter) is distinct from 'object' then return jsonb_build_object('error','invalid_input'); end if;
    begin
        term_id:=(p_filter->>'period_id')::uuid; at_university:=(p_filter->>'university_id')::uuid;
        offset_count:=coalesce((p_filter->>'offset')::integer,0);
    exception when data_exception then return jsonb_build_object('error','invalid_input'); end;
    if offset_count<0 or offset_count>100000 then return jsonb_build_object('error','invalid_input'); end if;
    hint:=left(lower(btrim(coalesce(p_filter->>'search',''))),120);
    status_filter:=nullif(p_filter->>'status','');
    if p_view='overview' then
        return pilot_private.platform_overview(moment)||jsonb_build_object('recent_activity',(
            select coalesce(jsonb_agg(to_jsonb(q) order by q.occurred_at desc,q.source,q.id desc),'[]') from (
                select source,id,university_id,application_id,action,occurred_at from pilot_private.platform_audit_read
                order by occurred_at desc,source,id desc limit 8) q));
    elsif p_view='applications' then
        select coalesce(jsonb_agg(to_jsonb(q) order by q.created_at desc,q.id desc),'[]') into answer from (
            select r.id,r.kind,r.status,r.details,r.created_at,o.university_id,o.status as onboarding_status,
                u.status as access_status,i.expires_at as invitation_expires_at,
                (select coalesce(jsonb_agg(to_jsonb(n) order by n.occurred_at desc,n.id desc),'[]') from (
                    select id,note,actor_id,occurred_at from pilot_private.platform_application_notes
                    where application_id=r.id order by occurred_at desc,id desc limit 50) n) as review_notes
            from pilot_private.university_applications r
            left join pilot_private.university_onboarding o on o.application_id=r.id
            left join public.pilot_universities u on u.id=o.university_id
            left join public.pilot_invitations i on i.university_id=u.id and i.role='university_owner'
                and i.accepted_at is null and i.revoked_at is null
            where (status_filter is null or r.status=status_filter)
                and strpos(lower(concat_ws(' ',r.details->>'university',r.details->>'country',
                    r.details->>'representative',r.details->>'website',r.kind)),hint)>0
            order by r.created_at desc,r.id desc limit 51 offset offset_count
        ) q;
    elsif p_view='universities' then
        select coalesce(jsonb_agg(to_jsonb(q) order by q.name,q.id),'[]') into answer from (
            select u.id,u.slug,u.display_name as name,u.status as access_status,u.created_at,
                a.details->>'country' as country,a.status as application_status,o.status as onboarding_status,o.activated_at,
                (select coalesce(p.name,au.email) from pilot_private.dashboard_access d
                    join public.pilot_memberships m using(university_id,user_id)
                    join auth.users au on au.id=d.user_id left join public.student_profiles p on p.owner_id=d.user_id
                    where d.university_id=u.id and d.access_kind='owner' and m.status='active'
                        and (m.expires_at is null or m.expires_at>moment)
                    order by m.activated_at,d.user_id limit 1) as owner,
                pilot_private.university_contract_eligible(u.id,moment) as eligible,
                pilot_private.subscription_snapshot(u.id,moment) as subscription,
                pilot_private.platform_seats(u.id,moment) as seats
            from public.pilot_universities u
            left join pilot_private.university_onboarding o on o.university_id=u.id
            left join pilot_private.university_applications a on a.id=o.application_id
            where (status_filter is null or u.status=status_filter) and (at_university is null or u.id=at_university)
                and strpos(lower(concat_ws(' ',u.display_name,u.slug,a.details->>'country')),hint)>0
            order by u.display_name,u.id limit 51 offset offset_count
        ) q;
    elsif p_view='subscriptions' then
        select coalesce(jsonb_agg(to_jsonb(q) order by q.starts_on desc,q.id),'[]') into answer from (
            select v.*,u.display_name as university,
                pilot_private.contract_state(v.state,v.starts_on,v.ends_on,moment) as status
            from pilot_private.subscription_current v join public.pilot_universities u on u.id=v.university_id
            where (at_university is null or v.university_id=at_university) and (term_id is null or v.id=term_id)
                and (status_filter is null or pilot_private.contract_state(v.state,v.starts_on,v.ends_on,moment)=status_filter)
                and strpos(lower(concat_ws(' ',u.display_name,v.reference)),hint)>0
            order by v.starts_on desc,v.id limit 51 offset offset_count
        ) q;
        if term_id is not null then
            return jsonb_build_object('items',answer,'versions',coalesce((
                select jsonb_agg(to_jsonb(q) order by q.revision desc) from (
                    select * from pilot_private.subscription_versions where period_id=term_id
                    order by revision desc limit 100 offset offset_count) q),'[]'));
        end if;
    elsif p_view='credits' then
        -- Close ended periods on first platform ledger access. Access and available
        -- balance themselves use the clock and do not wait for this bookkeeping.
        if at_university is not null then perform pilot_private.close_expired_credits(at_university,moment); end if;
        if term_id is not null then
            return jsonb_build_object('balance',pilot_private.credit_balance(term_id,moment),'items',coalesce((
                select jsonb_agg(to_jsonb(q) order by q.id desc) from (
                    select id,action,units,actor_id,reason,occurred_at from pilot_private.commercial_credit_events
                    where period_id=term_id and (at_university is null or university_id=at_university)
                    order by id desc limit 51 offset offset_count) q),'[]'));
        end if;
        select coalesce(jsonb_agg(to_jsonb(q) order by q.starts_on desc,q.id),'[]') into answer from (
            select v.id,v.university_id,u.display_name as university,v.reference,v.starts_on,v.ends_on,
                pilot_private.contract_state(v.state,v.starts_on,v.ends_on,moment) as status,
                pilot_private.credit_balance(v.id,moment) as balance,
                pilot_private.platform_outcomes(v.university_id,moment) as usage
            from pilot_private.subscription_current v join public.pilot_universities u on u.id=v.university_id
            where v.state<>'draft' and (at_university is null or v.university_id=at_university)
                and strpos(lower(concat_ws(' ',u.display_name,v.reference)),hint)>0
            order by v.starts_on desc,v.id limit 51 offset offset_count
        ) q;
    elsif p_view='audit' then
        select coalesce(jsonb_agg(to_jsonb(q) order by q.occurred_at desc,q.source,q.id desc),'[]') into answer from (
            select r.*,u.display_name as university from pilot_private.platform_audit_read r
            left join public.pilot_universities u on u.id=r.university_id
            where (at_university is null or r.university_id=at_university)
                and strpos(lower(concat_ws(' ',r.action,u.display_name)),hint)>0
            order by r.occurred_at desc,r.source,r.id desc limit 51 offset offset_count
        ) q;
    elsif p_view='settings' then
        return jsonb_build_object('timezone','Asia/Kuala_Lumpur','contract_mode','manual',
            'pilot_student_rollout_cap',(select rollout_student_cap from pilot_private.platform_student_capacity),
            'inference_enabled',(select enabled from pilot_private.inference_control),
            'suggested_initial_credits',100);
    else
        return jsonb_build_object('error','platform_unavailable');
    end if;
    skip:=jsonb_array_length(answer);
    return jsonb_build_object('items',case when skip=51 then answer-50 else answer end,
        'next_offset',case when skip=51 then offset_count+50 end);
end $$;

alter function public.pilot_team_settings(uuid) set schema pilot_private;
revoke all on function pilot_private.pilot_team_settings(uuid) from public,anon,authenticated,service_role;
create function public.pilot_team_settings(p_university uuid) returns jsonb
language plpgsql stable security definer set search_path='' as $$
declare original jsonb; projection jsonb; moment timestamptz:=statement_timestamp();
begin
    original:=pilot_private.pilot_team_settings(p_university);
    if original?'error' then return original; end if;
    projection:=pilot_private.subscription_snapshot(p_university,moment);
    if projection is null then return original; end if;
    return original||jsonb_build_object('subscription',coalesce(projection,original->'subscription'),
        'commercial_seats',pilot_private.platform_seats(p_university,moment));
end $$;

alter function public.pilot_admin_overview(uuid) set schema pilot_private;
revoke all on function pilot_private.pilot_admin_overview(uuid) from public,anon,authenticated,service_role;
create function public.pilot_admin_overview(p_university uuid) returns jsonb
language plpgsql stable security definer set search_path='' as $$
declare original jsonb; projection jsonb; moment timestamptz:=statement_timestamp();
begin
    original:=pilot_private.pilot_admin_overview(p_university);
    if original?'error' then return original; end if;
    projection:=pilot_private.subscription_snapshot(p_university,moment);
    if projection is null then return original; end if;
    return original||jsonb_build_object('subscription',projection,'credit_balance',projection->'credits',
        'commercial_seats',pilot_private.platform_seats(p_university,moment));
end $$;

create function pilot_private.platform_reserve(p_university uuid,p_worker text,p_key uuid,p_fingerprint text,
    p_conversation uuid,p_bound boolean)
returns jsonb language plpgsql set search_path='' as $$
declare result jsonb;
begin
    if not exists(select 1 from public.pilot_universities where id=p_university and status='active') then
        return jsonb_build_object('error','forbidden');
    end if;
    result:=pilot_private.reserve_student_question(p_university,p_worker,p_key,p_fingerprint,p_conversation,p_bound);
    if result?'id' and exists(select 1 from pilot_private.inference_requests r
        where (r.id,r.university_id,r.owner_id)=((result->>'id')::uuid,p_university,auth.uid())
            and r.commercial_period_id is not null) then
        return result||jsonb_build_object('commercial',true);
    end if;
    return result;
exception when sqlstate 'UFC01' then return jsonb_build_object('error','subscription_changed');
    when sqlstate 'UFC02' then return jsonb_build_object('error','university_credits_exhausted');
end $$;
create or replace function public.pilot_usage_reserve(p_university uuid,p_worker text,p_key uuid,p_fingerprint text)
returns jsonb language sql security definer set search_path='' as $$
    select pilot_private.platform_reserve(p_university,p_worker,p_key,p_fingerprint,null,false)
$$;
create or replace function public.pilot_usage_reserve_chat(p_university uuid,p_worker text,p_key uuid,p_fingerprint text,p_conversation uuid)
returns jsonb language sql security definer set search_path='' as $$
    select pilot_private.platform_reserve(p_university,p_worker,p_key,p_fingerprint,p_conversation,true)
$$;

alter function public.pilot_usage_dispatch(uuid,text,uuid,text,uuid[],integer) set schema pilot_private;
revoke all on function pilot_private.pilot_usage_dispatch(uuid,text,uuid,text,uuid[],integer) from public,anon,authenticated,service_role;
create function public.pilot_usage_dispatch(p_university uuid,p_worker text,p_id uuid,p_provider text,
    p_evidence uuid[],p_tokens integer)
returns jsonb language plpgsql security definer set search_path='' as $$
declare hold pilot_private.inference_requests;
begin
    perform pilot_private.usage_control(p_worker);
    if not pilot_private.lock_chat_membership(p_university) then return jsonb_build_object('error','forbidden'); end if;
    select * into hold from pilot_private.inference_requests where (id,university_id,owner_id)=(p_id,p_university,auth.uid());
    if hold.state in ('active','queued') and not pilot_private.commercial_hold_current(hold,clock_timestamp()) then
        return jsonb_build_object('error','subscription_changed');
    end if;
    return pilot_private.pilot_usage_dispatch(p_university,p_worker,p_id,p_provider,p_evidence,p_tokens);
exception when sqlstate 'UFC01' then return jsonb_build_object('error','subscription_changed');
end $$;
create function pilot_private.finish_platform_answer(p_university uuid,p_worker text,p_id uuid,p_conversation uuid,
    p_expected integer,p_question text,p_language text,p_status text,p_evidence uuid[],p_citations uuid[],p_review text,p_final_answer text)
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
end $$;

create or replace function public.pilot_usage_finish(p_university uuid,p_worker text,p_id uuid,p_conversation uuid,
    p_expected integer,p_question text,p_language text,p_status text,p_evidence uuid[],p_citations uuid[],p_review text)
returns jsonb language sql security definer set search_path='' as $$
    select pilot_private.finish_platform_answer(p_university,p_worker,p_id,p_conversation,p_expected,
        p_question,p_language,p_status,p_evidence,p_citations,p_review,null)
$$;
create function public.pilot_usage_finish_with_answer(p_university uuid,p_worker text,p_id uuid,p_conversation uuid,
    p_expected integer,p_question text,p_language text,p_status text,p_evidence uuid[],p_citations uuid[],p_review text,
    p_final_answer text)
returns jsonb language sql security definer set search_path='' as $$
    select pilot_private.finish_platform_answer(p_university,p_worker,p_id,p_conversation,p_expected,
        p_question,p_language,p_status,p_evidence,p_citations,p_review,p_final_answer)
$$;

create function public.pilot_usage_answer_snapshots(p_university uuid,p_worker text,p_conversation uuid,p_turns integer[])
returns jsonb language sql stable security definer set search_path='' as $$
    select case when pilot_private.active_role(p_university) is not null and cardinality(p_turns) between 1 and 30
        and length(p_worker) between 32 and 256 and exists(select 1 from pilot_private.inference_control
            where worker_digest=sha256(convert_to(p_worker,'UTF8')))
    then jsonb_build_object('answers',coalesce((
        select jsonb_object_agg(f.turn,f.text) from pilot_private.final_answers f
        where (f.university_id,f.owner_id,f.conversation_id)=(p_university,auth.uid(),p_conversation)
            and f.turn=any(p_turns)),'{}'))
    else jsonb_build_object('error','forbidden') end
$$;

revoke all on function public.pilot_usage_answer_snapshots(uuid,text,uuid,integer[]),public.pilot_platform_read(text,jsonb),
    public.pilot_platform_write(text,uuid,jsonb,uuid,text),public.pilot_admin_overview(uuid),
    public.pilot_team_settings(uuid),public.pilot_usage_dispatch(uuid,text,uuid,text,uuid[],integer),
    public.pilot_usage_finish_with_answer(uuid,text,uuid,uuid,integer,text,text,text,uuid[],uuid[],text,text)
    from public,anon,authenticated,service_role;
grant execute on function public.pilot_usage_answer_snapshots(uuid,text,uuid,integer[]),public.pilot_platform_read(text,jsonb),
    public.pilot_platform_write(text,uuid,jsonb,uuid,text),public.pilot_admin_overview(uuid),
    public.pilot_team_settings(uuid),public.pilot_usage_dispatch(uuid,text,uuid,text,uuid[],integer),
    public.pilot_usage_finish_with_answer(uuid,text,uuid,uuid,integer,text,text,text,uuid[],uuid[],text,text)
    to authenticated;

create or replace function public.pilot_usage_fail(p_university uuid,p_worker text,p_id uuid,p_code text)
returns jsonb language plpgsql security definer set search_path='' as $$
begin
    perform pilot_private.usage_control(p_worker);
    update pilot_private.inference_requests set state='failed',
        failure=case when p_code in ('provider_timeout','provider_unavailable','provider_output','provider_input_limit',
            'provider_configuration','required_review_unavailable','source_changed','forbidden','conversation_changed',
            'dispatch_rate','groq_budget','gemini_budget','inference_disabled','capacity_busy','reservation_expired','subscription_changed')
            then p_code else 'inference_failed' end
    where id=p_id and university_id=p_university and owner_id=auth.uid() and state in ('active','queued');
    return jsonb_build_object('released',found);
end $$;

commit;
