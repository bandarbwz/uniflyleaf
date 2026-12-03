begin;

-- Coarse routing metadata for Owner publications. Store only fixed public
-- topic keys per claim. The student path never searches restricted text.
create table pilot_private.audience_policy_topics (
    university_id uuid not null, chunk_id uuid not null, topic text not null,
    primary key (university_id,topic,chunk_id),
    foreign key (university_id,chunk_id) references public.pilot_source_chunks(university_id,id) on delete cascade
);
alter table pilot_private.audience_policy_topics enable row level security;
revoke all on pilot_private.audience_policy_topics from public,anon,authenticated,service_role;

create function pilot_private.tag_audience_policies(k pilot_private.knowledge_versions)
returns void language plpgsql set search_path='' as $$
begin
    if not exists(select from pilot_private.publication_origins o where (o.university_id,o.source_id,o.kind)=
        (k.university_id,k.document_id,'knowledge')) or not exists(
        select from pilot_private.academic_draft_scopes s where (s.university_id,s.draft_id)=(k.university_id,k.draft_id)
        and s.student_audience in ('local','international')
    ) then return; end if;
    -- These are subject indicators, never answers, source names or access grants.
    insert into pilot_private.audience_policy_topics
    select k.university_id,(part->>'id')::uuid,label
    from jsonb_array_elements(k.manifest::jsonb->'chunks') part
    cross join (values
        ('credit_load','credit[- ]hours?|course load|credit load|overload|credits per semester|العبء الدراسي|الساعات المعتمدة'),
        ('library_hours','library.{0,50}(open|hours|clos)|opening hours.{0,40}library|ساعات عمل المكتبة|تفتح المكتبة'),
        ('library_borrow','(borrow|renew|overdue|loan).{0,55}(book|librar)|(librar|book).{0,55}(borrow|renew|overdue|loan)|إعارة الكتب|استعارة الكتب'),
        ('recheck_marks','re-?check.{0,60}(exam|mark|grade|paper)|(exam|mark|grade|paper).{0,60}re-?check|مراجعة الدرجات'),
        ('add_drop','add.{0,15}drop|drop.{0,15}add|الحذف والإضافة|حذف وإضافة'),
        ('programme_contact','head of (the )?program|programme contact|رئيس البرنامج|رئيس التخصص'),
        ('attendance','attendance.{0,75}(minimum|must|required|percent|%)|(minimum|required|%).{0,45}attendance|نسبة الحضور'),
        ('visa','student (visa|pass)|visa (requirement|renewal|application)|تأشيرة الطالب'),
        ('graduation','graduat.{0,50}(require|credit|complet|eligible)|(require|credit).{0,35}graduat|شروط التخرج'),
        ('financial_aid','scholarship|bursary|financial aid|منحة دراسية|مساعدة مالية'),
        ('assessment','passing (grade|mark)|pass mark|grade point|grading scale|إعادة الامتحان|درجة النجاح'),
        ('fees','tuition|refund|fee.{0,35}(due|payment|payable|schedule)|الرسوم الدراسية|استرداد الرسوم'),
        ('appeal','appeal.{0,60}(day|submit|form|deadline|exam|grade)|تقديم الاستئناف'),
        ('withdrawal','withdraw.{0,60}(subject|course|deadline|semester)|الانسحاب من المقرر'),
        ('hackathon','hackathon|mobile app competition|مسابقة تطبيقات')
    ) t(label,pattern)
    where part->>'text' ~* t.pattern
      and part->>'text' !~ '(\.{2,}|…)\s*[[:digit:]]+\s*$'
      and part->>'text' ~* '(\m(must|shall|may|can|requires?|required|submits?|eligible|needs?|approval|approved|permitted|entitled|allowed|opens|closes|between|within)\M|[[:digit:]]+\s*(%|credits?|credit hours?|working days?|hours? per|ringgit)|يجب|يمكن|يسمح|يشترط|يلزم|تفتح)'
    on conflict do nothing;
end $$;
revoke all on function pilot_private.tag_audience_policies(pilot_private.knowledge_versions) from public,anon,authenticated,service_role;

create function pilot_private.index_audience_policy_topics() returns trigger
language plpgsql set search_path='' as $$
begin
    perform pilot_private.tag_audience_policies(new);
    return new;
end $$;
revoke all on function pilot_private.index_audience_policy_topics() from public,anon,authenticated,service_role;
create trigger index_audience_policy_topics after insert on pilot_private.knowledge_versions
    for each row execute function pilot_private.index_audience_policy_topics();
-- Existing approved versions retain their original identifiers, manifests and citations.
select pilot_private.tag_audience_policies(k) from pilot_private.knowledge_versions k
join pilot_private.academic_draft_scopes s using(university_id,draft_id)
where s.student_audience in ('local','international');

create function public.pilot_audience_policy_applicable(p_university uuid,p_worker text,p_intents text[])
returns jsonb language plpgsql security definer set search_path='' as $$
begin
    perform pilot_private.usage_control(p_worker);
    if pilot_private.active_role(p_university) is distinct from 'student' then
        return jsonb_build_object('error','forbidden');
    end if;
    if coalesce(cardinality(p_intents),0) not between 1 and 24 then
        return jsonb_build_object('error','invalid_input');
    end if;
    return jsonb_build_object('applicable',
        not exists(select from pilot_private.legacy_preview_tenants where university_id=p_university)
        and not exists(select from pilot_private.student_eligibility where university_id=p_university and user_id=auth.uid())
        and exists(select from pilot_private.audience_policy_topics t join public.pilot_source_chunks c
            on (c.university_id,c.id)=(t.university_id,t.chunk_id)
            where t.university_id=p_university and t.topic=any(p_intents)
              and pilot_private.knowledge_version_current(c.university_id,c.document_id,c.version,statement_timestamp())
              and pilot_private.academic_entities_allowed(c.university_id,c.document_id,c.version)
              and pilot_private.claim_current(c.university_id,c.id,statement_timestamp())));
end $$;
revoke all on function public.pilot_audience_policy_applicable(uuid,text,text[]) from public,anon,authenticated,service_role;
grant execute on function public.pilot_audience_policy_applicable(uuid,text,text[]) to authenticated;
commit;
