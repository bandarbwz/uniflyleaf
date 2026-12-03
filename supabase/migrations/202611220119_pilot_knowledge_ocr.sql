-- Local OCR only suggests text. This RPC stores an administrator-reviewed
-- page transcript against exactly one draft revision; it cannot mark a
-- draft reviewed or published and cannot modify the original bytes.
begin;
alter table pilot_private.knowledge_draft_files drop constraint knowledge_draft_files_check;
alter table pilot_private.knowledge_draft_files add constraint knowledge_draft_files_shape check (
    (mime='application/pdf' and octet_length(original) between 8 and 20971520
      and jsonb_array_length(pages) between 1 and 400)
    or (mime in ('image/png','image/jpeg') and octet_length(original) between 8 and 2097152 and (
        (extraction='ocr_pending' and pages='[]')
        or (extraction='extracted' and jsonb_array_length(pages)=1
            and pages->0 @> '{"page":1,"method":"administrator_verified"}'
            and jsonb_typeof(pages->0->'text')='string'
            and coalesce(length(btrim(pages->0->>'text')),0) between 1 and 16000)))
);

create function public.pilot_knowledge_correct_text(p_university uuid,p_id uuid,p_revision integer,
    p_page integer,p_text text,p_confirm boolean)
returns jsonb language plpgsql security definer set search_path='' as $$
declare d pilot_private.knowledge_drafts; f pilot_private.knowledge_draft_files;
    updated_pages jsonb; updated_state text; reviewed_page jsonb; now_at timestamptz;
begin
    if not pilot_private.knowledge_lock_editor(p_university) then
        return jsonb_build_object('error','forbidden');
    end if;
    if p_confirm is distinct from true or p_page is null or p_page not between 1 and 400
        or p_text is null or p_text !~ '[^[:space:]]' or char_length(p_text)>16000 then
        return jsonb_build_object('error','invalid_input');
    end if;
    select * into d from pilot_private.knowledge_drafts
        where (university_id,id)=(p_university,p_id) for update;
    if not found then return jsonb_build_object('error','knowledge_unavailable'); end if;
    if d.revision is distinct from p_revision or d.status<>'draft' then
        return jsonb_build_object('error','knowledge_changed');
    end if;
    select * into f from pilot_private.knowledge_draft_files where (university_id,draft_id)=(p_university,p_id);
    if not found or d.kind not in ('pdf','image') then return jsonb_build_object('error','knowledge_unavailable'); end if;
    reviewed_page:=jsonb_build_object('page',p_page,'text',btrim(p_text),'method','administrator_verified');
    if d.kind='image' and p_page=1 then
        updated_pages:=jsonb_build_array(reviewed_page);
    elsif d.kind='pdf' and f.pages->(p_page-1)->>'page' = p_page::text then
        updated_pages:=jsonb_set(f.pages,array[(p_page-1)::text],reviewed_page,false);
    else
        return jsonb_build_object('error','invalid_input');
    end if;
    if octet_length(updated_pages::text)>3000000 then return jsonb_build_object('error','invalid_input'); end if;
    updated_state:=case when exists (select 1 from jsonb_array_elements(updated_pages) page
        where coalesce(page->>'text','') !~ '[^[:space:]]') then 'ocr_pending' else 'extracted' end;
    now_at:=clock_timestamp();
    update pilot_private.knowledge_draft_files set pages=updated_pages,extraction=updated_state
        where (university_id,draft_id)=(p_university,p_id);
    update pilot_private.knowledge_drafts set updated_by=auth.uid(),updated_at=now_at,revision=revision+1
        where (university_id,id)=(p_university,p_id);
    insert into pilot_private.knowledge_audit(university_id,document_id,draft_id,action,actor_id,detail)
        values(p_university,coalesce(d.source_id,d.id),d.id,'knowledge_text_corrected',auth.uid(),
            jsonb_build_object('page',p_page,'kind',d.kind,'revision',d.revision+1));
    return jsonb_build_object('id',p_id,'revision',d.revision+1,'extraction',updated_state);
end $$;
revoke all on function public.pilot_knowledge_correct_text(uuid,uuid,integer,integer,text,boolean)
    from public,anon,service_role;
grant execute on function public.pilot_knowledge_correct_text(uuid,uuid,integer,integer,text,boolean) to authenticated;

create or replace function public.pilot_knowledge_transition(p_university uuid,p_id uuid,p_revision integer,
    p_action text,p_reason text)
returns jsonb language plpgsql security definer set search_path='' as $$
declare
    permission text; next_state text; expected_state text; d pilot_private.knowledge_drafts;
begin
    case p_action
        when 'submit' then permission:='knowledge_submit'; expected_state:='draft'; next_state:='in_review';
        when 'approve' then permission:='knowledge_review'; expected_state:='in_review'; next_state:='approved';
        when 'return' then permission:='knowledge_review'; next_state:='draft';
        else return jsonb_build_object('error','invalid_input');
    end case;
    if not pilot_private.knowledge_action_lock(p_university,permission) then
        return jsonb_build_object('error','forbidden');
    end if;
    select * into d from pilot_private.knowledge_drafts where university_id=p_university and id=p_id for update;
    if not found then return jsonb_build_object('error','knowledge_unavailable'); end if;
    if d.revision is distinct from p_revision or (p_action='return' and d.status not in ('in_review','approved'))
        or (expected_state is not null and d.status<>expected_state) then
        return jsonb_build_object('error','knowledge_changed');
    end if;
    if (p_action='return' and coalesce(length(btrim(p_reason)),0)=0) or coalesce(length(p_reason),0)>1000 then
        return jsonb_build_object('error','invalid_input');
    end if;
    if p_action='approve' and d.kind in ('image','pdf') and not exists (
        select 1 from pilot_private.knowledge_draft_files
        where university_id=p_university and draft_id=p_id and extraction='extracted'
    ) then return jsonb_build_object('error','knowledge_ocr_pending'); end if;
    if p_action='approve' and d.kind='instruction' and length(btrim(d.body))=0 then
        return jsonb_build_object('error','invalid_input');
    end if;
    update pilot_private.knowledge_drafts set status=next_state,revision=revision+1,updated_at=clock_timestamp()
        where university_id=p_university and id=p_id;
    insert into pilot_private.knowledge_audit(university_id,document_id,draft_id,action,actor_id,detail)
        values(p_university,coalesce(d.source_id,d.id),d.id,p_action,auth.uid(),jsonb_build_object('reason',p_reason));
    return jsonb_build_object('id',p_id,'status',next_state,'revision',d.revision+1);
end $$;

create or replace function pilot_private.pilot_knowledge_publish(p_university uuid,p_id uuid,p_revision integer,
    p_effective timestamptz,p_expires timestamptz,p_snapshot text,p_manifest text,p_conflicts jsonb,
    p_override text,p_worker text)
returns jsonb language plpgsql security definer set search_path='' as $$
declare
    d pilot_private.knowledge_drafts; prior public.pilot_source_versions; doc uuid; new_version integer;
    now_at timestamptz; starts timestamptz; parts jsonb; f pilot_private.knowledge_draft_files; msg jsonb;
begin
    if not pilot_private.knowledge_action_lock(p_university,'knowledge_publish') or not exists (
        select 1 from pilot_private.knowledge_upload_config where
        char_length(p_worker) between 24 and 128 and worker_digest=sha256(convert_to(p_worker,'UTF8'))
    ) then return jsonb_build_object('error','forbidden'); end if;
    if coalesce(jsonb_typeof(p_conflicts),'')<>'array' or octet_length(p_conflicts::text)>750000 then
        return jsonb_build_object('error','invalid_input');
    end if;
    if jsonb_array_length(p_conflicts)>0 then
        if coalesce(length(btrim(p_override)),0) not between 1 and 1000 then
            return jsonb_build_object('error','knowledge_conflict');
        end if;
        if not pilot_private.knowledge_action_lock(p_university,'knowledge_override') then
            return jsonb_build_object('error','forbidden');
        end if;
    end if;
    select * into d from pilot_private.knowledge_drafts where university_id=p_university and id=p_id for update;
    if not found then return jsonb_build_object('error','knowledge_unavailable'); end if;
    if d.status<>'approved' or d.revision is distinct from p_revision then
        return jsonb_build_object('error','knowledge_changed');
    end if;
    select * into f from pilot_private.knowledge_draft_files where university_id=p_university and draft_id=p_id;
    if d.kind in ('image','pdf') and f.extraction is distinct from 'extracted' then
        return jsonb_build_object('error','knowledge_ocr_pending');
    end if;
    if coalesce(octet_length(p_manifest),0) not between 1 and 3200000 then
        return jsonb_build_object('error','invalid_input');
    end if;
    msg:=p_manifest::jsonb;
    parts:=msg->'chunks';
    if coalesce(jsonb_typeof(parts),'')<>'array' or jsonb_array_length(parts) not between 1 and 350
        or msg->>'title' is distinct from d.title or msg->>'kind' is distinct from d.kind then
        return jsonb_build_object('error','invalid_input');
    end if;
    perform pg_advisory_xact_lock(hashtextextended(p_university::text,220105));
    now_at:=clock_timestamp();
    if encode(sha256(convert_to(pilot_private.knowledge_corpus(p_university,now_at)::text,'UTF8')),'hex')
        is distinct from p_snapshot then return jsonb_build_object('error','knowledge_changed'); end if;
    starts:=greatest(coalesce(p_effective,now_at),now_at);
    if (p_effective is not null and not isfinite(p_effective))
        or (p_expires is not null and (not isfinite(p_expires) or p_expires<=starts)) then
        return jsonb_build_object('error','knowledge_schedule');
    end if;
    doc:=coalesce(d.source_id,d.id);
    select * into prior from public.pilot_source_versions v where v.university_id=p_university
        and v.document_id=doc order by v.version desc limit 1;
    new_version:=coalesce(prior.version,0)+1;
    if exists(select 1 from public.pilot_source_versions v where v.university_id=p_university
        and v.document_id=doc and v.withdrawn_at is null and v.effective_at>now_at)
        or exists(select 1 from public.pilot_source_versions v where v.university_id=p_university
            and v.document_id=doc and v.expires_at<starts
            and pilot_private.knowledge_version_current(p_university,doc,v.version,now_at)) then
        return jsonb_build_object('error','knowledge_schedule');
    end if;
    insert into public.pilot_source_versions(university_id,document_id,version,bundle_sha256,published_at,effective_at,expires_at)
        values(p_university,doc,new_version,encode(sha256(convert_to(p_manifest,'UTF8')),'hex'),now_at,starts,p_expires);
    insert into public.pilot_source_chunks(university_id,document_id,version,id,pdf_page)
        select p_university,doc,new_version,(part->>'id')::uuid,(part->>'page')::integer
        from jsonb_array_elements(parts) part;
    insert into pilot_private.knowledge_versions values(p_university,doc,new_version,d.id,p_manifest);
    insert into pilot_private.knowledge_downloads(university_id,document_id)
        values(p_university,doc) on conflict do nothing;
    update pilot_private.knowledge_drafts set status='published',source_id=doc,revision=revision+1,updated_at=now_at
        where university_id=p_university and id=d.id;
    insert into pilot_private.knowledge_audit(university_id,document_id,draft_id,version,action,actor_id,detail)
        values(p_university,doc,d.id,new_version,case when new_version=1 then 'publish' else 'replace' end,
               auth.uid(),jsonb_build_object('effective_at',starts,'expires_at',p_expires));
    if jsonb_array_length(p_conflicts)>0 then
        insert into pilot_private.knowledge_audit(university_id,document_id,draft_id,version,action,actor_id,detail)
            values(p_university,doc,d.id,new_version,'conflict_override',auth.uid(),
                jsonb_build_object('reason',p_override,'conflicts',p_conflicts));
    elsif p_override is not null and length(btrim(p_override)) between 1 and 1000 then
        insert into pilot_private.knowledge_audit(university_id,document_id,draft_id,version,action,actor_id,detail)
            values(p_university,doc,d.id,new_version,'conflict_resolution',auth.uid(),jsonb_build_object('reason',p_override));
    end if;
    return jsonb_build_object('id',doc,'version',new_version,'status','published');
end $$;

create or replace view pilot_private.audit_actions as
select * from (values
    ('knowledge_draft_created','Knowledge Base','Knowledge draft','Draft created'),
    ('knowledge_text_corrected','Knowledge Base','Knowledge draft','Source text verified'),
    ('knowledge_draft_modified','Knowledge Base','Knowledge draft','Draft updated'),
    ('knowledge_draft_deleted','Knowledge Base','Knowledge draft','Draft deleted'),
    ('missing_knowledge_draft_created','Questions Analytics','Knowledge draft','Missing knowledge draft created'),
    ('submit','Knowledge Base','Knowledge draft','Submitted for review'),
    ('return','Knowledge Base','Knowledge draft','Returned for changes'),
    ('approve','Knowledge Base','Knowledge draft','Review approved'),
    ('publish','Knowledge Base','Knowledge source','Published immediately'),
    ('replace','Knowledge Base','Knowledge source','Replacement published immediately'),
    ('publish_scheduled','Knowledge Base','Knowledge source','Publication scheduled'),
    ('replace_scheduled','Knowledge Base','Knowledge source','Replacement scheduled'),
    ('clone','Knowledge Base','Knowledge source','Version draft created'),
    ('withdraw','Knowledge Base','Knowledge source','Version withdrawn'),
    ('download','Knowledge Base','Knowledge source','Download permission changed'),
    ('conflict_override','Knowledge Base','Knowledge source','Conflict overridden'),
    ('conflict_resolution','Knowledge Base','Knowledge source','Conflict resolved'),
    ('academic_create','Academic Catalog','Academic entity','Academic entry created'),
    ('academic_edit','Academic Catalog','Academic entity','Academic entry updated'),
    ('academic_lifecycle','Academic Catalog','Academic entity','Academic entry status changed'),
    ('academic_suggestion_edit','Academic Catalog','Knowledge source','Academic suggestion edited'),
    ('academic_suggestion_approve','Academic Catalog','Knowledge source','Academic suggestion approved'),
    ('academic_suggestion_reject','Academic Catalog','Knowledge source','Academic suggestion rejected'),
    ('academic_context_confirmed','Academic Catalog','Student academic profile','Academic context confirmed'),
    ('academic_scope_confirmed','Academic Catalog','Knowledge draft','Academic scope confirmed'),
    ('announcement_draft_saved','Announcements','Announcement','Announcement draft saved'),
    ('announcement_audience_changed','Announcements','Announcement','Announcement audience changed'),
    ('announcement_scheduled','Announcements','Announcement','Announcement scheduled'),
    ('announcement_published','Announcements','Announcement','Announcement published immediately'),
    ('announcement_withdrawn','Announcements','Announcement','Announcement withdrawn'),
    ('announcement_schedule_cancelled','Announcements','Announcement','Announcement schedule cancelled'),
    ('event_created','Announcements','Legacy event','Legacy event created'),
    ('event_poster_uploaded','Announcements','Legacy event','Legacy event poster uploaded'),
    ('event_published','Announcements','Legacy event','Legacy event published'),
    ('event_cancelled','Announcements','Legacy event','Legacy event cancelled'),
    ('student_invitation_issued','Students Management','Invitation','Student invitation issued'),
    ('student_invitation_revoked','Students Management','Invitation','Student invitation revoked'),
    ('student_invitation_resent','Students Management','Invitation','Student invitation resent'),
    ('student_invitation_accepted','Students Management','Invitation','Student invitation accepted'),
    ('student_invitation_batch_imported','Students Management','CSV invitation batch','Invitation CSV imported'),
    ('student_registration_requested','Students Management','Registration','Registration requested'),
    ('student_registration_automatically_approved','Students Management','Registration','Registration automatically approved'),
    ('student_registration_approved','Students Management','Registration','Registration approved'),
    ('student_registration_rejected','Students Management','Registration','Registration rejected'),
    ('student_membership_active','Students Management','Student membership','Student membership activated'),
    ('student_membership_suspended','Students Management','Student membership','Student membership suspended'),
    ('student_membership_revoked','Students Management','Student membership','Student membership revoked'),
    ('student_registration_policy_changed','Students Management','Registration policy','Registration policy changed'),
    ('student_usage_limits_changed','Students Management','Usage policy','Student usage limits changed'),
    ('branding_save','Branding & Theme','Branding','Branding draft saved'),
    ('branding_publish','Branding & Theme','Branding','Branding published'),
    ('branding_discard','Branding & Theme','Branding','Branding draft discarded'),
    ('branding_restore','Branding & Theme','Branding','Default branding restored'),
    ('team_invitation_issued','Settings','Administrator invitation','Administrator invitation issued'),
    ('team_invitation_resent','Settings','Administrator invitation','Administrator invitation resent'),
    ('team_invitation_revoked','Settings','Administrator invitation','Administrator invitation revoked'),
    ('team_member_activated','Settings','Administrator membership','Administrator activated'),
    ('team_member_suspended','Settings','Administrator membership','Administrator suspended'),
    ('team_member_reactivated','Settings','Administrator membership','Administrator reactivated'),
    ('team_member_revoked','Settings','Administrator membership','Administrator revoked'),
    ('team_permissions_changed','Settings','Administrator membership','Administrator permissions changed'),
    ('team_attempt_limit_requested','Settings','University attempt limits','Attempt limit change requested'),
    ('university_provisioned','Onboarding','University','University provisioned'),
    ('onboarding_invite_owner','Onboarding','University','First Owner invited'),
    ('onboarding_resend_owner','Onboarding','University','First Owner invitation resent'),
    ('onboarding_revoke_owner','Onboarding','University','First Owner invitation revoked'),
    ('onboarding_owner_accepted','Onboarding','University','First Owner accepted invitation'),
    ('onboarding_stage_completed','Onboarding','University','Onboarding stage validated'),
    ('onboarding_submitted','Onboarding','University','Submitted for final activation'),
    ('university_activated','Onboarding','University','University activated'),
    ('onboarding_domain_challenge','Onboarding','University','Domain proof requested'),
    ('onboarding_domain_verified','Onboarding','University','Domain ownership verified'),
    ('onboarding_domain_revoked','Onboarding','University','Domain ownership revoked')
) as actions(code,category,resource,label);

alter function pilot_private.audit_details(text,jsonb) rename to audit_details_before_ocr;
create function pilot_private.audit_details(p_action text,p_data jsonb)
returns jsonb language sql stable set search_path='' as $$
    select case when p_action='knowledge_text_corrected'
        then pilot_private.audit_fields(p_data,array['page','revision'],'integer')
        else pilot_private.audit_details_before_ocr(p_action,p_data) end
$$;

commit;
