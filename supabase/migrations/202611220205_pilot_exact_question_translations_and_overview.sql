begin;

-- Reviewed equivalent phrases. Only a full supported grammar match can be
-- called a translation. Unrecognized meaning stays generalized or withheld.
-- No arbitrary text, names, identifiers, user-supplied slots, or contact
-- information can enter the output, and no external translator is called.
create function pilot_private.analytics_exact_translation(p_question text)
returns text language plpgsql immutable set search_path='' as $translation$
declare q text;
begin
    q:=lower(translate(regexp_replace(coalesce(p_question,''),'[ـً-ٰٟ]','','g'),'أإآىؤئة','ااايويه'));
    -- A trailing explicitly identified personal disclosure is not part of the
    -- university question. Never interpolate any part of the tail into output.
    q:=regexp_replace(q, '[؟?.؛][[:space:]]*(?:اسمي|بريدي|ايميلي|رقم هاتفي|رقم الطالب|جواز سفري|my name is|my email|my phone|my student id|my passport)[[:space:]]+.*$', '', 'n');
    q:=btrim(regexp_replace(regexp_replace(q,'[[:space:]]+',' ','g'),'[؟?.![:space:]]+$',''));
    return case
        when q ~ '^(كيف|شلون) (اقدر |يمكنني )?(اطلب|اقدم طلب|تقديم طلب|طلب) (اعاده تصحيح ورقه الامتحان|اعاده تصحيح ورقتي الامتحانيه)$'
            or q='how can i request an examination paper recheck'
            then 'How can I request an examination paper recheck?'
        when q ~ '^(هل )?(يستطيع|يمكن) (للطلاب|الطلاب|للطلبه|الطلبه) المحليين (طلب|تقديم طلب) (اعاده تصحيح ورقه الامتحان)$'
            or q='can local students request an examination paper recheck'
            then 'Can local students request an examination paper recheck?'
        when q ~ '^(متي|ما هو) (اخر موعد|الموعد النهائي) ل(اضافه|حذف) المواد (او|و) (حذفها|اضافتها)$'
            or q ~ '^what is the deadline for (adding or dropping|adding and dropping) subjects$'
            then 'What is the deadline for adding or dropping subjects?'
        when q ~ '^(كم يستغرق|كم من الوقت يستغرق) (معالجه |البت في )?طلب (اضافه|حذف) المواد (او|و) (حذفها|اضافتها)$'
            or q='how long does it take to process an add or drop request'
            then 'How long does it take to process an add or drop request?'
        when q ~ '^(ما هي|ما) متطلبات تجديد (تاشيره الطالب|تاشيره الدراسه)$'
            or q='what are the requirements for renewing a student visa'
            then 'What are the requirements for renewing a student visa?'
        when q ~ '^(ما هو|ما) (الحد الادني لنسبه الحضور|الحد الادني المطلوب للحضور)$'
            or q='what is the minimum required attendance percentage'
            then 'What is the minimum required attendance percentage?'
        when q ~ '^(اين|وين) (مكتبه الجامعه|المكتبه الجامعيه)$'
            or q='where is the university library'
            then 'Where is the university library?'
        when q ~ '^(متي|متى) (يغلق|ينتهي) التسجيل في (مسابقه تطبيقات الجوال|مسابقه تطبيقات الهاتف المحمول)$'
            or q='when does registration for the mobile app competition close'
            then 'When does registration for the mobile app competition close?'
        else null
    end;
end $translation$;

alter function public.pilot_questions_analytics(uuid,date,date,text,text,text,uuid)
    rename to analytics_without_exact_translation;
alter function public.analytics_without_exact_translation(uuid,date,date,text,text,text,uuid) set schema pilot_private;
revoke all on function pilot_private.analytics_without_exact_translation(uuid,date,date,text,text,text,uuid)
    from public,anon,authenticated,service_role;

create function pilot_private.analytics_label_translations(p_university uuid,p_records jsonb)
returns jsonb language sql stable set search_path='' as $$
    select coalesce(jsonb_agg(item || jsonb_build_object('translation', result.translation) order by item_position),'[]')
    from jsonb_array_elements(p_records) with ordinality safe_items(item,item_position)
    left join lateral (
        select pilot_private.analytics_exact_translation(t.question) as translation
        from pilot_private.inference_requests r join public.pilot_turns t
          on (t.university_id,t.owner_id,t.conversation_id,t.turn)=
             (r.university_id,r.owner_id,r.result_conversation,r.result_turn)
        where (r.university_id,r.id)=(p_university,(item->>'id')::uuid) and r.state='completed'
            and item->>'status'<>'nonacademic'
    ) result on true
$$;
revoke all on function pilot_private.analytics_exact_translation(text),
    pilot_private.analytics_label_translations(uuid,jsonb) from public,anon,authenticated,service_role;

create function public.pilot_questions_analytics(p_university uuid,p_from date,p_to date,p_bucket text,p_status text,
    p_search text,p_after uuid)
returns jsonb language plpgsql stable security definer set search_path='' as $$
declare safe_result jsonb;
begin
    safe_result:=pilot_private.analytics_without_exact_translation(p_university,p_from,p_to,p_bucket,p_status,p_search,p_after);
    if safe_result?'error' then return safe_result; end if;
    return safe_result||jsonb_build_object(
        'records',pilot_private.analytics_label_translations(p_university,safe_result->'records'),
        'attention',pilot_private.analytics_label_translations(p_university,safe_result->'attention'));
end $$;
revoke all on function public.pilot_questions_analytics(uuid,date,date,text,text,text,uuid)
    from public,anon,authenticated,service_role;
grant execute on function public.pilot_questions_analytics(uuid,date,date,text,text,text,uuid) to authenticated;

alter function public.pilot_admin_overview(uuid) rename to dashboard_without_classified_topics;
alter function public.dashboard_without_classified_topics(uuid) set schema pilot_private;
revoke all on function pilot_private.dashboard_without_classified_topics(uuid) from public,anon,authenticated,service_role;

create function public.pilot_admin_overview(p_university uuid)
returns jsonb language plpgsql stable security definer set search_path='' as $$
declare
    baseline jsonb:=pilot_private.dashboard_without_classified_topics(p_university);
    today date:=pilot_private.usage_day(statement_timestamp());
    may_see_topics boolean;
    activity jsonb;
    topics jsonb;
    missing bigint;
    admitted bigint;
begin
    if baseline?'error' then return baseline; end if;
    may_see_topics:=pilot_private.analytics_allowed(p_university,'analytics_read');
    with outcomes as materialized (
        select * from pilot_private.analytics_classified_outcomes(p_university,today-6,today)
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
           (select count(*) from outcomes)
      into activity,missing,topics,admitted;
    return baseline||jsonb_build_object('unanswered',missing,'received',admitted,'activity',activity,'topics',topics);
end $$;
revoke all on function public.pilot_admin_overview(uuid) from public,anon,authenticated,service_role;
grant execute on function public.pilot_admin_overview(uuid) to authenticated;

commit;
