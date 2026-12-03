begin;

create table public.pilot_events (
    university_id uuid not null references public.pilot_universities(id),
    id uuid not null default gen_random_uuid(),
    title text not null check (length(btrim(title)) between 1 and 120),
    venue text not null check (length(btrim(venue)) between 1 and 160),
    starts_at timestamptz not null,
    description text not null check (length(description)<=600),
    has_poster boolean not null default false,
    status text not null default 'draft' check (status in ('draft','published','cancelled')),
    created_at timestamptz not null default now(),
    published_at timestamptz,
    cancelled_at timestamptz,
    source_id uuid,
    quote text,
    primary key (university_id,id),
    foreign key (university_id,source_id) references public.pilot_source_chunks(university_id,id),
    check ((status='draft')=(published_at is null)),
    check ((status='cancelled')=(cancelled_at is not null)),
    check ((source_id is null)=(quote is null)),
    check ((status='draft')=(source_id is null))
);
create index pilot_events_published on public.pilot_events(university_id,starts_at) where status='published';

create table pilot_private.event_posters (
    university_id uuid not null,
    event_id uuid not null,
    mime text not null check (mime in ('image/png','image/jpeg')),
    original bytea not null check (octet_length(original) between 8 and 2097152),
    primary key (university_id,event_id),
    foreign key (university_id,event_id) references public.pilot_events(university_id,id)
);
create table public.pilot_event_audit (
    university_id uuid not null,
    event_id uuid not null,
    id bigint generated always as identity primary key,
    actor_id uuid references auth.users(id) on delete set null,
    action text not null check (action in ('created','poster_uploaded','published','cancelled')),
    occurred_at timestamptz not null default clock_timestamp(),
    foreign key (university_id,event_id) references public.pilot_events(university_id,id)
);
create index pilot_event_audit_recent on public.pilot_event_audit(university_id,id desc);
alter table public.pilot_events enable row level security;
alter table public.pilot_event_audit enable row level security;
alter table pilot_private.event_posters enable row level security;
create policy pilot_event_read on public.pilot_events for select to authenticated using (
    pilot_private.active_role(university_id)='university_admin'
    or (status='published' and pilot_private.active_role(university_id)='student'));
create policy pilot_event_audit_read on public.pilot_event_audit for select to authenticated
    using (pilot_private.active_role(university_id)='university_admin');

create function public.pilot_event_create(p_university uuid,p_title text,p_venue text,
    p_starts_at timestamptz,p_description text) returns jsonb
language plpgsql security definer set search_path='' as $$
declare event_id uuid;
begin
    if not pilot_private.lock_chat_membership(p_university)
       or pilot_private.active_role(p_university) is distinct from 'university_admin' then
        return jsonb_build_object('error','forbidden');
    end if;
    if p_title is null or length(btrim(p_title)) not between 1 and 120
       or p_venue is null or length(btrim(p_venue)) not between 1 and 160
       or p_starts_at is null or not isfinite(p_starts_at)
       or p_starts_at not between timestamptz '2020-01-01' and timestamptz '2100-01-01'
       or p_description is null or length(p_description)>600
       or concat(p_title,p_venue,p_description) ~ '[[:cntrl:]]' then
        return jsonb_build_object('error','invalid_input');
    end if;
    insert into public.pilot_events(university_id,title,venue,starts_at,description)
        values(p_university,btrim(p_title),btrim(p_venue),p_starts_at,btrim(p_description)) returning id into event_id;
    insert into public.pilot_event_audit(university_id,event_id,actor_id,action)
        values(p_university,event_id,auth.uid(),'created');
    return jsonb_build_object('id',event_id,'status','draft');
end $$;

create function public.pilot_event_upload(p_university uuid,p_event uuid,p_mime text,p_original text) returns jsonb
language plpgsql security definer set search_path='' as $$
declare event public.pilot_events; content bytea;
begin
    if not pilot_private.lock_chat_membership(p_university)
       or pilot_private.active_role(p_university) is distinct from 'university_admin' then
        return jsonb_build_object('error','forbidden');
    end if;
    select * into event from public.pilot_events where (university_id,id)=(p_university,p_event) for update;
    if not found then return jsonb_build_object('error','not_found'); end if;
    if event.status<>'draft' then return jsonb_build_object('error','invalid_state'); end if;
    if p_mime is null or p_mime not in ('image/png','image/jpeg') or p_original is null
       or length(p_original)>2796204 or p_original !~ '^[A-Za-z0-9+/]*={0,2}$' then
        return jsonb_build_object('error','invalid_input');
    end if;
    begin
        content:=decode(p_original,'base64');
    exception when invalid_parameter_value then
        return jsonb_build_object('error','invalid_input');
    end;
    if octet_length(content) not between 8 and 2097152 or
       (p_mime='image/png' and substring(content from 1 for 8)<>decode('89504e470d0a1a0a','hex')) or
       (p_mime='image/jpeg' and substring(content from 1 for 3)<>decode('ffd8ff','hex')) then
        return jsonb_build_object('error','invalid_input');
    end if;
    insert into pilot_private.event_posters values(p_university,p_event,p_mime,content)
        on conflict (university_id,event_id) do update set mime=excluded.mime,original=excluded.original;
    update public.pilot_events set has_poster=true where (university_id,id)=(p_university,p_event);
    insert into public.pilot_event_audit(university_id,event_id,actor_id,action)
        values(p_university,p_event,auth.uid(),'poster_uploaded');
    return jsonb_build_object('saved',true);
end $$;

create function public.pilot_event_transition(p_university uuid,p_event uuid,p_action text) returns jsonb
language plpgsql security definer set search_path='' as $$
declare event public.pilot_events; source uuid; excerpt text; at_time timestamptz;
begin
    if not pilot_private.lock_chat_membership(p_university)
       or pilot_private.active_role(p_university) is distinct from 'university_admin' then
        return jsonb_build_object('error','forbidden');
    end if;
    select * into event from public.pilot_events where (university_id,id)=(p_university,p_event) for update;
    if not found then return jsonb_build_object('error','not_found'); end if;
    -- Serialize catalog changes even when two administrators work on different drafts.
    perform pg_advisory_xact_lock(hashtextextended(p_university::text, 220105));
    at_time:=clock_timestamp();
    if p_action='publish' and event.status='draft' then
        if not exists(select 1 from pilot_private.event_posters where (university_id,event_id)=(p_university,p_event)) then
            return jsonb_build_object('error','poster_required');
        end if;
        if (select count(*) from public.pilot_events where university_id=p_university and status='published')>=12 then
            return jsonb_build_object('error','catalog_full');
        end if;
        source:=gen_random_uuid();
        excerpt:=format('%s is scheduled for %s MYT at %s.%s',event.title,
            to_char(event.starts_at at time zone 'Asia/Kuala_Lumpur','FMDD FMMonth YYYY, HH24:MI'),
            event.venue, case when event.description='' then '' else ' '||event.description end);
        insert into public.pilot_source_versions(university_id,document_id,version,bundle_sha256,published_at)
            values(p_university,p_event,1,encode(sha256(convert_to(excerpt,'UTF8')),'hex'),at_time);
        insert into public.pilot_source_chunks(university_id,document_id,version,id,pdf_page)
            values(p_university,p_event,1,source,1);
        update public.pilot_events set status='published',published_at=at_time,quote=excerpt,source_id=source
            where (university_id,id)=(p_university,p_event);
        insert into public.pilot_event_audit(university_id,event_id,actor_id,action)
            values(p_university,p_event,auth.uid(),'published');
        return jsonb_build_object('id',p_event,'status','published','source_id',source);
    elsif p_action='cancel' and event.status='published' then
        update public.pilot_source_versions set withdrawn_at=at_time
          where (university_id,document_id,version)=(p_university,p_event,1) and withdrawn_at is null;
        if not found then return jsonb_build_object('error','invalid_state'); end if;
        update public.pilot_events set status='cancelled',cancelled_at=at_time
            where (university_id,id)=(p_university,p_event);
        insert into public.pilot_event_audit(university_id,event_id,actor_id,action)
            values(p_university,p_event,auth.uid(),'cancelled');
        return jsonb_build_object('id',p_event,'status','cancelled');
    end if;
    return jsonb_build_object('error','invalid_state');
end $$;

create function public.pilot_event_poster(p_university uuid,p_event uuid) returns jsonb
language plpgsql security definer set search_path='' as $$
declare event public.pilot_events; poster pilot_private.event_posters; role_name text;
begin
    if not pilot_private.lock_chat_membership(p_university) then return jsonb_build_object('error','forbidden'); end if;
    role_name:=pilot_private.active_role(p_university);
    select * into event from public.pilot_events where (university_id,id)=(p_university,p_event) for share;
    if not found or event.status='cancelled' or
       (event.status='draft' and role_name is distinct from 'university_admin') then
        return jsonb_build_object('error','not_found');
    end if;
    if event.status='published' and not pilot_private.lock_chat_sources(p_university,array[event.source_id]) then
        return jsonb_build_object('error','not_found');
    end if;
    select * into poster from pilot_private.event_posters where (university_id,event_id)=(p_university,p_event);
    if not found then return jsonb_build_object('error','not_found'); end if;
    return jsonb_build_object('mime',poster.mime,'original',replace(encode(poster.original,'base64'),chr(10),''));
end $$;

revoke all on public.pilot_events,public.pilot_event_audit,pilot_private.event_posters from public,anon,authenticated;
grant select on public.pilot_events,public.pilot_event_audit to authenticated;
revoke all on function public.pilot_event_create(uuid,text,text,timestamptz,text),public.pilot_event_upload(uuid,uuid,text,text),
    public.pilot_event_transition(uuid,uuid,text),public.pilot_event_poster(uuid,uuid) from public,anon,authenticated;
do $$begin
    if exists(select 1 from pg_roles where rolname='service_role') then
        revoke all on public.pilot_events,public.pilot_event_audit,pilot_private.event_posters from service_role;
        revoke all on function public.pilot_event_create(uuid,text,text,timestamptz,text),public.pilot_event_upload(uuid,uuid,text,text),
            public.pilot_event_transition(uuid,uuid,text),public.pilot_event_poster(uuid,uuid) from service_role;
    end if;
end $$;
grant execute on function public.pilot_event_create(uuid,text,text,timestamptz,text),public.pilot_event_upload(uuid,uuid,text,text),
    public.pilot_event_transition(uuid,uuid,text),public.pilot_event_poster(uuid,uuid) to authenticated;

commit;
