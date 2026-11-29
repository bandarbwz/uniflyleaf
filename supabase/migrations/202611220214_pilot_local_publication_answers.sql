begin;

-- Settle one source-bound local answer through the same reservation,
-- student quota, ownership, and citation checks as the provider path.
-- The caller cannot pass a free-form answer or forge a citation.
create function public.pilot_usage_finish_local_publication(
    p_university uuid,p_worker text,p_id uuid,p_conversation uuid,p_expected integer,
    p_question text,p_language text,p_source uuid,p_field text
) returns jsonb language plpgsql security definer set search_path='' as $$
declare
    control pilot_private.inference_control:=pilot_private.usage_control(p_worker);
    hold pilot_private.inference_requests;
    local_sources uuid[]:=array[p_source];
    publication record;
    entry text[];
    address text;
    phone text;
    domain_name text;
    answer text;
    response jsonb;
    refs jsonb;
    answer_kind text;
begin
    perform pilot_private.usage_expire(clock_timestamp());
    select * into hold from pilot_private.inference_requests r
    where r.id=p_id and r.owner_id=auth.uid() and r.university_id=p_university for update;
    if not control.enabled or hold.failure='inference_disabled' then
        return jsonb_build_object('error','inference_disabled');
    end if;
    if hold.id is null or hold.state<>'active' or hold.expires_at<=clock_timestamp() then
        return jsonb_build_object('error','reservation_expired');
    end if;
    if pilot_private.active_role(p_university) is distinct from 'student'
        or not pilot_private.lock_chat_membership(p_university) then
        return jsonb_build_object('error','forbidden');
    end if;
    if p_conversation is null or hold.target_conversation is distinct from p_conversation
        or p_source is null or p_field is null or p_field not in ('excerpt','email','phone','contact')
        or p_language is null or p_language not in ('en','ar','ms','zh') or exists (
            select from pilot_private.inference_dispatches where reservation_id=p_id
        ) then
        return jsonb_build_object('error','invalid_input');
    end if;
    if not pilot_private.commercial_hold_current(hold,clock_timestamp()) then
        return jsonb_build_object('error','subscription_changed');
    end if;
    if not pilot_private.lock_chat_sources(p_university,local_sources) then
        return jsonb_build_object('error','source_changed');
    end if;
    select c.document_id,c.version,c.pdf_page,k.manifest::jsonb->>'title' title,
           k.manifest::jsonb->>'kind' kind,unit.entry->>'text' wording
    into publication from public.pilot_source_chunks c
    join pilot_private.knowledge_versions k using(university_id,document_id,version)
    cross join lateral jsonb_array_elements(k.manifest::jsonb->'chunks') unit(entry)
    where c.university_id=p_university and c.id=p_source and unit.entry->>'id'=c.id::text
      and pilot_private.academic_source_allowed(c.university_id,c.document_id,c.version)
      and pilot_private.knowledge_version_current(c.university_id,c.document_id,c.version,clock_timestamp());
    if not found then return jsonb_build_object('error','source_changed'); end if;

    if p_field='excerpt' then
        if publication.kind is distinct from 'image' or length(publication.wording) not between 30 and 1350
            or publication.wording ~* '(@|[0-9][0-9 ()+-]{6,21}[0-9]|(head[s]? of programme[s]?|official contact[s]?|faculty directory))' then
            return jsonb_build_object('error','invalid_input');
        end if;
        answer:=(case p_language when 'ar' then 'النص المنشور في الصورة:'
            when 'ms' then 'Teks dalam notis yang diterbitkan:'
            when 'zh' then '已发布图片中的原文：' else 'The published notice says:' end) || E'\n\n' || publication.wording;
        answer_kind:='published_image';
    else
        if publication.kind not in ('image','pdf','instruction') or publication.title !~*
            '(head[s]? of programme[s]?|official contact[s]?|(faculty|university|campus|student services) directory)' then
            return jsonb_build_object('error','invalid_input');
        end if;
        entry:=regexp_match(publication.wording,
            '^(Head of Programme|Official Contact): ([^|[:cntrl:]]{2,80}) [|] Programme: ([^|[:cntrl:]]{2,180}) [|] Email: ([a-z0-9._%+-]{1,64}@[a-z0-9.-]{3,180}|-) [|] Phone: ([+]?[0-9][0-9 ()-]{6,21}[0-9]|-)$','i');
        if entry is null then return jsonb_build_object('error','invalid_input'); end if;
        address:=case when entry[4]<>'-' then entry[4] end;
        phone:=case when entry[5]<>'-' then entry[5] end;
        if address is not null then
            domain_name:=split_part(lower(address),'@',2);
            -- Campus verification is independent of enabling student self signup.
            if not exists(select from pilot_private.student_verified_domains d
                  where d.university_id=p_university and d.domain=domain_name)
               and not (domain_name='city.edu.my' and exists(
                   select from public.pilot_universities u where u.id=p_university
                   and lower(u.display_name) in ('city university malaysia','city university'))) then
                address:=null;
            end if;
        end if;
        if p_field='email' then phone:=null;
        elsif p_field='phone' then address:=null; end if;
        if address is null and phone is null then return jsonb_build_object('error','local_guidance_unavailable'); end if;
        answer:=(case p_language when 'ar' then 'بيانات التواصل المنشورة لـ '
            when 'ms' then 'Maklumat hubungan rasmi untuk '
            when 'zh' then '大学公布的联系方式：' else 'The university lists this contact for ' end) || btrim(entry[2]) || ':'
            || case when address is null then '' else E'\n' ||
                (case p_language when 'ar' then 'البريد الجامعي: ' when 'ms' then 'E-mel: '
                    when 'zh' then '电子邮件：' else 'University email: ' end) || address end
            || case when phone is null then '' else E'\n' ||
                (case p_language when 'ar' then 'رقم التواصل: ' when 'ms' then 'Telefon: '
                    when 'zh' then '联系电话：' else 'Published phone: ' end) || phone end;
        answer_kind:='published_contact';
    end if;
    if clock_timestamp()>=hold.expires_at then return jsonb_build_object('error','reservation_expired'); end if;
    response:=pilot_private.pilot_append_turn(p_university,p_conversation,p_expected,p_question,
        p_language,'answered',local_sources,local_sources);
    if response?'error' then return response; end if;
    refs:=public.pilot_knowledge_archive(p_university,p_conversation,array[(response->>'revision')::integer],p_source,false)->'references';
    if jsonb_typeof(refs) is distinct from 'array' or jsonb_array_length(refs)<>1
        or refs->0->'historical' is distinct from 'false'::jsonb or refs->0->>'id' is distinct from p_source::text
        or refs->0->>'document_id' is distinct from publication.document_id::text
        or refs->0->>'version' is distinct from publication.version::text
        or refs->0->>'page' is distinct from publication.pdf_page::text then
        raise sqlstate 'UFD01' using message='Current source changed during settlement';
    end if;

    answer:=answer || ' [1]';
    insert into pilot_private.final_answers(university_id,owner_id,conversation_id,turn,text)
        values(p_university,auth.uid(),p_conversation,(response->>'revision')::integer,answer);
    -- Student message limits still apply. Release the unused model credit.
    update pilot_private.inference_requests set state='completed',answer_credit=false,
        result_conversation=p_conversation,result_turn=(response->>'revision')::integer,
        result_review=answer_kind,evidence=local_sources
    where id=p_id;
    return response||jsonb_build_object('references',refs,'answer',answer,'review',answer_kind);
exception when sqlstate 'UFD01' then return jsonb_build_object('error','source_changed');
    when sqlstate 'UFC01' then return jsonb_build_object('error','subscription_changed');
end $$;
revoke all on function public.pilot_usage_finish_local_publication(uuid,text,uuid,uuid,integer,text,text,uuid,text)
    from public,anon,authenticated,service_role;
grant execute on function public.pilot_usage_finish_local_publication(uuid,text,uuid,uuid,integer,text,text,uuid,text)
    to authenticated;

-- Both permissions are checked in one transaction when enabling viewing
-- during publication. Unchecked publications keep the existing setting.
create function public.pilot_knowledge_publish_with_original(
    p_university uuid,p_id uuid,p_revision integer,p_effective timestamptz,p_expires timestamptz,
    p_snapshot text,p_manifest text,p_conflicts jsonb,p_override text,p_worker text
) returns jsonb language plpgsql security definer set search_path='' as $$
declare result jsonb; changed jsonb;
begin
    if not pilot_private.knowledge_allowed(p_university,'knowledge_download') then
        return jsonb_build_object('error','forbidden');
    end if;
    if not exists(select from pilot_private.knowledge_draft_files f where (f.university_id,f.draft_id)=(p_university,p_id)
       and f.mime in ('application/pdf','image/png','image/jpeg') and f.original is not null) then
        return jsonb_build_object('error','invalid_input');
    end if;
    result:=public.pilot_knowledge_publish(p_university,p_id,p_revision,p_effective,p_expires,p_snapshot,
                                         p_manifest,p_conflicts,p_override,p_worker);
    if result?'error' then return result; end if;
    changed:=public.pilot_knowledge_version_action(p_university,(result->>'id')::uuid,
        (result->>'version')::integer,'download',true,null);
    if changed?'error' then
        raise sqlstate 'UFD02' using message='Original viewing permission changed during publication';
    end if;
    return result;
exception when sqlstate 'UFD02' then return jsonb_build_object('error','knowledge_changed');
end $$;
revoke all on function public.pilot_knowledge_publish_with_original(
    uuid,uuid,integer,timestamptz,timestamptz,text,text,jsonb,text,text) from public,anon,authenticated,service_role;
grant execute on function public.pilot_knowledge_publish_with_original(
    uuid,uuid,integer,timestamptz,timestamptz,text,text,jsonb,text,text) to authenticated;

commit;
