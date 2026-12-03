begin;

-- Match the additive whole-utterance rules in pilot_intent.py without changing
-- stored turns, credits, source scope, or existing private analytics summaries.
create function pilot_private.analytics_outside_university(p_question text)
returns boolean language sql immutable set search_path='' as $outside$
    with cleaned as (
        select regexp_replace(lower(translate(regexp_replace(normalize(coalesce(p_question,''), NFKC),
          '[ـً-ٰٟ]', '', 'g'), 'أإآىؤئة', 'ااايويه')), '^[[:space:]]+|[[:space:]]+$', '', 'g') as q
    )
    select q ~ $social$^(?:(?:(?:hello|hi|hey|good (?:morning|afternoon|evening))[\s,!.]+)?(?:how (?:are you(?: doing)?|is it going)|how['’]s it going)(?: today)?|(?:(?:هلا|مرحبا|اهلا(?: وسهلا)?|السلام عليكم|صباح الخير|مساء الخير)[\s،,!.]+)?كيف(?:ك| (?:الحال|حالك|احوالك|امورك|اخبارك)))[\s.!?,؟،]*$$social$
        or q ~ $sports$^(?:who(?: do you (?:think|expect))? will win (?:the )?(?:(?:next|upcoming|[12][0-9]{3}) )?(?:fifa world cup|world cup|english premier league|premier league|uefa champions league|nba finals|super bowl)(?: (?:next year|this year|this season|[12][0-9]{3}))?|(?:مين|من)(?: (?:تتوقع|برايك|في رايك))?(?: (?:راح|سوف|رح))? (?:س?يفوز|س?يكسب) ب(?:كاس العالم(?: لكره القدم)?|دوري ابطال اوروبا|الدوري الانجليزي الممتاز)(?: (?:الجاي|القادم|القادمه|المقبل|المقبله|هذه السنه|هذا الموسم|[12][0-9]{3}))?)[\s.!?,؟،]*$$sports$ from cleaned
$outside$;

revoke all on function pilot_private.analytics_outside_university(text)
    from public, anon, authenticated, service_role;

create or replace function pilot_private.analytics_question_traits(p_question text)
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
    if pilot_private.analytics_outside_university(p_question) then
        return jsonb_build_object('nonacademic', true);
    end if;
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

commit;
