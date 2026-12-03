begin;

-- The current City tables remain on their legacy path. Only new pilot conversations use
-- these tables. Trusted publishers register immutable, locally verified document versions.
create table public.pilot_source_versions (
    university_id uuid not null references public.pilot_universities(id),
    document_id uuid not null,
    version integer not null check (version > 0),
    bundle_sha256 text not null check (bundle_sha256 ~ '^[0-9a-f]{64}$'),
    published_at timestamptz not null default now(),
    withdrawn_at timestamptz check (withdrawn_at >= published_at),
    primary key (university_id, document_id, version)
);
create unique index pilot_one_current_document on public.pilot_source_versions(university_id, document_id)
    where withdrawn_at is null;
create table public.pilot_source_chunks (
    university_id uuid not null,
    document_id uuid not null,
    version integer not null,
    id uuid not null,
    pdf_page integer not null check (pdf_page > 0),
    primary key (university_id, id),
    foreign key (university_id, document_id, version)
        references public.pilot_source_versions(university_id, document_id, version)
);
-- An existing version's content binding and chunk metadata are immutable.
-- Withdraw the version and register a new version with new chunk IDs to publish revisions.
create function pilot_private.guard_source_metadata() returns trigger
language plpgsql set search_path='' as $$
begin
    if TG_TABLE_NAME='pilot_source_versions' and TG_OP='UPDATE' then
        if to_jsonb(new)-'withdrawn_at'=to_jsonb(old)-'withdrawn_at'
           and old.withdrawn_at is null and new.withdrawn_at is not null then
            return new;
        end if;
    end if;
    raise exception 'Pilot source metadata is immutable; withdraw the version';
end $$;
create trigger pilot_version_immutable before update or delete on public.pilot_source_versions
    for each row execute function pilot_private.guard_source_metadata();
create trigger pilot_chunk_immutable before update or delete on public.pilot_source_chunks
    for each row execute function pilot_private.guard_source_metadata();

create table public.pilot_conversations (
    university_id uuid not null,
    owner_id uuid not null,
    id uuid not null,
    revision integer not null default 0 check (revision >= 0),
    created_at timestamptz not null default now(),
    updated_at timestamptz not null default now(),
    primary key (university_id, owner_id, id),
    foreign key (university_id, owner_id)
        references public.pilot_memberships(university_id, user_id) on delete cascade
);
create index pilot_conversations_recent
    on public.pilot_conversations(university_id, owner_id, updated_at desc, id);
create table public.pilot_turns (
    university_id uuid not null,
    owner_id uuid not null,
    conversation_id uuid not null,
    turn integer not null check (turn > 0),
    question text not null check (char_length(btrim(question)) between 1 and 1000),
    language text not null check (language in ('en','ar','ms','zh')),
    status text not null check (status in ('answered','missing_evidence','source_conflict','unverified')),
    citation_count integer not null check (citation_count between 0 and 6),
    created_at timestamptz not null default now(),
    primary key (university_id, owner_id, conversation_id, turn),
    foreign key (university_id, owner_id, conversation_id)
        references public.pilot_conversations(university_id, owner_id, id) on delete cascade,
    check ((status = 'answered') = (citation_count > 0))
);
create table public.pilot_turn_citations (
    university_id uuid not null,
    owner_id uuid not null,
    conversation_id uuid not null,
    turn integer not null,
    source_id uuid not null,
    position integer not null check (position between 1 and 6),
    primary key (university_id, owner_id, conversation_id, turn, source_id),
    unique (university_id, owner_id, conversation_id, turn, position),
    foreign key (university_id, owner_id, conversation_id, turn)
        references public.pilot_turns(university_id, owner_id, conversation_id, turn) on delete cascade,
    foreign key (university_id, source_id) references public.pilot_source_chunks(university_id, id)
);
create table public.pilot_feedback (
    university_id uuid not null,
    owner_id uuid not null,
    conversation_id uuid not null,
    turn integer not null,
    vote smallint not null check (vote in (-1, 1)),
    updated_at timestamptz not null default now(),
    primary key (university_id, owner_id, conversation_id, turn),
    foreign key (university_id, owner_id, conversation_id, turn)
        references public.pilot_turns(university_id, owner_id, conversation_id, turn) on delete cascade
);
create table public.pilot_saved_references (
    university_id uuid not null,
    owner_id uuid not null,
    source_id uuid not null,
    created_at timestamptz not null default now(),
    primary key (university_id, owner_id, source_id),
    foreign key (university_id, owner_id)
        references public.pilot_memberships(university_id, user_id) on delete cascade,
    foreign key (university_id, source_id)
        references public.pilot_source_chunks(university_id, id)
);

do $$
declare name text;
begin
    foreach name in array array['pilot_source_versions','pilot_source_chunks','pilot_conversations',
        'pilot_turns','pilot_turn_citations','pilot_feedback','pilot_saved_references'] loop
        execute format('alter table public.%I enable row level security', name);
        execute format('revoke all on public.%I from public, anon, authenticated', name);
        if exists(select 1 from pg_roles where rolname = 'service_role') then
            execute format('revoke all on public.%I from service_role', name);
        end if;
        execute format('grant select on public.%I to authenticated', name);
    end loop;
    foreach name in array array['pilot_conversations','pilot_turns','pilot_turn_citations',
        'pilot_feedback','pilot_saved_references'] loop
        execute format('create policy pilot_owner on public.%I for select to authenticated
            using (owner_id = (select auth.uid()) and pilot_private.active_role(university_id) is not null)', name);
    end loop;
end $$;
create policy pilot_published_versions on public.pilot_source_versions for select to authenticated
    using (withdrawn_at is null and published_at <= statement_timestamp()
        and pilot_private.active_role(university_id) is not null);
create policy pilot_published_chunks on public.pilot_source_chunks for select to authenticated
    using (exists (select 1 from public.pilot_source_versions v
        where (v.university_id,v.document_id,v.version) =
            (pilot_source_chunks.university_id,pilot_source_chunks.document_id,pilot_source_chunks.version)));
-- The source policy also applies to stored reference IDs. An old turn whose citations
-- disappear is rendered as unavailable, rather than reusing saved policy text.
create policy pilot_live_citations on public.pilot_turn_citations as restrictive for select to authenticated
    using (exists (select 1 from public.pilot_source_chunks c
        where (c.university_id,c.id) = (pilot_turn_citations.university_id,pilot_turn_citations.source_id)));
create policy pilot_live_saved_references on public.pilot_saved_references as restrictive for select to authenticated
    using (exists (select 1 from public.pilot_source_chunks c
        where (c.university_id,c.id) = (pilot_saved_references.university_id,pilot_saved_references.source_id)));

-- Call only inside a write RPC, taking the same account fence as deletion first.
-- The locks serialize decisions against revocation/suspension and source withdrawal.
create function pilot_private.lock_chat_membership(p_university uuid) returns boolean
language plpgsql set search_path='' as $$
begin
    if pilot_private.active_role(p_university) is null then return false; end if;
    perform public.lock_account_for_sensitive_operation();
    perform 1 from public.pilot_universities u join public.pilot_memberships m
        on m.university_id = u.id where u.id=p_university and m.user_id=auth.uid()
        for share of u,m;
    return found and pilot_private.active_role(p_university) is not null;
end $$;

create function pilot_private.lock_chat_sources(p_university uuid, p_sources uuid[]) returns boolean
language sql set search_path='' as $$
    select count(*) = cardinality(p_sources)
    from (
        select c.id from public.pilot_source_chunks c
        join public.pilot_source_versions v using(university_id,document_id,version)
        where c.university_id=p_university and c.id=any(p_sources)
            and v.withdrawn_at is null and v.published_at<=clock_timestamp()
        order by c.document_id,c.version,c.id for share of v,c
    ) visible
$$;

create function public.pilot_append_turn(p_university uuid, p_conversation uuid, p_expected integer,
    p_question text, p_language text, p_status text, p_evidence uuid[], p_citations uuid[]) returns jsonb
language plpgsql security definer set search_path='' as $$
declare owner uuid:=auth.uid(); next_turn integer;
begin
    if not pilot_private.lock_chat_membership(p_university) then
        return jsonb_build_object('error','forbidden');
    end if;
    if p_conversation is null or p_expected is null or p_expected<0 or
       coalesce(cardinality(p_evidence),-1) not between 0 and 6 or
       coalesce(cardinality(p_citations),-1) not between 0 and 6 or
       not (p_citations <@ p_evidence) then
        return jsonb_build_object('error','invalid_input');
    end if;
    if not pilot_private.lock_chat_sources(p_university,p_evidence) then
        return jsonb_build_object('error','source_changed');
    end if;
    if pilot_private.active_role(p_university) is null then
        return jsonb_build_object('error','forbidden');
    end if;
    if p_expected=0 then
        insert into public.pilot_conversations(university_id,owner_id,id)
        values(p_university,owner,p_conversation) on conflict do nothing;
    end if;
    update public.pilot_conversations
    set revision=revision+1, updated_at=clock_timestamp()
    where university_id=p_university and owner_id=owner and id=p_conversation and revision=p_expected
    returning revision into next_turn;
    if not found then return jsonb_build_object('error','conversation_changed'); end if;
    insert into public.pilot_turns(university_id,owner_id,conversation_id,turn,question,language,status,citation_count)
    values(p_university,owner,p_conversation,next_turn,p_question,p_language,p_status,cardinality(p_citations));
    insert into public.pilot_turn_citations(university_id,owner_id,conversation_id,turn,source_id,position)
    select p_university,owner,p_conversation,next_turn,c.id,c.position
    from unnest(p_citations) with ordinality as c(id,position);
    return jsonb_build_object('revision',next_turn);
end $$;

create function public.pilot_vote(p_university uuid, p_conversation uuid, p_turn integer, p_vote smallint)
returns jsonb language plpgsql security definer set search_path='' as $$
begin
    if not pilot_private.lock_chat_membership(p_university) then
        return jsonb_build_object('error','forbidden');
    end if;
    insert into public.pilot_feedback(university_id,owner_id,conversation_id,turn,vote)
    select p_university,auth.uid(),p_conversation,p_turn,p_vote from public.pilot_turns t
    where t.university_id=p_university and t.owner_id=auth.uid() and t.conversation_id=p_conversation and t.turn=p_turn
    on conflict(university_id,owner_id,conversation_id,turn) do update
        set vote=excluded.vote,updated_at=clock_timestamp();
    if not found then return jsonb_build_object('error','not_found'); end if;
    return jsonb_build_object('saved',true);
end $$;

create function public.pilot_save_reference(p_university uuid, p_source uuid, p_saved boolean)
returns jsonb language plpgsql security definer set search_path='' as $$
begin
    if not pilot_private.lock_chat_membership(p_university) then
        return jsonb_build_object('error','forbidden');
    end if;
    if p_saved then
        if not pilot_private.lock_chat_sources(p_university,array[p_source]) then
            return jsonb_build_object('error','not_found');
        end if;
        insert into public.pilot_saved_references(university_id,owner_id,source_id)
        values(p_university,auth.uid(),p_source) on conflict do nothing;
    else
        delete from public.pilot_saved_references
        where university_id=p_university and owner_id=auth.uid() and source_id=p_source;
    end if;
    return jsonb_build_object('saved',p_saved);
end $$;

revoke all on function pilot_private.lock_chat_membership(uuid), pilot_private.lock_chat_sources(uuid,uuid[]),
    pilot_private.guard_source_metadata() from public, anon, authenticated;
revoke all on function public.pilot_append_turn(uuid,uuid,integer,text,text,text,uuid[],uuid[]),
    public.pilot_vote(uuid,uuid,integer,smallint), public.pilot_save_reference(uuid,uuid,boolean)
    from public, anon, authenticated;
do $$begin
    if exists(select 1 from pg_roles where rolname = 'service_role') then
        revoke all on function pilot_private.lock_chat_membership(uuid), pilot_private.lock_chat_sources(uuid,uuid[]),
            pilot_private.guard_source_metadata(), public.pilot_append_turn(uuid,uuid,integer,text,text,text,uuid[],uuid[]),
            public.pilot_vote(uuid,uuid,integer,smallint), public.pilot_save_reference(uuid,uuid,boolean) from service_role;
    end if;
end $$;
grant execute on function public.pilot_append_turn(uuid,uuid,integer,text,text,text,uuid[],uuid[]),
    public.pilot_vote(uuid,uuid,integer,smallint), public.pilot_save_reference(uuid,uuid,boolean) to authenticated;

commit;
