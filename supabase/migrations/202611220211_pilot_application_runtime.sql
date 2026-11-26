-- Application-provider disclosure and budget fencing. Existing development
-- and controlled acceptance RPCs retain their behavior. No policy is seeded.
begin;

create table pilot_private.ai_runtime_policy (
    university_id uuid primary key references public.pilot_universities(id),
    keyset_digest text not null check (keyset_digest ~ '^[0-9a-f]{64}$'),
    groq_model text not null check (groq_model='openai/gpt-oss-120b'),
    gemini_model text not null check (gemini_model='gemini-3.5-flash-lite'),
    enabled boolean not null default false,
    zero_spend_attested boolean not null default false,
    attested_at timestamptz not null,
    authorized_until timestamptz not null,
    daily_requests_per_provider integer not null check (daily_requests_per_provider between 1 and 30),
    groq_daily_estimated_tokens integer not null check (groq_daily_estimated_tokens between 1 and 150000),
    gemini_daily_estimated_tokens integer not null check (gemini_daily_estimated_tokens between 1 and 491520),
    check (authorized_until>attested_at and authorized_until<=attested_at+interval '31 days'),
    check (not enabled or zero_spend_attested)
);

create table pilot_private.ai_runtime_source_grants (
    university_id uuid not null,
    document_id uuid not null,
    version integer not null,
    allowed boolean not null,
    changed_by uuid,
    changed_at timestamptz not null,
    primary key (university_id,document_id,version),
    foreign key (university_id,document_id,version)
        references public.pilot_source_versions(university_id,document_id,version)
);

create table pilot_private.ai_runtime_egress (
    reservation_id uuid not null,
    provider text not null check (provider in ('groq','gemini')),
    university_id uuid not null references public.pilot_universities(id),
    model text not null check (
        (provider='groq' and model='openai/gpt-oss-120b')
        or (provider='gemini' and model='gemini-3.5-flash-lite')),
    estimated_tokens integer not null check (
        (provider='groq' and estimated_tokens between 1 and 6500)
        or (provider='gemini' and estimated_tokens between 1 and 16384)),
    admitted_at timestamptz not null,
    primary key (reservation_id,provider),
    foreign key (reservation_id,provider) references pilot_private.inference_dispatches(reservation_id,provider)
);

create index ai_runtime_egress_budget
    on pilot_private.ai_runtime_egress(university_id,provider,admitted_at desc);
create index ai_runtime_egress_account_budget
    on pilot_private.ai_runtime_egress(provider,admitted_at desc);
alter table pilot_private.ai_runtime_policy enable row level security;
alter table pilot_private.ai_runtime_source_grants enable row level security;
alter table pilot_private.ai_runtime_egress enable row level security;
revoke all on pilot_private.ai_runtime_policy,pilot_private.ai_runtime_source_grants,
    pilot_private.ai_runtime_egress from public,anon,authenticated,service_role;

create trigger ai_runtime_egress_immutable before update or delete on pilot_private.ai_runtime_egress
    for each row execute function pilot_private.commercial_immutable();

alter view pilot_private.audit_actions rename to audit_actions_before_ai_disclosure;
create view pilot_private.audit_actions as
select code,category,resource,label from pilot_private.audit_actions_before_ai_disclosure
union all values
    ('ai_disclosure_granted','Knowledge Base','Knowledge source','AI disclosure approved'),
    ('ai_disclosure_revoked','Knowledge Base','Knowledge source','AI disclosure revoked');
revoke all on pilot_private.audit_actions from public,anon,authenticated,service_role;

-- A publisher authorizes only a specific immutable source version. Publication
-- and original download permissions are intentionally not treated as consent.
create function public.pilot_ai_source_disclosure(p_university uuid,p_document uuid,
    p_version integer,p_allowed boolean,p_reason text,p_confirm boolean)
returns jsonb language plpgsql security definer set search_path='' as $$
declare event_at timestamptz; changed boolean;
begin
    if not pilot_private.team_lock_owner(p_university) then return jsonb_build_object('error','forbidden'); end if;
    if p_confirm is not true or p_allowed is null or p_version is null
        or coalesce(length(btrim(p_reason)),0) not between 3 and 500 then
        return jsonb_build_object('error','invalid_input');
    end if;
    if not exists(select 1 from public.pilot_source_versions v where
        (v.university_id,v.document_id,v.version)=(p_university,p_document,p_version)
        and v.effective_at is not null) then return jsonb_build_object('error','knowledge_unavailable'); end if;
    event_at:=clock_timestamp();
    if p_allowed and (exists(select 1 from pilot_private.legacy_preview_tenants l where l.university_id=p_university)
            or not pilot_private.publication_admitted(p_university,p_document,p_version)
            or not pilot_private.knowledge_version_current(p_university,p_document,p_version,event_at)) then
        return jsonb_build_object('error','knowledge_unavailable');
    end if;
    insert into pilot_private.ai_runtime_source_grants
        (university_id,document_id,version,allowed,changed_by,changed_at)
        values(p_university,p_document,p_version,p_allowed,auth.uid(),event_at)
    on conflict(university_id,document_id,version) do update set
        allowed=excluded.allowed,changed_by=excluded.changed_by,changed_at=excluded.changed_at
        where ai_runtime_source_grants.allowed is distinct from excluded.allowed
    returning true into changed;
    if changed then
        insert into pilot_private.knowledge_audit(university_id,document_id,version,
            actor_id,action,detail,occurred_at)
        values(p_university,p_document,p_version,auth.uid(),
            case when p_allowed then 'ai_disclosure_granted' else 'ai_disclosure_revoked' end,
            jsonb_build_object('reason',btrim(p_reason)),event_at);
    end if;
    return jsonb_build_object('allowed',p_allowed,'version',p_version);
end $$;

create function pilot_private.ai_runtime_worker(p_worker text)
returns boolean language sql stable set search_path='' as $$
    select coalesce(char_length(p_worker) between 32 and 256 and exists(
        select 1 from pilot_private.inference_control c where c.enabled
            and c.worker_digest=sha256(convert_to(p_worker,'UTF8'))),false)
$$;

create function pilot_private.ai_runtime_policy_current(p_university uuid,p_keyset text,p_at timestamptz)
returns boolean language sql stable set search_path='' as $$
    select exists(select 1 from pilot_private.ai_runtime_policy p
        where p.university_id=p_university and p.keyset_digest=p_keyset
        and p.enabled and p.zero_spend_attested and p.attested_at<=p_at and p_at<p.authorized_until)
        and not exists(select 1 from pilot_private.legacy_preview_tenants l where l.university_id=p_university)
        and (pilot_private.effective_subscription(p_university,p_at)).id is not null
$$;

create function pilot_private.ai_runtime_evidence_current(p_university uuid,p_evidence uuid[],p_at timestamptz)
returns boolean language sql stable set search_path='' as $$
    select coalesce(cardinality(p_evidence) between 1 and 6
        and cardinality(p_evidence)=(
            select count(*) from public.pilot_source_chunks c
            join pilot_private.ai_runtime_source_grants g using(university_id,document_id,version)
            where c.id=any(p_evidence) and c.university_id=p_university and g.allowed
                and pilot_private.publication_admitted(c.university_id,c.document_id,c.version)
                and pilot_private.claim_current(c.university_id,c.id,p_at)
                and pilot_private.source_visible(c.university_id,c.document_id,c.version)),false)
$$;

create function public.pilot_ai_runtime_status(p_university uuid,p_worker text,p_keyset text)
returns jsonb language plpgsql stable security definer set search_path='' as $$
declare moment timestamptz:=statement_timestamp(); p pilot_private.ai_runtime_policy;
begin
    if not pilot_private.ai_runtime_worker(p_worker)
        or pilot_private.active_role(p_university) is distinct from 'student'
        or not pilot_private.ai_runtime_policy_current(p_university,p_keyset,moment) then
        return jsonb_build_object('enabled',false);
    end if;
    select * into p from pilot_private.ai_runtime_policy where university_id=p_university;
    return jsonb_build_object('enabled',true,'groq_model',p.groq_model,'gemini_model',p.gemini_model);
end $$;

create function public.pilot_ai_runtime_evidence_allowed(p_university uuid,p_worker text,p_evidence uuid[],p_keyset text)
returns jsonb language sql stable security definer set search_path='' as $$
    select jsonb_build_object('allowed',coalesce(
        pilot_private.ai_runtime_worker(p_worker)
        and pilot_private.active_role(p_university)='student'
        and pilot_private.ai_runtime_policy_current(p_university,p_keyset,statement_timestamp())
        and pilot_private.ai_runtime_evidence_current(p_university,p_evidence,statement_timestamp()),false))
$$;

-- This RPC and the existing dispatcher run inside one database transaction.
-- Preserve the existing global provider budget and commercial/source checks;
-- separately count only real application sends against the explicit lease.
create function public.pilot_usage_dispatch_application(p_university uuid,p_worker text,p_id uuid,
    p_provider text,p_evidence uuid[],p_tokens integer,p_model text,p_keyset text)
returns jsonb language plpgsql security definer set search_path='' as $$
declare
    hold pilot_private.inference_requests;
    p pilot_private.ai_runtime_policy;
    moment timestamptz;
    recent record;
    provider_minute record;
    outcome jsonb;
begin
    if not pilot_private.ai_runtime_worker(p_worker) then return jsonb_build_object('error','inference_disabled'); end if;
    perform pilot_private.usage_control(p_worker);
    if not pilot_private.lock_chat_membership(p_university)
        or pilot_private.active_role(p_university) is distinct from 'student' then
        return jsonb_build_object('error','forbidden');
    end if;
    if p_provider is null or p_provider not in ('groq','gemini') or p_model is null or p_tokens is null
        or p_tokens not between 1 and (case when p_provider='groq' then 6500 else 16384 end) then
        return jsonb_build_object('error','provider_input_limit');
    end if;
    select * into hold from pilot_private.inference_requests
        where (id,university_id,owner_id)=(p_id,p_university,auth.uid());
    if hold.id is null or hold.state<>'active' or hold.commercial_period_id is null then
        return jsonb_build_object('error','reservation_expired');
    end if;
    select * into p from pilot_private.ai_runtime_policy where university_id=p_university for share;
    moment:=clock_timestamp();
    if not pilot_private.ai_runtime_policy_current(p_university,p_keyset,moment)
        or p_model is distinct from (case when p_provider='groq' then p.groq_model else p.gemini_model end) then
        return jsonb_build_object('error','provider_disclosure_withheld');
    end if;
    if coalesce(cardinality(p_evidence),0) not between 1 and 6 then
        return jsonb_build_object('error','invalid_input');
    end if;
    perform 1 from public.pilot_source_chunks c
        join pilot_private.ai_runtime_source_grants g using(university_id,document_id,version)
        where c.university_id=p_university and c.id=any(p_evidence)
        order by g.document_id,g.version for share of g;
    if not pilot_private.ai_runtime_evidence_current(p_university,p_evidence,clock_timestamp()) then
        return jsonb_build_object('error','provider_disclosure_withheld');
    end if;
    select count(*) as daily_requests, coalesce(sum(estimated_tokens),0) as daily_tokens
    into recent from pilot_private.ai_runtime_egress
        where university_id=p_university and provider=p_provider and admitted_at>moment-interval '24 hours';
    if recent.daily_requests>=p.daily_requests_per_provider or recent.daily_tokens+p_tokens>
        (case when p_provider='groq' then p.groq_daily_estimated_tokens else p.gemini_daily_estimated_tokens end) then
        return jsonb_build_object('error',p_provider||'_budget');
    end if;
    if p_provider='groq' then
        -- Hosted tenants share the configured provider account. Its minute
        -- envelope must not multiply when a second tenant starts inference.
        select count(*) as requests,coalesce(sum(estimated_tokens),0) as tokens
        into provider_minute from pilot_private.ai_runtime_egress
        where provider='groq' and admitted_at>moment-interval '60 seconds';
        if provider_minute.requests>=5 or provider_minute.tokens+p_tokens>6500 then
            return jsonb_build_object('error','dispatch_rate','retry_after',60);
        end if;
    end if;
    outcome:=public.pilot_usage_dispatch(p_university,p_worker,p_id,p_provider,p_evidence,p_tokens);
    if outcome->>'state'='dispatched' then
        moment:=clock_timestamp();
        if moment>=p.authorized_until then
            -- Roll back the shared provider dispatch as well as this admission.
            raise sqlstate 'UFA01' using message='Application provider window elapsed';
        end if;
        insert into pilot_private.ai_runtime_egress
            values(p_id,p_provider,p_university,p_model,p_tokens,moment);
        outcome:=outcome||jsonb_build_object('not_after',
            least((outcome->>'not_after')::timestamptz,p.authorized_until));
    end if;
    return outcome;
exception when sqlstate 'UFA01' then return jsonb_build_object('error','provider_disclosure_withheld');
end $$;

create function public.pilot_hosted_schema_ready()
returns jsonb language sql stable set search_path='' as $$ select jsonb_build_object('schema','pilot-0211') $$;

revoke all on function pilot_private.ai_runtime_worker(text),
    pilot_private.ai_runtime_policy_current(uuid,text,timestamptz),
    pilot_private.ai_runtime_evidence_current(uuid,uuid[],timestamptz)
    from public,anon,authenticated,service_role;
revoke all on function public.pilot_ai_source_disclosure(uuid,uuid,integer,boolean,text,boolean),
    public.pilot_ai_runtime_status(uuid,text,text),public.pilot_ai_runtime_evidence_allowed(uuid,text,uuid[],text),
    public.pilot_usage_dispatch_application(uuid,text,uuid,text,uuid[],integer,text,text),
    public.pilot_hosted_schema_ready() from public,anon,authenticated,service_role;
grant execute on function public.pilot_ai_source_disclosure(uuid,uuid,integer,boolean,text,boolean),
    public.pilot_ai_runtime_status(uuid,text,text),public.pilot_ai_runtime_evidence_allowed(uuid,text,uuid[],text),
    public.pilot_usage_dispatch_application(uuid,text,uuid,text,uuid[],integer,text,text) to authenticated;
grant execute on function public.pilot_hosted_schema_ready() to anon,authenticated;

commit;
