begin;

alter table pilot_private.knowledge_permissions drop constraint knowledge_permissions_permission_check;
alter table pilot_private.knowledge_permissions add check (permission in (
    'knowledge_read','knowledge_write','knowledge_submit','knowledge_review','knowledge_publish',
    'knowledge_withdraw','knowledge_override','knowledge_download','academic_read','academic_manage','academic_context',
    'announcement_read','announcement_write','announcement_publish','announcement_withdraw',
    'student_read','student_invite','student_approve','student_status','student_academic','student_limits',
    'branding_read','branding_write','branding_publish','audit_read'));

alter table pilot_private.knowledge_audit
    add column recorded_actor_id uuid, add column actor_role_at_event text, add column recorded_xid xid8;
alter table public.pilot_event_audit
    add column recorded_actor_id uuid, add column actor_role_at_event text, add column recorded_xid xid8;
revoke select on public.pilot_event_audit from authenticated;
grant select (university_id,event_id,id,actor_id,action,occurred_at) on public.pilot_event_audit to authenticated;
create index pilot_knowledge_audit_order on pilot_private.knowledge_audit(university_id,occurred_at desc,id desc);
create index pilot_event_audit_order on public.pilot_event_audit(university_id,occurred_at desc,id desc);

create function pilot_private.audit_capture_actor()
returns trigger language plpgsql set search_path='' as $$
begin
    if tg_op='UPDATE' then
        new.recorded_actor_id:=coalesce(old.recorded_actor_id,old.actor_id);
        return new;
    end if;
    new.recorded_actor_id:=new.actor_id;
    new.recorded_xid:=pg_current_xact_id();
    select case when m.role='university_admin' and d.user_id is not null then 'university_owner' else m.role end
    into new.actor_role_at_event
    from public.pilot_memberships m
    left join pilot_private.dashboard_access d on (d.university_id,d.user_id,d.access_kind)=
        (m.university_id,m.user_id,'owner')
    where (m.university_id,m.user_id)=(new.university_id,new.actor_id);
    return new;
end $$;
create trigger capture_audit_actor before insert on pilot_private.knowledge_audit
    for each row execute function pilot_private.audit_capture_actor();
create trigger capture_audit_actor before insert on public.pilot_event_audit
    for each row execute function pilot_private.audit_capture_actor();
-- The legacy Auth foreign key may clear actor_id. Retain its exact prior value
-- separately, including for records created before the actor snapshot existed.
create trigger preserve_event_audit_actor before update of actor_id on public.pilot_event_audit
    for each row when (old.actor_id is not null and new.actor_id is null)
    execute function pilot_private.audit_capture_actor();

-- The authorized legacy implementations become private. The wrappers share the
-- editor's locks and transaction, so a failed audit insert rolls back the mutation.
alter function public.pilot_knowledge_save(uuid,uuid,integer,text,text,text,jsonb,text) set schema pilot_private;
alter function public.pilot_knowledge_delete(uuid,uuid,integer) set schema pilot_private;
revoke all on function pilot_private.pilot_knowledge_save(uuid,uuid,integer,text,text,text,jsonb,text),
    pilot_private.pilot_knowledge_delete(uuid,uuid,integer) from public,anon,authenticated,service_role;

create function public.pilot_knowledge_save(p_university uuid,p_id uuid,p_revision integer,
    p_kind text,p_title text,p_body text,p_file jsonb,p_worker text)
returns jsonb language plpgsql security definer set search_path='' as $$
declare prior pilot_private.knowledge_drafts; saved pilot_private.knowledge_drafts; result jsonb;
begin
    if not pilot_private.knowledge_lock_editor(p_university) then
        return jsonb_build_object('error','forbidden');
    end if;
    if p_id is not null then
        select * into prior from pilot_private.knowledge_drafts where (university_id,id)=(p_university,p_id) for update;
    end if;
    result:=pilot_private.pilot_knowledge_save(p_university,p_id,p_revision,p_kind,p_title,p_body,p_file,p_worker);
    if result ? 'error' then return result; end if;
    select * into strict saved from pilot_private.knowledge_drafts where (university_id,id)=(p_university,(result->>'id')::uuid);
    insert into pilot_private.knowledge_audit(university_id,document_id,draft_id,action,actor_id,detail)
        values(p_university,coalesce(saved.source_id,saved.id),saved.id,
            case when p_id is null then 'knowledge_draft_created' else 'knowledge_draft_modified' end,auth.uid(),
            jsonb_build_object('before',jsonb_build_object('kind',prior.kind,'revision',prior.revision,'status',prior.status),
                'after',jsonb_build_object('kind',saved.kind,'revision',saved.revision,'status',saved.status),
                'title_changed',prior.title is distinct from saved.title,
                'body_changed',prior.body is distinct from saved.body,'file_supplied',p_file is not null));
    return result;
end $$;

create function public.pilot_knowledge_delete(p_university uuid,p_id uuid,p_revision integer)
returns jsonb language plpgsql security definer set search_path='' as $$
declare prior pilot_private.knowledge_drafts; result jsonb;
begin
    if not pilot_private.knowledge_lock_editor(p_university) then
        return jsonb_build_object('error','forbidden');
    end if;
    select * into prior from pilot_private.knowledge_drafts where (university_id,id)=(p_university,p_id) for update;
    result:=pilot_private.pilot_knowledge_delete(p_university,p_id,p_revision);
    if result ? 'error' then return result; end if;
    insert into pilot_private.knowledge_audit(university_id,document_id,draft_id,action,actor_id,detail)
        values(p_university,coalesce(prior.source_id,prior.id),prior.id,'knowledge_draft_deleted',auth.uid(),
            jsonb_build_object('before',jsonb_build_object('kind',prior.kind,'revision',prior.revision,'status',prior.status)));
    return result;
end $$;

create function pilot_private.audit_missing_knowledge()
returns trigger language plpgsql set search_path='' as $$
begin
    insert into pilot_private.knowledge_audit(university_id,document_id,draft_id,action,actor_id,detail)
        values(new.university_id,new.id,new.id,'missing_knowledge_draft_created',auth.uid(),
            jsonb_build_object('reason_code',new.origin_reason,'after',jsonb_build_object(
                'kind',new.kind,'revision',new.revision,'status',new.status)));
    return new;
end $$;
create trigger audit_missing_knowledge after insert on pilot_private.knowledge_drafts
    for each row when (new.origin_request_id is not null) execute function pilot_private.audit_missing_knowledge();

create function pilot_private.audit_invite_batch()
returns trigger language plpgsql set search_path='' as $$
declare counts jsonb;
begin
    select jsonb_build_object('total_rows',count(*),
        'successful_invitations',count(*) filter (where state='created'),
        'skipped_duplicates',count(*) filter (where state in ('duplicate_row','invite_pending','already_member')),
        'rejected_rows',count(*) filter (where state is null or state not in ('created','duplicate_row','invite_pending','already_member')))
    into counts from (select value->>'status' as state from jsonb_array_elements(new.result)) rows;
    insert into pilot_private.knowledge_audit(university_id,document_id,action,actor_id,detail)
        values(new.university_id,new.batch_id,'student_invitation_batch_imported',new.actor_id,counts);
    return new;
end $$;
create trigger audit_invite_batch after insert on pilot_private.student_invite_batches
    for each row execute function pilot_private.audit_invite_batch();

-- Known event codes only. Historical or future codes without a projection retain
-- identifiers and dates but cannot expose unreviewed metadata.
create view pilot_private.audit_actions as
select * from (values
    ('knowledge_draft_created','Knowledge Base','Knowledge draft','Draft created'),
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
    ('branding_restore','Branding & Theme','Branding','Default branding restored')
) as actions(code,category,resource,label);

create function pilot_private.audit_fields(p_data jsonb,p_keys text[],p_kind text)
returns jsonb language sql immutable set search_path='' as $$
    select coalesce(jsonb_object_agg(key,value),'{}') from unnest(p_keys) key
    cross join lateral (select p_data->key as value,p_data->>key as scalar) data
    where case p_kind
        when 'integer' then jsonb_typeof(value)='number' and scalar ~ '^[0-9]{1,9}$'
        when 'boolean' then jsonb_typeof(value)='boolean'
        when 'uuid' then jsonb_typeof(value)='string' and scalar ~ '^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$'
        when 'color' then jsonb_typeof(value)='string' and scalar ~ '^#[0-9a-fA-F]{6}$'
        when 'timestamp' then jsonb_typeof(value)='string'
            and scalar ~ '^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}([.][0-9]{1,6})?([+-][0-9]{2}:[0-9]{2}|Z)$'
        else false end
$$;

create function pilot_private.audit_ids(p_value jsonb)
returns jsonb language sql immutable set search_path='' as $$
    select case when jsonb_typeof(p_value)='array' then
        (select coalesce(jsonb_agg(e.value order by e.position),'[]')
         from jsonb_array_elements(p_value) with ordinality e(value,position)
         where jsonb_typeof(e.value)='string' and (e.value #>> '{}') ~ '^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$')
    end
$$;

create function pilot_private.audit_values(p_data jsonb,p_type text)
returns jsonb language plpgsql immutable set search_path='' as $$
declare result jsonb;
begin
    if jsonb_typeof(p_data) is distinct from 'object' then return null; end if;
    case p_type
        when 'draft' then
            result:=pilot_private.audit_fields(p_data,array['revision'],'integer')||jsonb_strip_nulls(jsonb_build_object(
                'kind',case when p_data->>'kind' in ('instruction','pdf','image') then p_data->>'kind' end,
                'status',case when p_data->>'status' in ('draft','in_review','approved','published') then p_data->>'status' end));
        when 'academic' then
            result:=pilot_private.audit_fields(p_data,array['revision'],'integer')
                ||pilot_private.audit_fields(p_data,array['parent_id'],'uuid')||jsonb_strip_nulls(jsonb_build_object(
                'kind',case when p_data->>'kind' in ('faculty','programme','intake') then p_data->>'kind' end,
                'status',case when p_data->>'status' in ('active','inactive','archived') then p_data->>'status' end));
        when 'registration' then
            result:=pilot_private.audit_fields(p_data,array['individual','bulk','domain','automatic'],'boolean')
                ||jsonb_strip_nulls(jsonb_build_object('domain_count',case when jsonb_typeof(p_data->'domains')='array'
                    then jsonb_array_length(p_data->'domains') end));
        when 'limits' then
            result:=pilot_private.audit_fields(p_data,array['questions_day','questions_week','questions_month',
                'conversations_day','conversations_week','conversations_month'],'integer');
        when 'brand' then
            result:=pilot_private.audit_fields(p_data,array['has_logo'],'boolean')||jsonb_strip_nulls(jsonb_build_object(
                'light',nullif(pilot_private.audit_fields(p_data->'light',array['primary','secondary'],'color'),'{}'),
                'dark',nullif(pilot_private.audit_fields(p_data->'dark',array['primary','secondary'],'color'),'{}'),
                'logo_type',case when p_data#>>'{logo,mime}' in ('image/png','image/jpeg') then p_data#>>'{logo,mime}' end));
        else return null;
    end case;
    return nullif(result,'{}');
end $$;

create function pilot_private.audit_details(p_action text,p_data jsonb)
returns jsonb language plpgsql immutable set search_path='' as $$
declare projected jsonb:='{}'; kind text; reason text;
begin
    if p_action in ('knowledge_draft_created','knowledge_draft_modified','knowledge_draft_deleted','missing_knowledge_draft_created') then
        kind:='draft';
        if p_action in ('knowledge_draft_created','knowledge_draft_modified') then
            projected:=pilot_private.audit_fields(p_data,array['title_changed','body_changed','file_supplied'],'boolean');
        elsif p_action='missing_knowledge_draft_created' then
            reason:=case p_data->>'reason_code' when 'missing_knowledge' then 'No eligible knowledge'
                when 'insufficient_evidence' then 'Insufficient evidence' end;
        end if;
    elsif p_action in ('return','approve','submit','withdraw','clone','download','conflict_override','conflict_resolution') then
        if jsonb_typeof(p_data->'reason')='string' and btrim(p_data->>'reason')<>'' then
            reason:='Reason recorded';
        end if;
        if p_action='download' then
            projected:=jsonb_strip_nulls(jsonb_build_object('after',nullif(
                pilot_private.audit_fields(p_data,array['allow_download'],'boolean'),'{}')));
        end if;
    elsif p_action in ('publish','replace','publish_scheduled','replace_scheduled','announcement_published','announcement_scheduled') then
        projected:=pilot_private.audit_fields(p_data,array['effective_at','expires_at'],'timestamp');
        if p_action in ('announcement_published','announcement_scheduled') then
            projected:=projected||pilot_private.audit_fields(p_data,array['replaces_version'],'integer')
                ||pilot_private.audit_fields(p_data,array['notify_students_again'],'boolean')
                ||jsonb_strip_nulls(jsonb_build_object('audience',pilot_private.audit_ids(p_data->'targets')));
        end if;
    elsif p_action in ('academic_create','academic_edit','academic_lifecycle','academic_suggestion_edit') then
        kind:='academic';
        if p_action='academic_suggestion_edit' then
            projected:=pilot_private.audit_fields(p_data,array['suggestion_id'],'uuid');
        end if;
    elsif p_action in ('academic_suggestion_approve','academic_suggestion_reject') then
        projected:=pilot_private.audit_fields(p_data,array['suggestion_id','entity_id'],'uuid')
            ||pilot_private.audit_fields(p_data,array['page'],'integer');
    elsif p_action='academic_context_confirmed' then
        projected:=jsonb_strip_nulls(jsonb_build_object(
            'before',nullif(pilot_private.audit_fields(p_data->'before',array['primary_programme','primary_intake'],'uuid'),'{}'),
            'after',nullif(pilot_private.audit_fields(p_data,array['primary','intake'],'uuid'),'{}')));
    elsif p_action in ('academic_scope_confirmed','announcement_audience_changed') then
        projected:=jsonb_strip_nulls(jsonb_build_object(
            'before',pilot_private.audit_ids(p_data->case p_action when 'academic_scope_confirmed' then 'before' else 'previous_targets' end),
            'after',pilot_private.audit_ids(p_data->'targets')));
    elsif p_action='announcement_draft_saved' then
        projected:=pilot_private.audit_fields(p_data,array['revision','from_version'],'integer');
    elsif p_action='student_invitation_batch_imported' then
        projected:=pilot_private.audit_fields(p_data,array['total_rows','successful_invitations','skipped_duplicates','rejected_rows'],'integer');
    elsif p_action='student_invitation_issued' and p_data->>'method' in ('individual','bulk') then
        projected:=jsonb_build_object('method',p_data->>'method');
    elsif p_action in ('student_membership_active','student_membership_suspended','student_membership_revoked') then
        projected:=jsonb_strip_nulls(jsonb_build_object('before',case when p_data->>'previous' in
            ('active','suspended','revoked','pending') then p_data->>'previous' end,
            'after',substring(p_action from 20)));
    elsif p_action='student_registration_policy_changed' then
        kind:='registration';
    elsif p_action='student_usage_limits_changed' then
        kind:='limits';
    elsif p_action in ('branding_save','branding_publish','branding_discard','branding_restore') then
        kind:='brand';
        projected:=pilot_private.audit_fields(p_data,array['revision'],'integer')
            ||jsonb_build_object('display_name_changed',p_data#>'{before,display_name}' is distinct from p_data#>'{after,display_name}');
    end if;
    return projected||jsonb_strip_nulls(jsonb_build_object('reason',reason,
        'before',pilot_private.audit_values(p_data->'before',kind),'after',pilot_private.audit_values(p_data->'after',kind)));
end $$;

create view pilot_private.audit_records as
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
from public.pilot_event_audit e;

create function pilot_private.audit_projection(p_record pilot_private.audit_records,p_detail boolean)
returns jsonb language sql stable set search_path='' as $$
    select jsonb_build_object('id',(case p_record.source_rank when 1 then 'event-' else 'knowledge-' end)||p_record.id,
        'original_id',p_record.id::text,'source',case p_record.source_rank when 1 then 'pilot_event_audit' else 'knowledge_audit' end,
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
        ||case when p_detail then jsonb_build_object('details',
            pilot_private.audit_details(case when a.code is not null then a.code else
                case p_record.action when 'publish_timing_unavailable' then 'publish'
                when 'replace_timing_unavailable' then 'replace' end end,p_record.detail))
            else '{}'::jsonb end
    from (select 1) base left join pilot_private.audit_actions a on a.code=p_record.action
$$;

create function public.pilot_audit_list(p_university uuid,p_filters jsonb,p_limit integer,p_cursor jsonb)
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
            or (cursor_time is not null and isfinite(cursor_time) and cursor_rank in (1,2) and cursor_id>0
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
                (case when r.source_rank=1 then 'event-' else 'knowledge-' end)||r.id)),search_term)>0)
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

create function public.pilot_audit_record(p_university uuid,p_source text,p_id bigint)
returns jsonb language plpgsql stable security definer set search_path='' set timezone='UTC' as $$
declare record pilot_private.audit_records;
begin
    if not pilot_private.knowledge_allowed(p_university,'audit_read') then
        return jsonb_build_object('error','forbidden');
    end if;
    select r.* into record from pilot_private.audit_records r where r.university_id=p_university and r.id=p_id
        and r.source_rank=case p_source when 'event' then 1 when 'knowledge' then 2 end;
    if not found then return jsonb_build_object('error','audit_unavailable'); end if;
    return pilot_private.audit_projection(record,true);
end $$;

create function public.pilot_audit_access(p_university uuid)
returns jsonb language sql stable security definer set search_path='' as $$
    select jsonb_build_object('allowed',pilot_private.knowledge_allowed(p_university,'audit_read'))
$$;

revoke all on pilot_private.audit_actions,pilot_private.audit_records from public,anon,authenticated,service_role;
revoke all on function pilot_private.audit_capture_actor(),pilot_private.audit_missing_knowledge(),
    pilot_private.audit_invite_batch(),pilot_private.audit_fields(jsonb,text[],text),pilot_private.audit_ids(jsonb),
    pilot_private.audit_values(jsonb,text),pilot_private.audit_details(text,jsonb),
    pilot_private.audit_projection(pilot_private.audit_records,boolean),
    public.pilot_knowledge_save(uuid,uuid,integer,text,text,text,jsonb,text),public.pilot_knowledge_delete(uuid,uuid,integer),
    public.pilot_audit_access(uuid),public.pilot_audit_list(uuid,jsonb,integer,jsonb),public.pilot_audit_record(uuid,text,bigint)
    from public,anon,authenticated,service_role;
grant execute on function public.pilot_knowledge_save(uuid,uuid,integer,text,text,text,jsonb,text),
    public.pilot_knowledge_delete(uuid,uuid,integer),public.pilot_audit_access(uuid),public.pilot_audit_list(uuid,jsonb,integer,jsonb),
    public.pilot_audit_record(uuid,text,bigint) to authenticated;

commit;
