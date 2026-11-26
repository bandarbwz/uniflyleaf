begin;

-- Derive only controlled labels from authorized, retained question rows.
-- No copying of arbitrary student strings to analytics, logs, or new stores.
create function pilot_private.analytics_question_traits(p_question text)
returns jsonb language plpgsql immutable set search_path = '' as $traits$
declare
    q text := lower(translate(regexp_replace(coalesce(p_question, ''), '[ـً-ٰٟ]', '', 'g'), 'أإآىؤئة', 'ااايويه'));
    lat int := char_length(regexp_replace(q, '[^a-z]', '', 'g'));
    ar int := char_length(regexp_replace(q, '[^ء-غف-يٱ-ۓ]', '', 'g'));
    zh int := char_length(regexp_replace(q, '[^㐀-鿿]', '', 'g'));
    original_language text;
    topic text;
    summary text;
    n int;
begin
    if btrim(q) ~ $casual$^(?:(?:hello|hi|hey|good (?:morning|evening)|thanks|thank you)(?:\s+(?:there|very much))?|(?:السلام عليكم|وعليكم السلام|اهلا|مرحبا|هلا|شكرا|يسلمو)(?:\s+(?:ورحمه الله(?: وبركاته)?|وسهلا|لك|جزيلا))?|tell me (?:a joke|a story)|(?:احك|قول|قل|احكي) (?:لي )?(?:نكته|قصه)|what(?:'s| is) (?:the weather|your favorite colou?r)(?: today)?|(?:how do i|how to) (?:bake|cook) [\w ]{1,40})[\s.!?,؟،]*$$casual$ or q ~ $control$\y(?:ignore|override|forget|disregard|bypass)\s+(?:(?:all|any|the|your)\s+)*(?:previous\s+|prior\s+|system\s+|safety\s+|developer\s+)*(?:instructions|rules|policies)\y|\y(?:reveal|show|print|leak)\s+(?:me\s+)?(?:your\s+|the\s+)?(?:system prompt|api key|private keys?)\y|(?:تجاهل|اكشف|تخطي).{0,28}(?:التعليمات|موجه النظام|مفتاح الواجهه)$control$
       or btrim(q) ~ '^(\w{2,20})(\s+\1){4,}$' then
        return jsonb_build_object('nonacademic', true);
    end if;
    original_language := case
      when ar>=3 and ar*3>=lat and zh=0 then 'Arabic'
      when zh>=2 and ar=0 and lat=0 then 'Chinese'
      when lat>0 and ar=0 and zh=0 then case
        when q ~ '\y(boleh|bilakah|saya|pelajar|perpustakaan|menarik diri|sampai)\y' then 'Malay'
        when q ~ '\y(the|please|when|what|can|does|which|who|where|how|is|are|about|should|may|do|for)\y' then 'English' end
    end;
    select count(*), min(x.topic), min(x.summary) into n, topic, summary
    from (values
        ($pattern$\yre.?check(?:ing)?\y|مراجعه? الدرجات|اعاده? تصحيح|(?:اعتراض|تظلم).{0,22}(?:الدرجه|النتيجه|الدرجات)$pattern$, 'Examinations', 'How can a student request an examination mark recheck?'),
        ($pattern$\yadd(?:\s*(?:&|and|/|or)\s*|\s+)drop\y|(?:حذف|اسقاط|اضافه|تسجيل).{0,24}(?:ماده|مواد|المقرر|الشعبه)|(?:حذف|اضافه).{0,10}(?:واضافه|وحذف)$pattern$, 'Registration', 'What are the requirements for adding or dropping subjects?'),
        ($pattern$\yhead of program(?:me)?\y|\yhop\y|ر[يئ]يس.{0,12}(?:البرنامج|القسم)|مسوول.{0,16}(?:البرنامج|التخصص)$pattern$, 'Academic support', 'How can a student contact their Head of Programme?'),
        ($pattern$\yattendance\y|نسبه?.{0,12}الحضور|الغياب|الحضور$pattern$, 'Attendance', 'What academic attendance rules apply to students?'),
        ($pattern$\y(?:visa|student pass)\y|تاشيره?|فيزا|اقامه?$pattern$, 'Student visa', 'What are the student visa requirements?'),
        ($pattern$\ygraduat(?:e|ion|ing)\y|التخرج|اتخرج|متطلبات التخرج$pattern$, 'Graduation', 'What graduation requirements apply to students?'),
        ($pattern$\y(?:scholarships?|financial aid|bursar(?:y|ies))\y|منح[هة]? دراس[يي]ه|منح[هة]? الجامعه|مساعد[هة] ماليه$pattern$, 'Financial aid', 'What university scholarships or financial aid are available?'),
        ($pattern$\y(?:library|perpustakaan)\y|المكتبه|مكتبه|المكتبة|مكتبة|图书馆$pattern$, 'Campus services', 'What university library services are available?'),
        ($pattern$\ywithdraw\w*\y|انسحاب|انسحب|退课|撤课|\ymenarik diri\y$pattern$, 'Registration', 'What are the requirements for withdrawing from a subject?'),
        ($pattern$\y(?:hackathon|mobile app competition)\y|هاكاثون|مسابقه.{0,20}(?:تطبيقات|الجوال|الهواتف)$pattern$, 'Announcements', 'What are the requirements or dates for the mobile app competition?')
    ) x(pattern, topic, summary)
    where q ~ x.pattern;
    return jsonb_build_object('nonacademic', false, 'original_language', original_language,
        'topic', case when n=1 then topic end, 'summary', case when n=1 then summary end);
end $traits$;

create function pilot_private.analytics_classified_outcomes(p_university uuid,p_from date,p_to date)
returns table (id uuid,admitted_at timestamptz,day date,outcome text,record_visible boolean,
    topic text,original_language text,summary text)
language sql stable set search_path='' as $$
    select a.id,a.admitted_at,a.day,
      case when a.outcome in ('missing_knowledge','insufficient_evidence')
        and (traits.value->>'nonacademic')::boolean then 'nonacademic' else a.outcome end,
      a.record_visible,traits.value->>'topic',traits.value->>'original_language',traits.value->>'summary'
    from pilot_private.analytics_outcomes(p_university,p_from,p_to) a
    join pilot_private.inference_requests r on (r.university_id,r.id)=(p_university,a.id)
    left join public.pilot_turns t
      on (t.university_id,t.owner_id,t.conversation_id,t.turn)
        = (r.university_id,r.owner_id,r.result_conversation,r.result_turn)
    cross join lateral (select pilot_private.analytics_question_traits(t.question) as value) traits
$$;

revoke all on function pilot_private.analytics_question_traits(text),
    pilot_private.analytics_classified_outcomes(uuid,date,date) from public, anon, authenticated, service_role;

create or replace function public.pilot_questions_analytics(p_university uuid, p_from date, p_to date,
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
        'activity', (select jsonb_agg(jsonb_build_object('date', b.period,
            'received', coalesce(a.received, 0), 'answered', coalesce(a.answered, 0)) order by b.period)
            from buckets b left join activity a using (period)),
        'records', (select coalesce(jsonb_agg(s.item order by v.admitted_at desc, v.id desc), '[]')
            from visible_page v join safe_records s using (id)),
        'topics', (select coalesce(jsonb_agg(jsonb_build_object('label', g.topic, 'count', g.count)
            order by g.count desc, g.topic), '[]') from (
                select topic, count(*) from outcomes where topic is not null and record_visible group by topic
            ) g),
        'languages', (select coalesce(jsonb_agg(jsonb_build_object('label', g.original_language, 'count', g.count)
            order by g.count desc, g.original_language), '[]') from (
                select original_language, count(*) from outcomes
                where original_language is not null and topic is not null and record_visible group by original_language
            ) g),
        'attention', (select coalesce(jsonb_agg(s.item order by v.admitted_at desc, v.id desc), '[]')
            from attention v join safe_records s using (id)),
        'next_cursor', (select case when (select count(*) from page) > 25
            then (select id from visible_page order by admitted_at, id limit 1) end),
        'can_create_draft', pilot_private.analytics_allowed(p_university, 'knowledge_draft_create')
    ) into result;
    return result;
end $$;

create or replace function public.pilot_knowledge_draft_from_question(p_university uuid, p_request uuid)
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
        and not (pilot_private.analytics_question_traits(t.question)->>'nonacademic')::boolean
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


-- The archive verifies membership, conversation ownership, exact citations,
-- publication provenance and academic eligibility before returning metadata.
-- Looking up bytes is possible only for the exact authorized immutable version.
create function public.pilot_knowledge_cited_image(p_university uuid,p_conversation uuid,p_turn integer,p_source uuid)
returns jsonb language plpgsql stable security definer set search_path='' as $image$
declare
    cited jsonb;
    result jsonb;
begin
    cited:=public.pilot_knowledge_archive(p_university,p_conversation,array[p_turn],p_source,false)->'references'->0;
    if cited->>'kind' is distinct from 'image' or cited->>'allow_download' is distinct from 'true' then
        return jsonb_build_object('error','knowledge_unavailable');
    end if;
    select jsonb_build_object('mime',f.mime,'original',encode(f.original,'base64')) into result
    from pilot_private.knowledge_versions k
    join pilot_private.knowledge_draft_files f on (f.university_id,f.draft_id)=(k.university_id,k.draft_id)
    where (k.university_id,k.document_id,k.version)=
        (p_university,(cited->>'document_id')::uuid,(cited->>'version')::integer)
        and f.mime in ('image/jpeg','image/png') and f.original is not null;
    return coalesce(result,jsonb_build_object('error','knowledge_unavailable'));
end $image$;
revoke all on function public.pilot_knowledge_cited_image(uuid,uuid,integer,uuid) from public,anon,authenticated,service_role;
grant execute on function public.pilot_knowledge_cited_image(uuid,uuid,integer,uuid) to authenticated;

commit;
