"""Local-only pilot chat, tenant-owned history, and authorized source responses."""

from contextlib import nullcontext
from datetime import date
from http import HTTPStatus
from time import perf_counter
import json
import os
import re
from urllib.parse import parse_qsl, urlsplit

from university_api.deployment_environment import hosted_pilot_request_allowed
from university_api.gemini_review import (
    DisclosureWithheld, ProviderFailure, approved_live_input, bounded_integer, configured_providers, evidence_payload,
    fit_answer_review, prepare_answer_evidence, review_requirement, verified_ids,
)
from university_api.pilot_access import PilotAccess, PilotError, UNIVERSITIES_PATH, uuid_value
from university_api.private_chats import AccountError
from university_api.pilot_platform import handle_platform, route_matches as platform_route
from university_api.pilot_usage import ERRORS, PilotUsage, UsageError, fingerprint, request_key, usage_rpc
from university_api.pilot_publications import (
    ANNOUNCEMENT_ROUTES, EVENT_ROUTES, announcement_rpc, event_topics, events, handle_announcements,
    handle_publication, send_poster,
)
from university_api.pilot_knowledge import KNOWLEDGE_ROUTES, handle_knowledge, send_file
from university_api.pilot_knowledge_review import compare
from university_api.pilot_intent import academic_intent, nonacademic, original_language, social_turn
from university_api.pilot_conversation import guidance_reply, social_reply, strip_social_opening
from university_api.pilot_question_intent import (
    contextual_academic_query, is_conversational_followup, resolve_verified_followup, review_aspects,
)
from university_api.pilot_exact_evidence import exact_policy_packet
from university_api.pilot_answer_contract import inspect_answer_draft, reviewed_answer
from university_api.pilot_policy_evidence import requirements_evidence
from university_api.pilot_evidence_recovery import complete_passage_context, recover_published_passages
from university_api.pilot_source_vectors import HostedPublishedVectors
from university_api.pilot_local_publication import directory_request, image_excerpt, resolve_directory
from university_api.pilot_grounding import inspect_generated_claims, inspect_grounded_verdicts
from university_api.stage_timing import PILOT_PUBLIC_TIMING_NAMES, capture, stage
from university_api.pilot_academic import (
    ACADEMIC_ROUTES, AMBIGUOUS_PROGRAMME, AUDIENCE_MESSAGES, audience_policy_topics, clarification_reply,
    handle_academic, needs_programme_context,
)
from university_api.pilot_onboarding import handle_onboarding, route_matches as onboarding_route
from university_api.pilot_audit import AUDIT_ROUTES, handle_audit
from university_api.pilot_branding import BRANDING_ROUTES, handle_branding
from university_api.pilot_settings import (
    ADMIN_INVITATION_ACCEPT, SETTINGS_ROUTES, accept_admin_invitation, handle_settings,
)
from university_api.pilot_students import REGISTRATION, STUDENT_ROUTES, handle_registration, handle_students
from university_api.tenant_corpus import (
    LANGUAGES, build_tenant_index, language_for, requested_topics, revision_key, scoped_chunks, search_terms, select_evidence,
    visible_bundle,
)

KNOWLEDGE_REFERENCE = re.compile(r"conversations/([^/]+)/turns/([1-9][0-9]{0,8})/citations/([^/]+)(/pdf|/poster|/image)?")
PILOT_ROUTE = re.compile(
    UNIVERSITIES_PATH + r"/([^/]+)/(chat|conversations(?:/[^/]+(?:/(?:feedback|delete))?)?|"
    r"sources/[^/]+|documents/[^/]+/[^/]+/pdf|saved-references(?:/[^/]+)?|"
    r"usage|chat-readiness|admin/(?:overview|usage|usage-limit-request|ai-disclosure|questions-analytics(?:/drafts)?)|"
    + EVENT_ROUTES.pattern + "|" + ANNOUNCEMENT_ROUTES.pattern + "|" + KNOWLEDGE_ROUTES.pattern + "|" + ACADEMIC_ROUTES.pattern
    + "|" + SETTINGS_ROUTES.pattern + "|" + ADMIN_INVITATION_ACCEPT + "|" + STUDENT_ROUTES.pattern + "|" + BRANDING_ROUTES.pattern + "|" + AUDIT_ROUTES.pattern + r"|conversations/[^/]+/turns/[1-9][0-9]{0,8}/citations/[^/]+(?:/pdf|/poster|/image)?)"
)
OPERATOR_USAGE = "/api/pilot/operator/usage"
CONTEXT_RESUME = "Continue after updating my academic profile"
FOLLOWUP_PROMPT = (
    "Which policy or service do you mean? Tell me its name and I’ll check the current guidance.",
    "أي سياسة أو خدمة تقصد؟ اكتب اسمها وأراجع لك الإرشادات المنشورة.",
    "Dasar atau perkhidmatan yang mana? Beritahu namanya dan saya akan semak panduan terkini.",
    "你指的是哪项政策或服务？告诉我名称，我会查找现有指引。",
)
CONTACT_PROMPT = (
    "What’s your Head of Programme’s name, or which programme are you in? I can check the university’s published directory.",
    "وش اسم رئيس البرنامج أو اسم تخصصك؟ أقدر أشيّك لك في دليل التواصل المنشور من الجامعة.",
    "Siapakah Ketua Program anda, atau apakah nama program anda? Saya boleh semak direktori universiti.",
    "你的专业负责人叫什么，或者你的专业是什么？我可以查学校公布的联系方式。",
)
CONTACT_NOT_FOUND = (
    "I couldn’t find a unique published match for that contact detail. Check the full name or programme, or ask your faculty office.",
    "ما لقيت تطابقًا واضحًا للبيانات المطلوبة. تأكد من الاسم الكامل أو اسم التخصص، أو اسأل مكتب الكلية.",
    "Tiada padanan rasmi yang jelas. Semak nama penuh atau program, atau hubungi pejabat fakulti.",
    "我没有找到唯一匹配的学校联系方式。请核对全名或专业，或联系学院办公室。",
)
MESSAGES = {
    "nonacademic": ("I can help with questions about your university. What would you like to know?",
        "أنا هنا لمساعدتك في أسئلة الجامعة. كيف أقدر أساعدك؟",
        "Saya boleh membantu dengan soalan mengenai universiti anda.", "我可以帮助解答与学校有关的问题。"),
    "academic_context_required": ("Confirm your programme or intake before I can answer this academic question.",
        "أكّد برنامجك أو دفعتك قبل أن أجيب عن هذا السؤال الأكاديمي.",
        "Sahkan program atau ambilan anda sebelum saya menjawab soalan akademik ini.",
        "请先确认你的专业或入学批次，我才能回答这个学术问题。"),
    "missing_evidence": ("I couldn’t find that in the available university sources. If you know the policy or service name, tell me and I’ll check it. You can also ask Student Services for the current guidance.",
                         "ما لقيت هذه المعلومة في المصادر المتاحة. إذا تعرف اسم السياسة أو الخدمة، اذكره وأبحث عنه. وتقدر تسأل شؤون الطلاب عن الإجراء الحالي.",
                         "Saya tidak menemui maklumat itu dalam sumber universiti. Beritahu nama dasar atau perkhidmatan, atau tanya Hal Ehwal Pelajar untuk panduan terkini.",
                         "我没有在现有大学资料中找到这项信息。请告诉我政策或服务名称，或联系学生事务处了解现行指引。"),
    "source_conflict": ("The available handbook sources disagree. Confirm the rule with the university.",
                        "تتعارض المصادر المتاحة. تحقّق من القاعدة مع الجامعة.",
                        "Sumber panduan bercanggah. Sahkan peraturan dengan universiti.", "现有手册资料相互矛盾，请向学校确认。"),
    "unverified": ("I found related material, but it doesn’t verify the answer. If you know the policy title or have an official notice, share its title so I can check it. Otherwise, Student Services can confirm the current rule.",
                   "لقيت مواد ذات صلة، لكنها ما تؤكّد الجواب. إذا عندك اسم السياسة أو عنوان إعلان رسمي، اذكره عشان أراجعه. وتقدر تتأكد من شؤون الطلاب.",
                   "Saya menemui bahan berkaitan, tetapi jawapannya belum dapat disahkan. Beritahu tajuk dasar atau hubungi Hal Ehwal Pelajar.",
                   "找到了相关资料，但不足以核实答案。请提供政策或正式通知的标题，或联系学生事务处确认。"),
}


def error(code, status, message):
    return PilotError(status, code, message)


def not_found():
    return error("not_found", 404, "Pilot resource unavailable.")


def is_local_configuration(handler):
    try:
        url = urlsplit(os.getenv("SUPABASE_URL", ""))
        return bool(handler.server.server_address[0] in {"127.0.0.1", "::1"}
                    and url.scheme in {"http", "https"} and url.hostname in {"127.0.0.1", "::1"}
                    and url.port and not (url.username or url.password or url.path.strip("/") or url.query or url.fragment))
    except ValueError:
        return False


class PilotChatStore(PilotAccess):
    def __init__(self, authorization, university):
        super().__init__(authorization)
        self.university = uuid_value(university)
        membership = self.require_membership(self.university)
        self.membership_role = membership["role"]
        self.university_display_name = membership.get("display_name")
        self.hosted_snapshot_enabled = False

    def rows(self, table, fields, **filters):
        result = self.store.request("GET", "/rest/v1/pilot_" + table, params={
            "select": fields, "university_id": "eq." + self.university, **filters,
        })
        if not isinstance(result, list):
            raise error("unavailable", 503, "Pilot storage is unavailable.")
        return result

    def owner_publications_only(self):
        # Missing/unknown provenance is never a reason to expose the old corpus.
        return self.rpc("pilot_academic_context", self.university).get("knowledge_origin") != "legacy_preview"

    def versions(self):
        return self._versions(self.owner_publications_only())

    def _versions(self, owner_only):
        rows = self.rows("source_versions", "university_id,document_id,version,bundle_sha256,effective_at", order="document_id,version")
        return [row for row in rows if row.get("effective_at")] if owner_only else rows

    def managed_material(self, versions):
        if not any(row.get("effective_at") for row in versions):
            return {}
        with stage("source_material"):
            entries = self.rpc("pilot_knowledge_material", self.university)["versions"]
            return {(row["id"], row["version"]): (
                (row.get("original_digest"), row["manifest"], row.get("projected_digest"))
                if "projected_digest" in row or "original_digest" in row else row["manifest"])
                for row in entries}

    def visible_chunks(self, versions, registrations):
        owner_only = self.owner_publications_only()
        return scoped_chunks(self.university, versions, registrations,
                             () if owner_only else events(self), self.managed_material(versions),
                             owner_publications_only=owner_only)

    def registrations(self):
        owner_only = self.owner_publications_only()
        return self._registrations(self._versions(True) if owner_only else (), owner_only)

    def _registrations(self, versions, owner_only):
        if not owner_only:
            rows = self.rows("source_chunks", "id,university_id,document_id,version,pdf_page", order="id")
            return {row["id"]: row for row in rows}

        rows = self.rpc("pilot_current_chunk_registry", self.university).get("chunks") if versions else []
        return self._validate_registrations(versions, rows)

    def hosted_publications(self):
        """Read scope and current source registry together for the same student."""
        if self.membership_role != "student":
            raise error("forbidden", 403, "Student access is required.")
        snapshot = self.rpc("pilot_hosted_source_snapshot", self.university)
        versions, guard = snapshot.get("versions"), snapshot.get("guard")
        if not isinstance(versions, list) or not isinstance(guard, str) or not re.fullmatch("[a-f0-9]{64}", guard):
            raise error("unavailable", 503, "Pilot storage is unavailable.")
        registrations = self._validate_registrations(versions, snapshot.get("chunks"))
        return versions, registrations, guard

    def _validate_registrations(self, versions, rows):
        if any(not isinstance(v, dict) or v.get("university_id") != self.university
               or not isinstance(v.get("document_id"), str)
               or type(v.get("version")) is not int or v["version"] < 1 for v in versions):
            raise error("unavailable", 503, "Pilot storage is unavailable.")
        managed = {(v["document_id"], v["version"]) for v in versions if v.get("effective_at")}
        if not isinstance(rows, list) or not managed and rows:
            raise error("unavailable", 503, "Pilot storage is unavailable.")

        # Keep only registrations in this exact caller snapshot. A version
        # can change between two requests; authorize_current rechecks before
        # inference or returning content. The managed path never falls back.
        result, seen = {}, set()
        for row in rows:
            if (not isinstance(row, dict)
                    or row.keys() != {"id", "university_id", "document_id", "version", "pdf_page"}
                    or row["university_id"] != self.university
                    or type(row["version"]) is not int or row["version"] < 1
                    or type(row["pdf_page"]) is not int or row["pdf_page"] < 1):
                raise error("unavailable", 503, "Pilot storage is unavailable.")
            try:
                if uuid_value(row["id"]) != row["id"] or uuid_value(row["document_id"]) != row["document_id"]:
                    raise ValueError()
            except (PilotError, ValueError):
                raise error("unavailable", 503, "Pilot storage is unavailable.") from None
            if row["id"] in seen:
                raise error("unavailable", 503, "Pilot storage is unavailable.")
            seen.add(row["id"])
            if (row["document_id"], row["version"]) in managed:
                result[row["id"]] = row
        return result

    def authorize_current(self, versions, registrations=None, *, status=409):
        with stage("authorization"):
            if getattr(self, "hosted_snapshot_enabled", False):
                current_versions, current_registry, _ = self.hosted_publications()
                changed = (revision_key(self.university, current_versions) != revision_key(self.university, versions)
                           or registrations is not None and current_registry != registrations)
            else:
                self.require_membership(self.university)
                owner_only = self.owner_publications_only()
                current_versions = self._versions(owner_only)
                changed = revision_key(self.university, current_versions) != revision_key(self.university, versions)
                if registrations is not None and not changed:
                    changed = self._registrations(current_versions, owner_only) != registrations
        if changed:
            if status == 404:
                raise not_found()
            raise error("source_changed", 409, "Handbook sources changed. Please try again.")

    def conversations(self, conversation=None):
        filters = {"id": "eq." + conversation} if conversation else {"limit": "50"}
        return self.rows("conversations", "id,revision,created_at,updated_at",
                         order="updated_at.desc,id.asc", **filters)

    def titled_conversations(self):
        records = self.conversations()
        if not records:
            return records
        # The same authenticated RLS reader filters both queries by tenant
        # and owner. One bounded request covers all visible first turns.
        ids = ",".join(uuid_value(record["id"]) for record in records)
        first = self.rows("turns", "conversation_id,question",
                          conversation_id=f"in.({ids})", turn="eq.1", limit="50")
        questions = {row["conversation_id"]: row["question"] for row in first}
        return [{**record, "opening_question": questions.get(record["id"])}
                for record in records]

    def conversation(self, conversation):
        rows = self.conversations(conversation)
        if len(rows) != 1:
            raise not_found()
        return rows[0]

    def turns(self, conversation, *, limit, before=None):
        filters = {"turn": "lt." + str(before)} if before else {}
        return self.rows("turns", "turn,question,language,status,citation_count,clarification_reason,clarification_origin_turn", conversation_id="eq." + conversation,
                         order="turn.desc", limit=str(limit), **filters)

    def write(self, name, **fields):
        try:
            result = self.store.request("POST", "/rest/v1/rpc/pilot_" + name,
                                        json={"p_university": self.university, **fields})
        except AccountError as exc:
            if exc.status == 409:
                raise error("conversation_changed", 409, "Pilot state changed. Please try again.") from None
            raise
        if not isinstance(result, dict) or not result:
            raise error("unavailable", 503, "Pilot storage is unavailable.")
        code = result.get("error")
        if code == "forbidden":
            raise error("forbidden", 403, "University access is unavailable.")
        if code == "not_found":
            raise not_found()
        if code == "source_changed":
            raise error("source_changed", 409, "Handbook sources changed. Please try again.")
        if code == "conversation_changed":
            raise error("conversation_changed", 409, "Conversation changed. Refresh before sending another question.")
        if code:
            raise error("invalid_input", 400, "Invalid pilot request.")
        return result


def present_source_passages(items, language):
    """Structure verified source excerpts without substituting unverified prose."""
    lines = []
    for text, managed in items:
        keep = (re.split(r"(?<=[.!?؟])\s+(?=[A-Z\u0600-\u06ff])", text)
                if managed and len(text) >= 280 else [text])
        lines.extend(keep)
    quoted = "\n".join(lines)
    if language == "ar" and any(managed and original_language(text) != "ar" for text, managed in items):
        return "هذه المقتطفات من المصادر المعتمدة. أبقيت النص بلغته الأصلية حتى لا يتغيّر معنى السياسة:\n" + quoted
    return quoted


def answer_text(sources, language):
    return present_source_passages(
        [(chunk.wording(language), chunk.kind.startswith("managed_")) for chunk in sources], language)


def policy_answer(status, language, sources=(), *, ignored=False):
    text = (answer_text(sources, language) if status == "answered"
            else MESSAGES["nonacademic" if ignored else status][LANGUAGES.index(language)])
    return {"status": status, "language": language, "text": text,
            "sources": [chunk.citation() for chunk in sources]}


def contains_conflict(evidence):
    seen = {}
    for chunk in evidence:
        key = (chunk.topic, chunk.clause)
        text = chunk.wording("en")
        if seen.setdefault(key, text) != text:
            return True
    if any(chunk.kind.startswith("managed_") for chunk in evidence):
        texts = [(chunk, chunk.wording("en"), search_terms(chunk.wording("en"))) for chunk in evidence]
        for i, (chunk, left, terms) in enumerate(texts):
            for other, right, other_terms in texts[:i]:
                if chunk.document_id != other.document_id and (
                    chunk.kind.startswith("managed_") or other.kind.startswith("managed_")
                ) and compare(left, right, terms, other_terms) in {"different_amount_or_date", "different_requirement"}:
                    return True
    return False


def archived_citation(store, conversation, row):
    route = (f"{UNIVERSITIES_PATH}/{store.university}/conversations/{conversation}"
             f"/turns/{row['turn']}/citations/{row['id']}")
    return {
        "id": row["id"], "university_id": store.university, "document_id": row["document_id"],
        "version": row["version"], "title": row["title"], "quote": row["text"],
        "kind": "announcement" if row["kind"] == "announcement" else "knowledge",
        "pdf_page": row["page"] if row["kind"] == "pdf" else None,
        "historical": row["historical"], "source_url": route,
        **({"pdf_url": route + "/pdf"} if row["kind"] == "pdf" and row["allow_download"] else {}),
        **({"poster_url": route + "/poster"} if row.get("has_poster") else {}),
        **({"image_url": route + "/image"} if row["kind"] == "image" and row["allow_download"] else {}),
    }


def knowledge_archive(store, conversation, turns, source=None, original=False):
    return store.rpc("pilot_knowledge_archive", store.university, p_conversation=conversation,
                     p_turns=turns, p_source=source, p_original=original)


def attach_academic_context(answer, language, context, reason=None):
    # Historical turns keep the question they asked, even after a profile update.
    reason = reason or ("programme_ambiguous" if context.get("state") == "ambiguous" else "programme")
    answer["academic_context"] = {**context, "clarification_reason": reason}
    if reason in AUDIENCE_MESSAGES:
        messages = AUDIENCE_MESSAGES[reason]
        answer["text"] = messages.get(language, messages["en"])
    elif reason == "programme_ambiguous":
        answer["text"] = AMBIGUOUS_PROGRAMME.get(language, AMBIGUOUS_PROGRAMME["en"])


def original_turn(store, conversation, row):
    origin = row.get("clarification_origin_turn")
    if origin is None or origin == row["turn"]:
        return row
    rows = store.rows("turns", "turn,question,language,status", conversation_id="eq." + conversation,
                      turn="eq." + str(origin))
    if len(rows) != 1 or rows[0]["status"] != "academic_context_required":
        raise error("conversation_changed", 409, "Refresh the conversation before continuing.")
    return rows[0]


def current_answer(store, status, language, chunks, conversation, turn, *, ignored=False, reason=None,
                   settled_references=None):
    answer = policy_answer(status, language, chunks, ignored=ignored)
    if status == "academic_context_required":
        attach_academic_context(answer, language, store.rpc("pilot_academic_context", store.university), reason)
    managed = [chunk for chunk in chunks if chunk.kind.startswith("managed_")]
    if managed:
        rows = (knowledge_archive(store, conversation, [turn])["references"]
                if settled_references is None else settled_references)
        records = {row["id"]: row for row in rows}
        if any(chunk.id not in records or records[chunk.id]["historical"] is not False
               or (records[chunk.id]["document_id"], records[chunk.id]["version"],
                   records[chunk.id]["page"], records[chunk.id]["turn"])
               != (chunk.document_id, chunk.version, chunk.page, turn) for chunk in managed):
            raise UsageError("source_changed")
        answer["sources"] = [archived_citation(store, conversation, records[chunk.id])
                             if chunk.id in records else chunk.citation() for chunk in chunks]
    return answer


def hosted_index_snapshot(server, store):
    """Use only the authenticated student's current publication and claim registry."""
    if store.membership_role != "student":
        raise error("forbidden", 403, "Student access is required.")
    guard = None
    # One authenticated DB snapshot replaces separate membership, eligibility
    # and registry reads. Old deployments can still use the unchanged checks.
    if isinstance(store, PilotChatStore):
        try:
            versions, registrations, guard = store.hosted_publications()
        except AccountError:
            pass
        else:
            store.hosted_snapshot_enabled = True
    if guard is None:
        if not store.owner_publications_only():
            raise error("provider_configuration", 503, "Student AI is not available here.")
        versions = store._versions(True)
        registrations = store._registrations(versions, True)
    if not versions or not registrations:
        store.authorize_current(versions, registrations)
        return "ready", (versions, registrations, ({}, None))
    revision = revision_key(store.university, versions)
    scope = (revision, tuple(sorted(registrations)))
    def build():
        material = store.managed_material(versions)
        store.authorize_current(versions, registrations)
        chunks = scoped_chunks(store.university, versions, registrations, (), material,
                               owner_publications_only=True)
        if not chunks:
            return {}, None
        worker = os.getenv("PILOT_USAGE_WORKER_SECRET", "")
        cache = HostedPublishedVectors(store, guard, worker) if guard and len(worker) >= 32 else None
        options = {"published_cache": cache} if cache is not None else {}
        index = build_tenant_index(*revision, tuple(chunks.values()), True, **options)
        store.authorize_current(versions, registrations)
        return chunks, index
    state, result = server.pilot_index_warmup.prepare(scope, build)
    return state, (versions, registrations, result) if state == "ready" else None


CONTEXT_LIMIT = 6


def verified_conversation_query(store, conversation, question, turns, visible):
    """Anchor a follow-up to the current citations of this owned conversation.

    Greetings and a failed follow-up don't erase the topic. A new substantive
    question, a pending academic access check or any stale citation does.
    """
    recent = []
    for row in turns[:CONTEXT_LIMIT]:
        if social_turn(row["question"]):
            continue
        if row["status"] != "answered":
            if row["status"] in {"missing_evidence", "unverified"} and is_conversational_followup(strip_social_opening(row["question"])):
                continue
            break
        recent.append(row)
        if not is_conversational_followup(strip_social_opening(row["question"])):
            break  # A standalone question defines the earliest usable subject.
    if not recent:
        return question, None
    references = knowledge_archive(store, conversation, [row["turn"] for row in recent])["references"]
    citing_turns = {}
    for entry in references:
        chunk = visible.get(entry["id"])
        if chunk and chunk.university_id == store.university and entry.get("historical") is False and (
                entry["document_id"], entry["version"], entry.get("page")
        ) == (chunk.document_id, chunk.version, chunk.page):
            citing_turns.setdefault(entry["turn"], []).append(chunk)
    last = citing_turns.get(recent[0]["turn"], ())
    last_scope = {(chunk.document_id, chunk.version) for chunk in last}
    if not last_scope or len(last) != recent[0].get("citation_count"):
        return question, None
    for row in recent:
        current = citing_turns.get(row["turn"], ())
        if (not current or len(current) != row.get("citation_count") or
                {(chunk.document_id, chunk.version) for chunk in current} != last_scope):
            break
        rewritten, anchor = resolve_verified_followup(question, strip_social_opening(row["question"]), current)
        if anchor:
            return rewritten, anchor
    return question, None


def settle_local_publication(store, usage, chunk, field, language, question, conversation, cursor,
                             versions, registrations, timings):
    store.authorize_current(versions, registrations)
    started = perf_counter()
    with stage("persistence"):
        saved = usage.finish_local_publication(conversation=conversation, cursor=cursor, question=question,
                                               language=language, chunk=chunk, field=field)
    with stage("references"):
        answer = current_answer(store, "answered", language, (chunk,), conversation, saved["revision"],
                                settled_references=saved["references"])
    timings["verify_write_refs"] = (perf_counter() - started) * 1000
    return {**answer, "text": saved["answer"], "review": saved["review"],
            "conversation_id": conversation, "revision": saved["revision"]}


def settle_local_evidence(store, usage, chunks, language, question, conversation, cursor,
                          versions, registrations):
    store.authorize_current(versions, registrations)
    with stage("persistence"):
        saved = usage.finish_local_evidence(conversation=conversation, cursor=cursor, question=question,
                                            language=language, chunks=chunks)
    answer = current_answer(store, "answered", language, chunks, conversation, saved["revision"],
                            settled_references=saved["references"])
    return {**answer, "text": saved["answer"], "review": saved["review"],
            "conversation_id": conversation, "revision": saved["revision"]}


def ask(store, usage, question, language=None, conversation=None, *, providers=None, timings=None,
        resume_context=False, live_run=None, application_runtime=None, hosted_snapshot=None):
    timings = {} if timings is None else timings
    retrieval_started = perf_counter()
    owner_only = hosted_snapshot is not None or store.owner_publications_only()
    input_question = question
    question = strip_social_opening(question)
    previous = ""
    origin = None
    reason = None
    replied_to_audience = False
    profile = None
    context_chunks = None
    material = None
    followup_anchor = None
    followup_unresolved = owner_only and not conversation and is_conversational_followup(question)
    turns_for_followup = ()
    recent_for_local = ()
    allow_local = owner_only and live_run is None and hasattr(usage, "finish_local_publication")
    bounded_dialogue = getattr(live_run, "five_scenario_round", False) is True

    def dispatch(name, provider, payload, ids):
        started = perf_counter()
        try:
            return usage.dispatch(name, provider, payload, ids)
        finally:
            timings[name] = (perf_counter() - started) * 1000
    if conversation:
        context = store.conversation(conversation)
        cursor = context["revision"]
        turns = store.turns(conversation, limit=CONTEXT_LIMIT)
        latest = turns[0] if turns and turns[0]["turn"] == cursor else None
        recent_for_local = [row for row in turns if not social_turn(row["question"])][:2] if latest else ()
        pending = latest if latest and latest["status"] == "academic_context_required" else None
        if latest and latest["status"] == "answered" and latest.get("clarification_origin_turn") and (
                resume_context or clarification_reply(input_question, "student_audience")):
            # A new key can accompany a double click or a repeated confirmation.
            # Same-key retries have already gone through the authorized replay path.
            message = ("سبق أن أجبت عن سؤالك في هذه المحادثة." if latest["language"] == "ar"
                       else "Your question has already been answered in this conversation.")
            raise error("conversation_changed", 409, message)
        if resume_context and not pending:
            raise error("academic_context_unconfirmed", 409, "No academic clarification is pending.")
        pending_reason = (pending.get("clarification_reason") or "programme") if pending else None
        if allow_local and not resume_context and directory_request(question, recent_for_local):
            pass  # Treat a directory reply as a lookup, not an academic-profile mutation.
        elif pending and (resume_context or clarification_reply(question, pending_reason)):
            # The acceptance harness authorizes specific student turns. Applying a
            # reply to a different original must never broaden a fixed live grant.
            if live_run and (live_run.manifest_format == 1 or (getattr(live_run, "proof", None) is not None and not bounded_dialogue)):
                raise error("provider_question_unapproved", 403, "This continuation is outside the approved run.")
            root = original_turn(store, conversation, pending)
            origin, question = root["turn"], root["question"]
            if bounded_dialogue:
                live_run.check_continuation(store.university, store.store.user_id, conversation, question, origin)
            profile = store.rpc("pilot_academic_context", store.university)
            replied_to_audience = pending_reason in AUDIENCE_MESSAGES
            if resume_context:
                resolved = (profile.get("student_audience") in {"local", "international"} if replied_to_audience
                            else profile.get("state") == "confirmed")
                if not resolved:
                    raise error("academic_context_unconfirmed", 409, "Confirm your university academic profile to continue.")
            if language is None:
                language = root["language"]
                if not resume_context and len(input_question.strip()) > 2:
                    language = language_for(input_question)
        elif latest and owner_only and not live_run and is_conversational_followup(question):
            turns_for_followup = turns
        elif latest:
            for turn in turns:
                if turn["status"] != "answered":
                    break
                original = original_turn(store, conversation, turn)["question"]
                if (academic_intent(original) if owner_only else requested_topics(original, "")):
                    previous = original
                    break
    else:
        conversation, cursor = usage.bound_conversation, 0
    # Hosted readiness has already read a fresh, authenticated, owner-only
    # registry. The local ranker may use it; egress and settlement recheck it.
    if hosted_snapshot is not None:
        versions, registrations, prepared = hosted_snapshot
    else:
        versions = store._versions(owner_only)
        registrations = store._registrations(versions, owner_only)
        prepared = None
    contact = directory_request(input_question, recent_for_local) if allow_local and not resume_context else None
    with stage("intent"):
        if turns_for_followup and not contact:
            if prepared is not None:
                context_chunks = prepared[0]
            else:
                material = store.managed_material(versions)
                context_chunks = scoped_chunks(store.university, versions, registrations, (), material,
                                               owner_publications_only=True)
            question, followup_anchor = verified_conversation_query(
                store, conversation, question, turns_for_followup, context_chunks,
            )
            followup_unresolved = followup_anchor is None
        elif application_runtime is not None and owner_only and not contact:
            question = contextual_academic_query(question, previous)
        ignored = nonacademic(question)
        intent = academic_intent(question)
    published = () if owner_only else events(store)
    topics = set() if owner_only else (event_topics(question, published) or requested_topics(question, previous))
    language = language_for(input_question if turns_for_followup else question, language, previous)
    if hosted_snapshot is None:
        store.authorize_current(versions, registrations)
    contact_message = None
    if contact:
        if prepared is not None:
            context_chunks = prepared[0]
        else:
            material = material if material is not None else store.managed_material(versions)
            context_chunks = scoped_chunks(store.university, versions, registrations, (), material,
                                           owner_publications_only=True)
        field, _ = contact
        chunk = resolve_directory(context_chunks.values(), contact)
        timings["retrieve"] = (perf_counter() - retrieval_started) * 1000
        if chunk is not None:
            try:
                return settle_local_publication(store, usage, chunk, field, language, input_question, conversation,
                                                cursor, versions, registrations, timings)
            except UsageError as exc:
                if exc.code != "local_guidance_unavailable":
                    raise
        contact_message = (CONTACT_NOT_FOUND if any(
            item.kind.startswith("managed_") for item in context_chunks.values()
        ) and (chunk is not None or recent_for_local) else CONTACT_PROMPT)[LANGUAGES.index(language)]
    if not contact and not ignored and needs_programme_context(question):
        profile = profile or store.rpc("pilot_academic_context", store.university)
        if profile["state"] in {"missing", "ambiguous"}:
            reason = "programme_ambiguous" if profile["state"] == "ambiguous" else "programme"
    recovery_candidates = []
    with stage("evidence_retrieval"):
        evidence = () if contact or ignored or reason or followup_unresolved else select_evidence(
            store.university, versions, registrations, question, previous, topics, published,
            None if prepared is not None else (material if material is not None else store.managed_material(versions)),
            owner_publications_only=owner_only, prepared=prepared,
            **({"recovery_candidates": recovery_candidates} if application_runtime is not None else {}),
        )
        if not evidence and not reason and not ignored and not followup_unresolved and not contact and owner_only:
            intents = audience_policy_topics(question)
            if intents:
                profile = profile or store.rpc("pilot_academic_context", store.university)
                if profile.get("student_audience") == "unknown" and store.rpc(
                    "pilot_audience_policy_applicable", store.university,
                    p_worker=usage.worker, p_intents=intents,
                ).get("applicable") is True:
                    reason = "audience_confirmation" if replied_to_audience else "student_audience"
    timings["retrieve"] = (perf_counter() - retrieval_started) * 1000
    selected, status, review = (), "missing_evidence", "none"
    grounded_text = None
    scoped_requirements = None
    verification_detail = (
        {"stage": "intent", "reason": "followup_referent_unresolved"} if followup_unresolved
        else {"stage": "evidence_retrieval", "reason": "no_current_matching_passage"}
        if not ignored and not evidence and not reason else None
    )
    if reason:
        status = "academic_context_required"
    if evidence:
        store.authorize_current(versions, registrations)
        provider_question, provider_topics = question, sorted(topics)
        live = application_runtime is not None or os.getenv("PILOT_PROVIDER_MODE", "mock") == "live"
        semantic = application_runtime is not None or getattr(live_run, "manifest_format", 1) == 2
        indexed = prepared[0] if prepared is not None else {}
        # A closed, exact policy passage can answer without consuming either
        # provider's rate budget. Ambiguous/generated replies still use review.
        if (allow_local and application_runtime is not None and hasattr(usage, "finish_local_evidence")
                and (hosted_snapshot is not None or os.getenv("PILOT_EXACT_SOURCE_REPLIES") == "true")
                and language == "en" and not contains_conflict(evidence)):
            corpus = indexed or scoped_chunks(store.university, versions, registrations, published,
                                              store.managed_material(versions), owner_publications_only=True)
            scope = requirements_evidence(question, evidence, corpus.values(), language)
            packet = (scope.chunks if scope is not None else exact_policy_packet(
                question, tuple(dict.fromkeys((*evidence, *recovery_candidates))), corpus.values(), language,
                institution=getattr(store, "university_display_name", None)))
            if packet and not contains_conflict(packet):
                try:
                    return settle_local_evidence(store, usage, packet, language, input_question, conversation,
                                                 cursor, versions, registrations)
                except UsageError as exc:
                    # Old databases may not yet have the additive RPC. Keep the
                    # protected reviewed path working until the migration lands.
                    if exc.code not in {"inference_failed", "invalid_input"}:
                        raise
        if live:
            # The approval can never make the intentionally preserved V1 preview an egress path.
            if not owner_only or not usage.commercial:
                raise ProviderFailure("provider_configuration")
            try:
                with stage("privacy"):
                    package, provider_question = approved_live_input(
                        store.university, evidence, language, intent, question=question,
                        live_run=live_run, application_runtime=application_runtime, store=store,
                    )
            except DisclosureWithheld:
                if application_runtime is not None and application_runtime.public_mode(store) == "live":
                    # A ranked page can contain a complete official rule even
                    # when OCR splits its list into incomplete individual lines.
                    # Only use a fully checked same-page list and bound chunk IDs.
                    indexed = prepared[0] if prepared is not None else scoped_chunks(
                        store.university, versions, registrations, published,
                        store.managed_material(versions), owner_publications_only=True,
                    )
                    group = requirements_evidence(question, evidence, indexed.values(), language)
                    if group is not None and application_runtime.authorize_evidence(
                        store, [chunk.id for chunk in group.chunks],
                    ):
                        scoped_requirements = group
                        evidence = group.chunks
                        package = [
                            {key: row[key] for key in ("source_id", "pdf_page", "text")}
                            for row in evidence_payload(store.university, evidence, language)
                        ]
                        provider_question = group.intent
                    else:
                        package = ()
                        completed = complete_passage_context(
                            question, evidence, indexed.values(), language,
                            institution=getattr(store, "university_display_name", None),
                            anchor=followup_anchor,
                        )
                        recovered = () if completed else recover_published_passages(
                            question, evidence, indexed.values(), language,
                            institution=getattr(store, "university_display_name", None),
                            candidates=recovery_candidates,
                        )
                        if recovered and recovered != evidence:
                            recovered = complete_passage_context(
                                question, recovered, indexed.values(), language,
                                institution=getattr(store, "university_display_name", None),
                                anchor=followup_anchor,
                            ) or recovered
                        retry_packet = completed or recovered
                        if retry_packet and retry_packet != evidence:
                            try:
                                package, provider_question = approved_live_input(
                                    store.university, retry_packet, language, intent, question=question,
                                    application_runtime=application_runtime, store=store,
                                )
                            except DisclosureWithheld:
                                package = ()
                            else:
                                evidence = retry_packet
                elif semantic:
                    raise
                else:
                    package = ()
            if package:
                provider_topics = [provider_question] if semantic else [intent.key]
        elif os.getenv("PILOT_PROVIDER_MODE", "mock") == "mock":
            package = evidence_payload(store.university, evidence, language)
        else:
            raise ProviderFailure("provider_configuration")
        if allow_local and live and not package and not contains_conflict(evidence):
            excerpt = image_excerpt(question, evidence, visible=indexed.values())
            if excerpt is not None:
                return settle_local_publication(store, usage, excerpt, "excerpt", language, input_question,
                                                conversation, cursor, versions, registrations, timings)
        if package:
            if application_runtime is not None:
                draft_provider, reviewer = configured_providers(application_runtime=application_runtime)
            else:
                draft_provider, reviewer = providers or configured_providers(live_run=live_run)
        evidence_ids = [chunk.id for chunk in evidence]
        if contains_conflict(evidence):
            status, review = "source_conflict", "conflict_abstained"
            if not live:
                try:
                    dispatch("gemini", reviewer, {
                        "language": language, "topics": provider_topics, "evidence": package,
                        "verified_draft_ids": [],
                    }, evidence_ids)
                except ProviderFailure:
                    review = "conflict_review_unavailable"
        elif live and not package:
            status = "unverified"
            verification_detail = {"stage": "provider_admission", "reason": "passage_or_intent_not_admitted"}
        elif live:
            draft_ids = evidence_ids
            if semantic:
                locations = {chunk.id: (chunk.document_id, chunk.version) for chunk in evidence}
                models = application_runtime.models if application_runtime is not None else live_run.models
                package, review_context, bindings = prepare_answer_evidence(
                    package, provider_question, language, getattr(draft_provider, "tokens", 768),
                    models["groq"], locations, review_tokens=getattr(reviewer, "tokens", 768),
                )
                draft_ids = [chunk_id for row in package for chunk_id in bindings[row["source_id"]]]
            allowed = {item["source_id"]: item["text"] for item in package}
            draft_input = {"question": provider_question, "language": language, "evidence": package}
            if semantic:
                draft_input["semantic_answer"] = True
            candidate = dispatch("groq", draft_provider, draft_input, draft_ids)
            with stage("generation_validation"):
                if semantic:
                    claims, detail = inspect_answer_draft(candidate, allowed)
                else:
                    claims, detail = inspect_generated_claims(candidate, allowed, language)
            status, review = "unverified", "review_rejected"
            # In corrective mode an unusable draft contributes zero text or IDs.
            # The reviewer still has the independently authorized evidence and intent.
            if not semantic and not claims:
                verification_detail = {"stage": "generation_validation", "reason": detail}
            else:
                # Application dispatch reauthorizes both the student and every
                # exact bound chunk atomically before the second provider.
                if hosted_snapshot is None:
                    store.authorize_current(versions, registrations)
                if semantic:
                    review_input = fit_answer_review(
                        {**draft_input, "evidence": review_context, "candidate_claims": claims}, reviewer,
                    )
                else:
                    review_input = {"language": language, "topics": provider_topics, "evidence": package,
                                    "candidate_claims": claims}
                try:
                    verdicts = dispatch("gemini", reviewer, review_input, evidence_ids)
                except ProviderFailure as exc:
                    if semantic and exc.code == "provider_input_limit":
                        raise
                    raise ProviderFailure("required_review_unavailable", diagnostic=exc.diagnostic) from None
                with stage("grounding_validation"):
                    if semantic:
                        evidence_text = {row["source_id"]: row["text"] for row in review_context}
                        result, failed_checks = reviewed_answer(
                            verdicts, review_input["candidate_claims"], evidence_text, bindings, language,
                            aspects=review_aspects(provider_question),
                            span_ids={row["source_id"]: row["span_id"] for row in review_context},
                        )
                        if result is not None:
                            grounded_text, selected = result
                    else:
                        verified, failed_checks = inspect_grounded_verdicts(verdicts, claims)
                        if verified:
                            grounded_text = present_source_passages([(c["text"], True) for c in verified], language)
                            selected = tuple(c["source_id"] for c in verified)
                    if selected:
                        status, review = "answered", "reviewed"
                    elif semantic and failed_checks == ("insufficient",):
                        status, review = "missing_evidence", "reviewed"
                        verification_detail = {"stage": "gemini_verification", "reason": "insufficient_source_support"}
                    else:
                        verification_detail = {"stage": "gemini_verification", "reason": "verdict_not_approved",
                                               "checks": list(failed_checks)}
        else:
            allowed = {item["source_id"]: item["text"] for item in package}
            draft = dispatch("groq", draft_provider, {
                "question": provider_question, "language": language, "evidence": package,
            }, evidence_ids)
            selected = verified_ids(draft, allowed)
            status = "answered" if selected else "unverified"
            review = review_requirement(evidence, language, question, bounded_integer("PILOT_REVIEW_SAMPLE_PERCENT", 0, 100, 0))
            if review != "none":
                store.authorize_current(versions, registrations)
                try:
                    # Gemini never sees the student's question, conversation or unverified draft text.
                    reviewed = dispatch("gemini", reviewer, {
                        "language": language, "topics": provider_topics, "evidence": package,
                        "verified_draft_ids": list(selected),
                    }, evidence_ids)
                    decision = verified_ids(reviewed, allowed)
                    if not decision:
                        selected, status, review = (), "unverified", "review_rejected"
                    else:
                        selected, status, review = decision, "answered", "reviewed"
                except UsageError as exc:
                    if review == "required" or exc.code not in {"gemini_budget", "dispatch_rate"}:
                        raise
                    review = "optional_review_unavailable"
                except ProviderFailure:
                    if review == "required":
                        raise ProviderFailure("required_review_unavailable") from None
                    review = "optional_review_unavailable"
    references_started = perf_counter()
    # Check every document used as context, even if it did not appear in the final citations.
    store.authorize_current(versions, registrations)
    by_id = {chunk.id: chunk for chunk in evidence}
    cited = [by_id[source] for source in selected]
    final_answer = ((grounded_text or policy_answer(status, language, cited)["text"])
                    if status == "answered" and usage.commercial else None)
    if final_answer is not None and scoped_requirements is not None:
        final_answer = f"For {scoped_requirements.scope} programmes, the handbook states:\n\n{final_answer}"
    with stage("persistence"):
        saved = usage.finish(p_conversation=conversation, p_expected=cursor, p_question=input_question,
                             p_language=language, p_status=status, p_evidence=[chunk.id for chunk in evidence],
                             p_citations=list(selected), p_review=review, final_answer=final_answer,
                             clarification_reason=reason, clarification_origin_turn=origin,
                             no_eligible_knowledge=not ignored and status == "missing_evidence" and not versions and not registrations)
    settled_references = saved.get("references")
    if settled_references is None:
        # Compatibility for other results and databases before atomic citation
        # settlement. Normal managed answers are already authorized under the
        # membership and evidence locks when the answer and its debit commit.
        store.authorize_current(versions, registrations)
    if bounded_dialogue and status == "academic_context_required":
        live_run.record_clarification(store.university, store.store.user_id, conversation, saved["revision"], reason)
    with stage("references"):
        answer = current_answer(store, status, language, cited, conversation, saved["revision"], ignored=ignored,
                                reason=reason, settled_references=settled_references)
    timings["verify_write_refs"] = (perf_counter() - references_started) * 1000
    if verification_detail is not None:
        # Fixed codes only: support can identify the gate without retaining rejected private drafts.
        answer["verification"] = verification_detail
    if final_answer is not None:
        answer["text"] = final_answer
    elif contact_message is not None:
        answer["text"] = contact_message
    elif followup_unresolved:
        answer["text"] = FOLLOWUP_PROMPT[LANGUAGES.index(language)]
    elif ignored:
        answer["text"] = social_reply(input_question, language) or answer["text"]
    elif status in {"missing_evidence", "unverified"}:
        answer["text"] = guidance_reply(question, language) or answer["text"]
    return {**answer, "conversation_id": conversation, "revision": saved["revision"], "review": review}


def replay_answer(store, grant):
    conversation, turn = grant["conversation_id"], grant["turn"]
    versions, registrations = store.versions(), store.registrations()
    chunks = store.visible_chunks(versions, registrations)
    ids = grant["evidence"]
    if not isinstance(ids, list) or any(source not in chunks for source in ids):
        raise UsageError("source_changed")
    filters = {"conversation_id": "eq." + conversation, "turn": "eq." + str(turn)}
    rows = store.rows("turns", "status,language,citation_count,question,clarification_reason", **filters)
    if len(rows) != 1:
        raise not_found()
    saved = rows[0]
    refs = store.rows("turn_citations", "source_id", order="position", **filters)
    if len(refs) != saved["citation_count"] or any(row["source_id"] not in chunks for row in refs):
        raise UsageError("source_changed")
    sources = [chunks[row["source_id"]] for row in refs]
    store.authorize_current(versions, registrations)
    answer = current_answer(store, saved["status"], saved["language"], sources, conversation, turn,
                            ignored=saved["status"] == "missing_evidence" and not saved["citation_count"]
                            and nonacademic(saved["question"]), reason=saved.get("clarification_reason"))
    if saved["status"] == "answered":
        answer["text"] = answer_snapshots(store, conversation, [turn]).get(str(turn), answer["text"])
    elif saved["status"] in {"missing_evidence", "unverified"} and not refs:
        answer["text"] = (social_reply(saved["question"], saved["language"])
                          or (None if nonacademic(saved["question"]) else guidance_reply(saved["question"], saved["language"]))
                          or answer["text"])
    return {**answer, "conversation_id": conversation, "revision": turn, "review": grant["review"]}


def answer_snapshots(store, conversation, turns):
    if not turns:
        return {}
    return usage_rpc(store.store, "answer_snapshots", p_university=store.university,
                     p_worker=os.getenv("PILOT_USAGE_WORKER_SECRET", ""),
                     p_conversation=conversation, p_turns=turns)["answers"]


def history(store, conversation, before=None):
    record = store.conversation(conversation)
    versions, registrations = store.versions(), store.registrations()
    legacy = [] if store.owner_publications_only() else [row for row in versions if row.get("effective_at") is None]
    legacy_versions = {(row["document_id"], row["version"]) for row in legacy}
    legacy_chunks = {id: row for id, row in registrations.items() if (row["document_id"], row["version"]) in legacy_versions}
    chunks = scoped_chunks(store.university, legacy, legacy_chunks, events(store)) if legacy else {}
    turns = store.turns(conversation, limit=31, before=before)
    page = turns[:30]
    mapped = {}
    if page:
        filters = {"turn": "in.(" + ",".join(str(row["turn"]) for row in page) + ")"}
        for citation in store.rows("turn_citations", "turn,source_id,position", conversation_id="eq." + conversation,
                                   order="turn,position", **filters):
            chunk = chunks.get(citation["source_id"])
            if chunk and not chunk.kind.startswith("managed_"):
                mapped.setdefault(citation["turn"], []).append(
                    (citation["position"], "", chunk.citation(), chunk))
        for citation in knowledge_archive(store, conversation, [row["turn"] for row in page])["references"]:
            mapped.setdefault(citation["turn"], []).append((citation["position"], citation["text"],
                archived_citation(store, conversation, citation), None))
    retrievable = [row["turn"] for row in page if row["status"] == "answered"
                   and len(mapped.get(row["turn"], ())) == row["citation_count"]]
    snapshots = answer_snapshots(store, conversation, retrievable)
    academic_context = None
    result = []
    for row in reversed(page):
        sources = sorted(mapped.get(row["turn"], []), key=lambda item: item[0])
        status = row["status"] if len(sources) == row["citation_count"] else "missing_evidence"
        answer = policy_answer(status, row["language"], ignored=status == "missing_evidence"
                               and not row["citation_count"] and nonacademic(row["question"]))
        if status == "answered":
            answer["text"] = snapshots.get(str(row["turn"])) or present_source_passages(
                [(chunk.wording(row["language"]) if chunk else text, not chunk) for _,text,_,chunk in sources],
                row["language"])
            answer["sources"] = [citation for _,_,citation,_ in sources]
        elif status in {"missing_evidence", "unverified"} and not sources:
            answer["text"] = (social_reply(row["question"], row["language"])
                              or (None if nonacademic(row["question"]) else guidance_reply(row["question"], row["language"]))
                              or answer["text"])
        elif status == "academic_context_required":
            if academic_context is None:
                academic_context = store.rpc("pilot_academic_context", store.university)
            attach_academic_context(answer, row["language"], academic_context, row.get("clarification_reason"))
        result.append({"turn": row["turn"], "question": row["question"],
                       "answer": answer})
    store.authorize_current(versions, registrations)
    return {"conversation": record, "turns": result,
            "next_before": page[-1]["turn"] if len(turns) > len(page) else None}


def body_json(handler, *, limit=8192):
    if handler.headers.get_content_type() != "application/json" or handler.headers.get("Transfer-Encoding"):
        raise error("invalid_body", 415, "Use a bounded application/json request.")
    try:
        length = int(handler.headers.get("Content-Length", "0"))
        if length > limit > 8192:
            raise error("file_too_large", 413, "The draft upload exceeds the current limit.")
        if not 0 < length <= limit:
            raise ValueError()
        body = json.loads(handler.rfile.read(length))
        if isinstance(body, dict):
            return body
    except (ValueError, RecursionError):
        pass
    raise error("invalid_body", 400, "Invalid pilot request.")


def pdf_range(header, length):
    if not header:
        return 0, length - 1, HTTPStatus.OK
    match = re.fullmatch(r"bytes=(\d{0,14})-(\d{0,14})", header)
    if not match or not any(match.groups()):
        raise ValueError()
    start, end = match.groups()
    if not start:
        if int(end) == 0:
            raise ValueError()
        return max(0, length - int(end)), length - 1, HTTPStatus.PARTIAL_CONTENT
    first, last = int(start), min(length - 1, int(end)) if end else length - 1
    if first > last:
        raise ValueError()
    return first, last, HTTPStatus.PARTIAL_CONTENT


def send_pdf(handler, data, *, head=False):
    try:
        start, end, status = pdf_range(handler.headers.get("Range"), len(data))
    except ValueError:
        start, end, status = 0, -1, HTTPStatus.REQUESTED_RANGE_NOT_SATISFIABLE
    handler.send_response(status)
    handler.send_header("Content-Type", "application/pdf")
    handler.send_header("Content-Disposition", 'inline; filename="pilot-handbook.pdf"')
    handler.send_header("Cache-Control", "private, no-store")
    handler.send_header("Referrer-Policy", "no-referrer")
    handler.send_header("X-Content-Type-Options", "nosniff")
    handler.send_header("Accept-Ranges", "bytes")
    if status == HTTPStatus.PARTIAL_CONTENT:
        handler.send_header("Content-Range", f"bytes {start}-{end}/{len(data)}")
    if status == HTTPStatus.REQUESTED_RANGE_NOT_SATISFIABLE:
        handler.send_header("Content-Range", f"bytes */{len(data)}")
    content = data[start:end+1]
    handler.send_header("Content-Length", str(len(content)))
    handler.end_headers()
    if not head and content:
        handler.wfile.write(content)


def analytics_filters(query):
    try:
        entries = parse_qsl(query, strict_parsing=True, keep_blank_values=True, max_num_fields=6, errors="strict")
        filters = dict(entries)
        if (len(query) > 900 or len(filters) != len(entries)
                or filters.keys() - {"from", "to", "bucket", "status", "q", "after"}):
            raise ValueError()
        for key in ("from", "to"):
            if key in filters:
                if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", filters[key]):
                    raise ValueError()
                date.fromisoformat(filters[key])
        if "\0" in filters.get("q", ""):
            raise ValueError()
    except ValueError:
        raise error("invalid_input", 400, "Invalid analytics filters.") from None
    return {
        "p_from": filters.get("from"), "p_to": filters.get("to"),
        "p_bucket": filters.get("bucket", "day"), "p_status": filters.get("status", "all"),
        "p_search": filters.get("q", ""), "p_after": uuid_value(filters["after"]) if "after" in filters else None,
    }


def student_provider_mode(server, university, student, *, store=None):
    """Expose only a mode safe to assert for this already-authorized student."""
    application_runtime = getattr(server, "pilot_application_runtime", None)
    if application_runtime is not None:
        return application_runtime.public_mode(store) if store is not None else "unknown"
    if os.getenv("PILOT_RUNTIME_MODE") == "application":
        return "unknown"
    mode = os.getenv("PILOT_PROVIDER_MODE", "mock")
    if mode == "mock":
        return "mock"
    run = getattr(server, "pilot_live_run", None)
    if (mode != "live" or os.getenv("PILOT_ALLOW_LIVE_PROVIDERS") != "true"
            or run is None or run.university != university
            or student not in (run.student_ids if getattr(run, "manifest_format", 1) == 2
                                  else run.question_slots.values())):
        return "unknown"
    try:
        run.check_time()
    except PilotError:
        return "unknown"
    return "live"


def handle_get(handler, store, path, query):
    parts = path.split("/")
    reference = KNOWLEDGE_REFERENCE.fullmatch(path)
    if reference:
        conversation, turn, source, attachment = reference.groups()
        conversation, source = uuid_value(conversation), uuid_value(source)
        if attachment == "/poster":
            return send_poster(handler, announcement_rpc(store, "citation_image", p_conversation=conversation,
                                                          p_turn=int(turn), p_source=source))
        if attachment == "/image":
            return send_file(handler, store.rpc("pilot_knowledge_cited_image", store.university, p_conversation=conversation,
                                                p_turn=int(turn), p_source=source), inline=True)
        if attachment == "/pdf":
            return send_file(handler, knowledge_archive(store, conversation, [int(turn)], source, True), inline=True)
        if handler.command == "GET":
            found = knowledge_archive(store, conversation, [int(turn)], source)["references"]
            if found:
                return handler.send_json(200, archived_citation(store, conversation, found[0]))
        raise not_found()
    if handler.command == "HEAD" and parts[0] != "documents":
        raise not_found()
    if path == "admin/overview":
        store.require_admin(store.university)
        return handler.send_json(200, store.rpc("pilot_admin_overview", store.university))
    if path == "admin/questions-analytics":
        store.require_admin(store.university)
        return handler.send_json(200, store.rpc("pilot_questions_analytics", store.university, **analytics_filters(query)))
    if path == "admin/questions-analytics/drafts":
        raise not_found()
    if path == "chat-readiness":
        warmup = getattr(handler.server, "pilot_index_warmup", None)
        if warmup is None:
            raise not_found()
        state, _ = hosted_index_snapshot(handler.server, store)
        return handler.send_json(200, {"index": state}, headers={"Cache-Control": "private, no-store"})
    if path in {"usage", "admin/usage"}:
        if path == "admin/usage":
            store.require_owner(store.university)
        result = usage_rpc(store.store, "status", p_university=store.university, p_admin=path == "admin/usage")
        if path == "usage":
            result = {**result, "provider_mode": student_provider_mode(
                handler.server, store.university, store.store.user_id, store=store,
            )}
        return handler.send_json(200, result)
    if path == "conversations":
        records = store.titled_conversations()
        store.require_membership(store.university)
        return handler.send_json(200, {"conversations": records}, headers={"Cache-Control": "private, no-store"})
    if parts[0] == "conversations" and len(parts) == 2:
        before = None
        if query:
            cursor = re.fullmatch(r"before=([1-9]\d{0,8})", query)
            if not cursor:
                raise error("invalid_input", 400, "Invalid conversation cursor.")
            before = int(cursor[1])
        return handler.send_json(200, history(store, uuid_value(parts[1]), before))
    versions, registrations = store.versions(), store.registrations()
    if parts[0] == "documents":
        if store.owner_publications_only():
            raise not_found()
        doc = uuid_value(parts[1])
        if not re.fullmatch(r"[1-9]\d{0,8}", parts[2]):
            raise not_found()
        row = next((row for row in versions if (row["document_id"], row["version"]) == (doc, int(parts[2]))), None)
        if row is None or row.get("effective_at") or any(event["id"] == doc for event in events(store)):
            raise not_found()
        data = visible_bundle(store.university, row).pdf
        store.authorize_current(versions, registrations, status=404)
        return send_pdf(handler, data, head=handler.command == "HEAD")
    chunks = store.visible_chunks(versions, registrations)
    if parts[0] == "sources":
        if store.owner_publications_only():
            raise not_found()
        chunk = chunks.get(uuid_value(parts[1]))
        if not chunk or chunk.kind.startswith("managed_"):
            raise not_found()
        store.authorize_current(versions, registrations, status=404)
        return handler.send_json(200, chunk.citation())
    if path == "saved-references":
        saved = store.rows("saved_references", "source_id", order="created_at.desc,source_id", limit="100")
        store.authorize_current(versions, registrations, status=404)
        return handler.send_json(200, {"sources": [chunks[row["source_id"]].citation()
                                                   for row in saved if row["source_id"] in chunks]})
    raise not_found()


def chat_timing_headers(timings, phases, started, *, public_only=False):
    if phases is not None:
        timings.update({name: seconds * 1000 for name, seconds in phases.items()})
    timings["total"] = (perf_counter() - started) * 1000
    return {"Server-Timing": ", ".join(f"{name};dur={value:.2f}" for name, value in timings.items()
                                       if not public_only or name in PILOT_PUBLIC_TIMING_NAMES)}


def send_provider_failure(handler, exc, headers=None):
    status, message = ERRORS.get(exc.code, ERRORS["inference_failed"])
    payload = {"code": exc.code, "error": message, "sources": []}
    if exc.diagnostic:
        payload["provider_diagnostic"] = exc.diagnostic
    return handler.send_json(status, payload, headers=headers)


def handle_post(handler, store, path, *, request_started=None):
    body = body_json(handler)
    if path == "admin/ai-disclosure":
        store.require_owner(store.university)
        if (body.keys() != {"document", "version", "allowed", "reason", "confirm"}
                or type(body["version"]) is not int or not 1 <= body["version"] <= 2147483647
                or type(body["allowed"]) is not bool or body["confirm"] is not True
                or not isinstance(body["reason"], str) or not 3 <= len(body["reason"].strip()) <= 500):
            raise error("invalid_input", 400, "Choose an exact published version and confirm the disclosure decision.")
        return handler.send_json(200, store.rpc(
            "pilot_ai_source_disclosure", store.university, p_document=uuid_value(body["document"]),
            p_version=body["version"], p_allowed=body["allowed"], p_reason=body["reason"].strip(),
            p_confirm=True,
        ))
    if path == "admin/questions-analytics/drafts":
        store.require_admin(store.university)
        if body.keys() != {"request_id"}:
            raise error("invalid_input", 400, "Provide only the question reference.")
        draft = store.rpc("pilot_knowledge_draft_from_question", store.university, p_request=uuid_value(body["request_id"]))
        return handler.send_json(200, draft)
    if path == "chat" and body.keys() <= {"question", "language", "conversation_id", "resume_context"}:
        question = body.get("question")
        language = body.get("language")
        if (not isinstance(question, str) or not 1 <= len(question.strip()) <= 1000
            or "\0" in question or (language is not None and language not in LANGUAGES)):
            raise error("invalid_input", 400, "Provide a supported language and a question up to 1,000 characters.")
        try:
            question.encode("utf-8")
        except UnicodeError:
            raise error("invalid_input", 400, "Invalid question encoding.") from None
        conversation = uuid_value(body["conversation_id"]) if "conversation_id" in body else None
        resume_context = body.get("resume_context", False)
        if type(resume_context) is not bool or (resume_context and (conversation is None or question != CONTEXT_RESUME)):
            raise error("invalid_input", 400, "Invalid academic continuation request.")
        key = request_key(handler.headers.get("Idempotency-Key"))
        live_run = getattr(handler.server, "pilot_live_run", None)
        application_runtime = getattr(handler.server, "pilot_application_runtime", None)
        if ((application_runtime is None and os.getenv("PILOT_RUNTIME_MODE") == "application")
                or (application_runtime is not None and live_run is not None)):
            raise ProviderFailure("provider_configuration")
        hosted_snapshot = None
        if getattr(handler.server, "pilot_index_warmup", None) is not None:
            state, hosted_snapshot = hosted_index_snapshot(handler.server, store)
            if state != "ready":
                raise error("index_preparing" if state == "preparing" else "index_unavailable",
                            503, "University sources are being prepared. Please try again shortly."
                            if state == "preparing" else "University sources are temporarily unavailable.")
        usage = PilotUsage(store, application_runtime=application_runtime)
        question = question.strip()
        started = perf_counter()
        request_started = started if request_started is None else request_started
        timings = {"pre_admission": (started - request_started) * 1000}
        phase_times = None
        try:
            if hosted_snapshot is None and (live_run or application_runtime is not None):
                store.require_student(store.university)
            with (live_run.admit(store.university, store.store.user_id, question, key, resume_context,
                                 conversation=conversation)
                  if live_run else nullcontext()):
                # Separate the fingerprint of a bound continuation from ordinary text.
                fingerprint_question = ("academic-continuation\0" + question) if resume_context else question
                grant = usage.reserve(key, fingerprint(fingerprint_question, language, conversation), conversation)
                timings["reserve"] = (perf_counter() - started) * 1000
                if grant is not None:
                    result = replay_answer(store, grant)
                else:
                    with capture() as phase_times:
                        result = ask(store, usage, question, language, conversation,
                                     providers=getattr(handler.server, "pilot_providers", None), timings=timings,
                                     resume_context=resume_context, live_run=live_run,
                                     application_runtime=application_runtime, hosted_snapshot=hosted_snapshot)
        except Exception as exc:
            usage.fail(getattr(exc, "code", "inference_failed"))
            # Only a freshly reserved student question may report provider failure timings.
            # Access, privacy, admission and replay denials keep their existing responses.
            if (phase_times is not None and isinstance(exc, ProviderFailure)
                    and store.membership_role == "student" and exc.code in {
                        "provider_unavailable", "provider_input_limit", "provider_configuration",
                        "provider_output", "required_review_unavailable",
                    }):
                return send_provider_failure(handler, exc, chat_timing_headers(
                    timings, phase_times, request_started, public_only=True,
                ))
            raise
        return handler.send_json(200, result, headers=chat_timing_headers(timings, phase_times, request_started))
    if path == "admin/usage-limit-request" and body.keys() == {"daily", "rolling"}:
        store.require_owner(store.university)
        if type(body["daily"]) is int and type(body["rolling"]) is int and (
            1 <= body["daily"] <= 10000 and 1 <= body["rolling"] <= 300000
        ):
            return handler.send_json(201, usage_rpc(store.store, "limit_request", p_university=store.university,
                                                    p_daily=body["daily"], p_rolling=body["rolling"]))
    parts = path.split("/")
    if parts[0] == "conversations" and len(parts) == 3 and parts[2] == "delete":
        if body != {"confirm": True} or body.get("confirm") is not True:
            raise error("invalid_input", 400, "Confirm this conversation deletion.")
        store.require_student(store.university)
        return handler.send_json(200, store.write("delete_conversation", p_conversation=uuid_value(parts[1])))
    if parts[0] == "conversations" and len(parts) == 3 and parts[2] == "feedback" and body.keys() == {"turn", "vote"}:
        turn, vote = body["turn"], body["vote"]
        if type(turn) is int and 1 <= turn <= 2147483647 and type(vote) is int and vote in {-1, 1}:
            return handler.send_json(200, store.write("vote", p_conversation=uuid_value(parts[1]), p_turn=turn, p_vote=vote))
    if parts[0] == "saved-references" and len(parts) == 2 and body.keys() == {"saved"} and type(body["saved"]) is bool:
        return handler.send_json(200, store.write("save_reference", p_source=uuid_value(parts[1]), p_saved=body["saved"]))
    raise error("invalid_input", 400, "Invalid pilot request.")


def route_pilot_chat(handler):
    request_started = perf_counter()
    path, _, query = handler.path.partition("?")
    route = PILOT_ROUTE.fullmatch(path)
    onboarding = onboarding_route(path)
    platform = platform_route(path)
    if not onboarding and not platform and not route and path not in {OPERATOR_USAGE, REGISTRATION}:
        return False
    try:
        if os.getenv("PILOT_TENANT_CHAT_ENABLED") != "true":
            raise not_found()
        if not is_local_configuration(handler) and not hosted_pilot_request_allowed(handler):
            raise error("local_only", 503, "Pilot chat requires a loopback-only backend and database endpoint.")
        if platform:
            handle_platform(handler, path, query, body_json)
            return True
        if onboarding:
            if query:
                raise not_found()
            handle_onboarding(handler, path, body_json, PilotChatStore, contains_conflict)
            return True
        if path == REGISTRATION:
            if query:
                raise not_found()
            handle_registration(handler)
            return True
        if path == OPERATOR_USAGE:
            if query or handler.command not in {"GET", "POST"}:
                raise not_found()
            store = PilotAccess(handler.headers.get("Authorization")).store
            enabled = None
            if handler.command == "POST":
                body = body_json(handler)
                if body.keys() != {"enabled"} or type(body["enabled"]) is not bool:
                    raise UsageError("invalid_input")
                enabled = body["enabled"]
            handler.send_json(200, usage_rpc(store, "operator", p_enabled=enabled))
            return True
        university, action = route.groups()
        if query and not (handler.command == "GET" and (
            action in {"admin/questions-analytics", "admin/audit"} or re.fullmatch(r"conversations/[^/]+", action)
        )):
            raise not_found()
        if action == ADMIN_INVITATION_ACCEPT:
            accept_admin_invitation(handler, university, body_json)
            return True
        store = PilotChatStore(handler.headers.get("Authorization"), university)
        if SETTINGS_ROUTES.fullmatch(action):
            handle_settings(handler, store, action, body_json)
        elif AUDIT_ROUTES.fullmatch(action):
            handle_audit(handler, store, action, query)
        elif BRANDING_ROUTES.fullmatch(action):
            handle_branding(handler, store, action)
        elif STUDENT_ROUTES.fullmatch(action):
            handle_students(handler, store, action)
        elif ACADEMIC_ROUTES.fullmatch(action):
            handle_academic(handler, store, action, body_json)
        elif KNOWLEDGE_ROUTES.fullmatch(action):
            handle_knowledge(handler, store, action, body_json)
        elif ANNOUNCEMENT_ROUTES.fullmatch(action):
            handle_announcements(handler, store, action)
        elif EVENT_ROUTES.fullmatch(action):
            if store.owner_publications_only():
                raise not_found()
            handle_publication(handler, store, action)
        elif handler.command in {"GET", "HEAD"}:
            handle_get(handler, store, action, query)
        elif handler.command == "POST":
            handle_post(handler, store, action, request_started=request_started)
        else:
            raise not_found()
    except PilotError as exc:
        retry = getattr(exc, "retry_after", None)
        handler.send_json(exc.status, {"code": exc.code, "error": str(exc), "sources": [],
                                       **({"retry_after": retry} if retry else {})},
                          headers={"Retry-After": str(retry)} if retry else None)
    except ProviderFailure as exc:
        send_provider_failure(handler, exc)
    except AccountError as exc:
        status = exc.status if exc.status in {401, 403} else 503
        handler.send_json(status, {"code": "unavailable", "error": "Pilot access is unavailable.", "sources": []})
    except (LookupError, TypeError, ValueError, OSError, RuntimeError):
        handler.send_json(503, {"code": "unavailable", "error": "Pilot chat is temporarily unavailable.", "sources": []})
    return True
