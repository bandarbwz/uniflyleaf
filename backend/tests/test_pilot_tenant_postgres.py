"""Pilot HTTP contracts against real PostgreSQL, with synthetic Auth and providers."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from http.client import HTTPConnection
from io import BytesIO
import json
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory
from threading import Barrier, Thread
from types import SimpleNamespace
from uuid import UUID, uuid4

from pypdf import PdfReader
import pytest

from university_api.gemini_review import ProviderFailure, exact_mock
from university_api.serve_chat import ChatServer
from university_api.tenant_corpus import fixture_bundle, tenant_index

ROOT = Path(__file__).resolve().parents[2]
BIN = Path("/opt/homebrew/opt/postgresql@17/bin")
ENV = {"PATH": "/usr/bin:/bin", "LC_ALL": "C"}
FIXTURES = json.loads((Path(__file__).parent / "fixtures/pilot_universities.json").read_text())
CITY, MERANTI = [row["id"] for row in FIXTURES["universities"]]
CITY_ADMIN, MERANTI_ADMIN, CITY_STUDENT, MERANTI_STUDENT, _, _, _, GUEST = FIXTURES["users"]
CITY_OWNER = {"id": "20000000-0000-4000-8000-000000000022", "email": "owner@example.invalid",
              "tenant": 0, "role": "university_admin"}
OPERATOR = {"id": "20000000-0000-4000-8000-000000000021", "email": "operator@example.invalid"}
WORKER = "local-synthetic-worker-key-with-no-hosted-access"
IDENTITIES = {"city": CITY_STUDENT, "meranti": MERANTI_STUDENT, "city-admin": CITY_ADMIN,
              "city-owner": CITY_OWNER, "meranti-admin": MERANTI_ADMIN, "guest": GUEST, "operator": OPERATOR}
QUESTION = "When can I withdraw from a subject?"
LIBRARY = "Where is the study library?"
ROOT_ROUTE = "/api/pilot/universities/"
TABLES = {"pilot_source_versions", "pilot_source_chunks", "pilot_conversations", "pilot_turns",
          "pilot_turn_citations", "pilot_feedback", "pilot_saved_references", "pilot_events", "pilot_event_audit"}
RPC_ARGUMENTS = {
    "pilot_contexts": [],
    "pilot_context_select": [("p_context", "text")],
    "pilot_platform_read": [("p_view", "text"), ("p_filter", "jsonb")],
    "pilot_platform_write": [("p_action", "text"), ("p_target", "uuid"), ("p_data", "jsonb"),
                             ("p_key", "uuid"), ("p_worker", "text")],
    "pilot_usage_finish_local_publication": [
        ("p_university", "uuid"), ("p_worker", "text"), ("p_id", "uuid"), ("p_conversation", "uuid"),
        ("p_expected", "integer"), ("p_question", "text"), ("p_language", "text"), ("p_source", "uuid"), ("p_field", "text")],
    "pilot_usage_answer_snapshots": [("p_university", "uuid"), ("p_worker", "text"),
                                     ("p_conversation", "uuid"), ("p_turns", "integer[]")],
    "pilot_platform_applications": [("p_worker", "text")],
    "pilot_platform_onboarding": [("p_application", "uuid"), ("p_action", "text"), ("p_slug", "text"), ("p_worker", "text")],
    "pilot_mock_delivery": [("p_worker", "text"), ("p_fail", "boolean")],
    "pilot_mock_inbox": [("p_worker", "text")],
    "pilot_first_owner_accept": [("p_university", "uuid"), ("p_token", "text")],
    "pilot_onboarding_status": [("p_university", "uuid")],
    "pilot_onboarding_save": [("p_university", "uuid"), ("p_stage", "integer"), ("p_submit", "boolean")],
    "pilot_domain_action": [("p_university", "uuid"), ("p_domain", "text"), ("p_action", "text"),
                          ("p_worker", "text"), ("p_record", "text")],
    "pilot_onboarding_preview_slot": [("p_university", "uuid"), ("p_worker", "text")],
    "pilot_onboarding_preview_pdf": [("p_university", "uuid"), ("p_document", "uuid"), ("p_version", "integer"),
                                    ("p_worker", "text")],
    "pilot_admin_access": [("p_university", "uuid")],
    "pilot_team_settings": [("p_university", "uuid")],
    "pilot_team_invite": [("p_university", "uuid"), ("p_email", "text")],
    "pilot_team_invitation_action": [("p_university", "uuid"), ("p_invitation", "uuid"), ("p_action", "text")],
    "pilot_team_accept": [("p_university", "uuid"), ("p_token", "text")],
    "pilot_team_permissions": [("p_university", "uuid"), ("p_member", "uuid"), ("p_revision", "integer"), ("p_permissions", "text[]")],
    "pilot_team_member_action": [("p_university", "uuid"), ("p_member", "uuid"), ("p_revision", "integer"), ("p_action", "text")],
    "pilot_audit_access": [("p_university", "uuid")],
    "pilot_audit_list": [("p_university", "uuid"), ("p_filters", "jsonb"), ("p_limit", "integer"), ("p_cursor", "jsonb")],
    "pilot_audit_record": [("p_university", "uuid"), ("p_source", "text"), ("p_id", "bigint")],
    "pilot_branding_get": [("p_university", "uuid"), ("p_admin", "boolean")],
    "pilot_branding_logo": [("p_university", "uuid"), ("p_version", "integer"), ("p_admin", "boolean")],
    "pilot_branding_change": [("p_university", "uuid"), ("p_revision", "integer"), ("p_action", "text"),
                             ("p_config", "jsonb"), ("p_logo_action", "text"), ("p_file", "jsonb"), ("p_worker", "text")],
    "pilot_students_admin": [("p_university", "uuid")],
    "pilot_student_register": [],
    "pilot_student_invitation_action": [("p_university", "uuid"), ("p_invitation", "uuid"), ("p_action", "text")],
    "pilot_student_invite_batch": [("p_university", "uuid"), ("p_emails", "jsonb"), ("p_batch", "uuid"), ("p_confirm", "boolean")],
    "pilot_student_registration_settings": [("p_university", "uuid"), ("p_settings", "jsonb"), ("p_domains", "text[]")],
    "pilot_student_registration_decide": [("p_university", "uuid"), ("p_student", "uuid"), ("p_action", "text")],
    "pilot_student_status": [("p_university", "uuid"), ("p_student", "uuid"), ("p_action", "text")],
    "pilot_student_academic": [("p_university", "uuid"), ("p_user", "uuid"), ("p_primary", "uuid"), ("p_intake", "uuid"),
                               ("p_additional", "jsonb")],
    "pilot_student_limits": [("p_university", "uuid"), ("p_student", "uuid")],
    "pilot_student_limits_save": [("p_university", "uuid"), ("p_student", "uuid"), ("p_limits", "jsonb")],
    "pilot_invite_student": [("p_university", "uuid"), ("p_email", "text")],
    "pilot_accept_invitation": [("p_university", "uuid"), ("p_token", "text")],
    "pilot_revoke_invitation": [("p_university", "uuid"), ("p_invitation", "uuid")],
    "pilot_revoke_student": [("p_university", "uuid"), ("p_student", "uuid")],
    "pilot_usage_reserve_chat": [("p_university", "uuid"), ("p_worker", "text"), ("p_key", "uuid"),
                                ("p_fingerprint", "text"), ("p_conversation", "uuid")],
    "pilot_announcement_feed": [("p_university", "uuid"), ("p_admin", "boolean"), ("p_id", "uuid")],
    "pilot_announcement_save": [("p_university", "uuid"), ("p_id", "uuid"), ("p_revision", "integer"),
        ("p_from", "integer"), ("p_title", "text"), ("p_body", "text"), ("p_poster_text", "text"),
        ("p_verified", "boolean"), ("p_targets", "uuid[]"), ("p_file", "jsonb"), ("p_remove", "boolean"), ("p_worker", "text")],
    "pilot_announcement_publish": [("p_university", "uuid"), ("p_id", "uuid"), ("p_revision", "integer"),
        ("p_effective", "timestamptz"), ("p_expires", "timestamptz"), ("p_notify", "boolean")],
    "pilot_announcement_transition": [("p_university", "uuid"), ("p_id", "uuid"), ("p_version", "integer"), ("p_action", "text")],
    "pilot_announcement_dismiss": [("p_university", "uuid"), ("p_id", "uuid"), ("p_version", "integer")],
    "pilot_announcement_image": [("p_university", "uuid"), ("p_id", "uuid"), ("p_version", "integer"), ("p_admin", "boolean")],
    "pilot_announcement_citation_image": [("p_university", "uuid"), ("p_conversation", "uuid"), ("p_turn", "integer"), ("p_source", "uuid")],
    "pilot_academic_catalog": [("p_university", "uuid")],
    "pilot_academic_save": [("p_university", "uuid"), ("p_id", "uuid"), ("p_revision", "integer"), ("p_fields", "jsonb")],
    "pilot_academic_extract": [("p_university", "uuid"), ("p_document", "uuid"), ("p_version", "integer"),
                               ("p_items", "jsonb"), ("p_worker", "text")],
    "pilot_academic_review_suggestion": [("p_university", "uuid"), ("p_id", "uuid"), ("p_action", "text"), ("p_fields", "jsonb")],
    "pilot_academic_confirm": [("p_university", "uuid"), ("p_user", "uuid"), ("p_primary", "uuid"),
                               ("p_intake", "uuid"), ("p_additional", "jsonb")],
    "pilot_academic_context": [("p_university", "uuid")],
    "pilot_student_eligibility": [("p_university","uuid"),("p_user","uuid"),("p_audience","text")],
    "pilot_knowledge_audience_scope": [("p_university","uuid"),("p_id","uuid"),("p_version","integer"),
                                      ("p_revision","integer"),("p_targets","uuid[]"),("p_audience","text")],
    "pilot_academic_scope": [("p_university", "uuid"), ("p_id", "uuid"), ("p_version", "integer"),
                             ("p_revision", "integer"), ("p_targets", "uuid[]")],
    "pilot_academic_comparison": [("p_university", "uuid"), ("p_draft", "uuid")],
    "pilot_knowledge_workflow": [("p_university", "uuid"), ("p_id", "uuid")],
    "pilot_knowledge_transition": [("p_university", "uuid"), ("p_id", "uuid"), ("p_revision", "integer"),
                                    ("p_action", "text"), ("p_reason", "text")],
    "pilot_knowledge_publish": [("p_university", "uuid"), ("p_id", "uuid"), ("p_revision", "integer"),
        ("p_effective", "timestamptz"), ("p_expires", "timestamptz"), ("p_snapshot", "text"),
        ("p_manifest", "text"), ("p_conflicts", "jsonb"), ("p_override", "text"), ("p_worker", "text")],
    "pilot_knowledge_publish_with_original": [("p_university", "uuid"), ("p_id", "uuid"), ("p_revision", "integer"),
        ("p_effective", "timestamptz"), ("p_expires", "timestamptz"), ("p_snapshot", "text"),
        ("p_manifest", "text"), ("p_conflicts", "jsonb"), ("p_override", "text"), ("p_worker", "text")],
    "pilot_knowledge_version_action": [("p_university", "uuid"), ("p_document", "uuid"), ("p_version", "integer"),
                                       ("p_action", "text"), ("p_allow", "boolean"), ("p_reason", "text")],
    "pilot_knowledge_version": [("p_university", "uuid"), ("p_document", "uuid"), ("p_version", "integer")],
    "pilot_knowledge_material": [("p_university", "uuid")],
    "pilot_current_chunk_registry": [("p_university", "uuid")],
    "pilot_ai_source_disclosure": [("p_university", "uuid"), ("p_document", "uuid"), ("p_version", "integer"),
                                   ("p_allowed", "boolean"), ("p_reason", "text"), ("p_confirm", "boolean")],
    "pilot_ai_runtime_status": [("p_university", "uuid"), ("p_worker", "text"), ("p_keyset", "text")],
    "pilot_ai_runtime_evidence_allowed": [("p_university", "uuid"), ("p_worker", "text"),
                                        ("p_evidence", "uuid[]"), ("p_keyset", "text")],
    "pilot_usage_dispatch_application": [("p_university", "uuid"), ("p_worker", "text"), ("p_id", "uuid"),
                                         ("p_provider", "text"), ("p_evidence", "uuid[]"), ("p_tokens", "integer"),
                                         ("p_model", "text"), ("p_keyset", "text")],
    "pilot_knowledge_cited_image": [("p_university", "uuid"), ("p_conversation", "uuid"),
                                   ("p_turn", "integer"), ("p_source", "uuid")],
    "pilot_knowledge_archive": [("p_university", "uuid"), ("p_conversation", "uuid"), ("p_turns", "integer[]"),
                                ("p_source", "uuid"), ("p_original", "boolean")],
    "pilot_knowledge_correct_text": [("p_university", "uuid"), ("p_id", "uuid"), ("p_revision", "integer"),
        ("p_page", "integer"), ("p_text", "text"), ("p_confirm", "boolean")],
    "pilot_knowledge_access": [("p_university", "uuid")],
    "pilot_knowledge_catalog": [("p_university", "uuid")],
    "pilot_knowledge_record": [("p_university", "uuid"), ("p_id", "uuid")],
    "pilot_knowledge_file": [("p_university", "uuid"), ("p_id", "uuid")],
    "pilot_knowledge_save": [("p_university", "uuid"), ("p_id", "uuid"), ("p_revision", "integer"),
                             ("p_kind", "text"), ("p_title", "text"), ("p_body", "text"),
                             ("p_file", "jsonb"), ("p_worker", "text")],
    "pilot_knowledge_delete": [("p_university", "uuid"), ("p_id", "uuid"), ("p_revision", "integer")],
    "pilot_questions_analytics": [("p_university", "uuid"), ("p_from", "date"), ("p_to", "date"),
                                  ("p_bucket", "text"), ("p_status", "text"), ("p_search", "text"), ("p_after", "uuid")],
    "pilot_knowledge_draft_from_question": [("p_university", "uuid"), ("p_request", "uuid")],
    "pilot_admin_overview": [("p_university", "uuid")],
    "pilot_event_create": [("p_university", "uuid"), ("p_title", "text"), ("p_venue", "text"),
                           ("p_starts_at", "timestamptz"), ("p_description", "text")],
    "pilot_event_upload": [("p_university", "uuid"), ("p_event", "uuid"), ("p_mime", "text"), ("p_original", "text")],
    "pilot_event_transition": [("p_university", "uuid"), ("p_event", "uuid"), ("p_action", "text")],
    "pilot_event_poster": [("p_university", "uuid"), ("p_event", "uuid")],
    "pilot_usage_reserve": [("p_university", "uuid"), ("p_worker", "text"), ("p_key", "uuid"), ("p_fingerprint", "text")],
    "pilot_usage_dispatch": [("p_university", "uuid"), ("p_worker", "text"), ("p_id", "uuid"),
                             ("p_provider", "text"), ("p_evidence", "uuid[]"), ("p_tokens", "integer")],
    "pilot_usage_provider_result": [("p_university", "uuid"), ("p_worker", "text"), ("p_id", "uuid"),
                                   ("p_provider", "text"), ("p_actual", "integer")],
    "pilot_usage_fail": [("p_university", "uuid"), ("p_worker", "text"), ("p_id", "uuid"), ("p_code", "text")],
    "pilot_usage_finish_with_answer": [("p_university", "uuid"), ("p_worker", "text"), ("p_id", "uuid"),
        ("p_conversation", "uuid"), ("p_expected", "integer"), ("p_question", "text"), ("p_language", "text"),
        ("p_status", "text"), ("p_evidence", "uuid[]"), ("p_citations", "uuid[]"), ("p_review", "text"),
        ("p_final_answer", "text")],
    "pilot_usage_finish_local_evidence": [("p_university", "uuid"), ("p_worker", "text"), ("p_id", "uuid"),
        ("p_conversation", "uuid"), ("p_expected", "integer"), ("p_question", "text"), ("p_language", "text"),
        ("p_sources", "uuid[]")],
    "pilot_usage_finish_context": [("p_university", "uuid"), ("p_worker", "text"), ("p_id", "uuid"),
        ("p_conversation", "uuid"), ("p_expected", "integer"), ("p_question", "text"), ("p_language", "text"),
        ("p_status", "text"), ("p_evidence", "uuid[]"), ("p_citations", "uuid[]"), ("p_review", "text"),
        ("p_final_answer", "text"), ("p_reason", "text"), ("p_origin_turn", "integer"),
        ("p_no_eligible_knowledge", "boolean")],
    "pilot_audience_policy_applicable": [("p_university", "uuid"), ("p_worker", "text"), ("p_intents", "text[]")],
    "pilot_usage_finish": [("p_university", "uuid"), ("p_worker", "text"), ("p_id", "uuid"),
                           ("p_conversation", "uuid"), ("p_expected", "integer"), ("p_question", "text"),
                           ("p_language", "text"), ("p_status", "text"), ("p_evidence", "uuid[]"),
                           ("p_citations", "uuid[]"), ("p_review", "text")],
    "pilot_usage_finish_without_knowledge": [("p_university", "uuid"), ("p_worker", "text"), ("p_id", "uuid"),
                                            ("p_conversation", "uuid"), ("p_expected", "integer"),
                                            ("p_question", "text"), ("p_language", "text")],
    "pilot_usage_status": [("p_university", "uuid"), ("p_admin", "boolean")],
    "pilot_usage_limit_request": [("p_university", "uuid"), ("p_daily", "integer"), ("p_rolling", "integer")],
    "pilot_usage_operator": [("p_enabled", "boolean")],
    "pilot_delete_conversation": [("p_university", "uuid"), ("p_conversation", "uuid")],
    "pilot_vote": [("p_university", "uuid"), ("p_conversation", "uuid"), ("p_turn", "integer"), ("p_vote", "smallint")],
    "pilot_save_reference": [("p_university", "uuid"), ("p_source", "uuid"), ("p_saved", "boolean")],
}


def literal(value):
    if value is None:
        return "null"
    if isinstance(value, list):
        return "array[" + ",".join(literal(item) for item in value) + "]"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return str(value)
    return "'" + value.replace("'", "''") + "'"


def claims(identity, query):
    jwt = {"is_anonymous": identity.get("anonymous", False)}
    return (f"set role authenticated; set request.jwt.claim.sub={literal(identity['id'])}; "
            f"set request.jwt.claims={literal(json.dumps(jwt))}; " + query)


@contextmanager
def native_database():
    if not all((BIN / executable).is_file() for executable in ("initdb", "pg_ctl", "psql")):
        pytest.skip("Requires the existing native PostgreSQL 17 installation")
    with TemporaryDirectory(prefix="uf-pilot-phase2-", dir="/private/tmp") as tmp:
        path = Path(tmp).resolve()
        data = path / "data"

        def run(program, *args):
            return subprocess.run([str(BIN / program), *args], env=ENV, text=True, check=True,
                                  capture_output=True, timeout=30)

        run("initdb", "-D", str(data), "-A", "trust", "--no-locale", "-E", "UTF8")
        try:
            run("pg_ctl", "-D", str(data), "-l", str(path / "pg.log"), "-o",
                f"-k {path} -p 55449 -c listen_addresses=''", "-w", "start")
            command = [str(BIN / "psql"), "-X", "-qAt", "-v", "ON_ERROR_STOP=1",
                       "-h", str(path), "-p", "55449", "-d", "postgres"]

            def query(sql, check=True):
                # Send large synthetic poster fixtures on stdin to avoid OS argv limits.
                args = ["-f", "-"] if len(sql.encode()) > 8192 else ["-c", sql]
                result = subprocess.run(command + args, env=ENV, text=True, capture_output=True, timeout=15,
                                        input=sql if args[0] == "-f" else None)
                if not check:
                    return result
                assert result.returncode == 0, result.stderr
                return result.stdout.strip()

            assert query("select inet_server_addr() is null,current_setting('data_directory')") == f"t|{data}"
            query("""
                create role anon;
                create role authenticated;
                create role service_role bypassrls;
                create schema auth;
                create table auth.users(id uuid primary key,email text,created_at timestamptz default now(),
                    email_confirmed_at timestamptz,encrypted_password text);
                create table auth.identities(user_id uuid,provider text);
                create table auth.sessions(id uuid,user_id uuid,created_at timestamptz default clock_timestamp());
                create function auth.uid() returns uuid language sql stable as $$
                    select nullif(current_setting('request.jwt.claim.sub',true),'')::uuid
                $$;
                create function auth.jwt() returns jsonb language sql stable as $$
                    select coalesce(nullif(current_setting('request.jwt.claims',true),''),'{}')::jsonb
                $$;
                grant usage on schema auth to authenticated,anon;
                alter default privileges in schema public grant all on tables to authenticated,anon,service_role;
                alter default privileges in schema public grant execute on functions to authenticated,anon,service_role;
            """)
            for migration in sorted((ROOT / "supabase/migrations").glob("*.sql")):
                query(migration.read_text())
            assert query("select enabled or worker_digest is not null from pilot_private.inference_control") == "f"
            yield query
        finally:
            if (data / "postmaster.pid").exists():
                run("pg_ctl", "-D", str(data), "-w", "-m", "immediate", "stop")


@pytest.fixture(scope="module")
def db_cluster():
    with native_database() as query:
        yield query


def seed_database(query, worker=WORKER, *, include_anonymous_member=True):
    query("""truncate pilot_private.hosted_source_vectors,pilot_private.ai_runtime_egress,pilot_private.ai_runtime_policy,pilot_private.ai_runtime_source_grants,
        pilot_private.audience_policy_topics,pilot_private.claim_replacements,pilot_private.legacy_preview_tenants,pilot_private.student_eligibility,
          pilot_private.publication_origins,pilot_private.platform_command_keys,pilot_private.platform_application_notes,
          pilot_private.platform_audit,pilot_private.commercial_credit_events,pilot_private.subscription_versions,
          pilot_private.subscription_periods,pilot_private.legacy_pilot_access,pilot_private.final_answers,
          pilot_private.university_application_rates,pilot_private.mock_invitation_receipts,
          pilot_private.invitation_delivery,pilot_private.platform_onboarding_audit,pilot_private.onboarding_domain_challenges,
          pilot_private.onboarding_preview_usage,pilot_private.university_onboarding,pilot_private.university_applications,
          pilot_private.onboarding_mock_config,pilot_private.platform_owners,
          pilot_private.branding_state,pilot_private.branding_versions,pilot_private.branding_logos,
          pilot_private.student_registration_settings,pilot_private.student_registrations,
          pilot_private.student_verified_domains,pilot_private.student_invite_batches,pilot_private.student_usage_limits,
          pilot_private.announcement_drafts,pilot_private.announcement_versions,pilot_private.announcement_dismissals,
          pilot_private.academic_draft_scopes,pilot_private.academic_source_scopes,
          pilot_private.academic_profile_additional,pilot_private.academic_profiles,pilot_private.academic_suggestions,
          pilot_private.academic_keys,pilot_private.academic_codes,pilot_private.academic_entities,
          pilot_private.knowledge_versions,pilot_private.knowledge_downloads,pilot_private.knowledge_audit,
          pilot_private.knowledge_draft_files,pilot_private.knowledge_permissions,
          pilot_private.knowledge_upload_config,pilot_private.knowledge_drafts,pilot_private.analytics_permissions,
          pilot_private.dashboard_access,pilot_private.event_posters,public.pilot_event_audit,public.pilot_events,
          pilot_private.inference_dispatches,pilot_private.inference_requests,pilot_private.inference_keys,
          pilot_private.inference_student_limits,pilot_private.inference_university_limits,
          pilot_private.inference_operator,pilot_private.inference_limit_requests,
          public.pilot_saved_references,public.pilot_feedback,public.pilot_turn_citations,
          public.pilot_turns,public.pilot_conversations,public.pilot_source_chunks,
          public.pilot_source_versions,public.pilot_memberships,public.pilot_invitations,
          public.pilot_entitlements,public.pilot_universities""")
    query("update pilot_private.platform_student_capacity set rollout_student_cap=10")
    for university in FIXTURES["universities"]:
        uid = university["id"]
        query(f"insert into public.pilot_universities(id,slug,display_name) values "
              f"('{uid}',{literal(university['slug'])},{literal(university['display_name'])}); "
              f"insert into public.pilot_entitlements(university_id) values ('{uid}');"
              f"insert into pilot_private.legacy_pilot_access(university_id) values ('{uid}');")
        # Compatibility fixtures live only in this explicit legacy test collection.
        query(f"insert into pilot_private.legacy_preview_tenants values ('{uid}')")
        bundle = fixture_bundle(uid)
        query(f"insert into public.pilot_source_versions(university_id,document_id,version,bundle_sha256) values "
              f"('{uid}','{bundle.document_id}',{bundle.version},'{bundle.digest}');")
        for chunk in bundle.chunks:
            query(f"insert into public.pilot_source_chunks values "
                  f"('{uid}','{bundle.document_id}',{bundle.version},'{chunk.id}',{chunk.page})")
    for identity in IDENTITIES.values():
        uid = identity["id"]
        query(f"insert into auth.users(id,email,email_confirmed_at) values "
              f"('{uid}',{literal(identity['email'])},now()) on conflict do nothing")
        if "tenant" in identity and (include_anonymous_member or not identity.get("anonymous")):
            university = [CITY, MERANTI][identity["tenant"]]
            query(f"insert into public.pilot_memberships(university_id,user_id,role) "
                  f"values ('{university}','{uid}','{identity['role']}')")
    query(f"insert into pilot_private.inference_operator values ('{OPERATOR['id']}');"
          f"update pilot_private.inference_control set worker_digest=sha256(convert_to({literal(worker)},'UTF8')), "
          "enabled=true, student_daily=20, platform_daily=100, platform_rolling=1000, "
          "active_limit=3, waiting_limit=1, starts_per_minute=100, queue_seconds=8, lease_seconds=90;"
          "update pilot_private.inference_provider_limits set daily_requests=100,daily_tokens=1638400,reserved_tokens=16384;")
    return query


@pytest.fixture
def db(db_cluster):
    return seed_database(db_cluster)


def sql_response(query, identity, method, path, kwargs):
    """Replace the hosted HTTP transport only; execute actual auth.uid, queries and RPCs."""
    sql = ""
    if method == "GET":
        params = kwargs["params"]
        if path.endswith("/pilot_memberships"):
            university = params.get("university_id", "eq.")
            condition = (" and m.university_id=" + literal(university[3:])) if university[3:] else ""
            sql = ("select coalesce(jsonb_agg(jsonb_build_object('university_id',m.university_id,'role',m.role,"
                   "'pilot_universities',jsonb_build_object('slug',u.slug,'display_name',u.display_name))),'[]') "
                   "from public.pilot_memberships m join public.pilot_universities u on u.id=m.university_id "
                   f"where true {condition}")
        else:
            table = path.removeprefix("/rest/v1/")
            assert table in TABLES
            fields = params["select"]
            assert re.fullmatch(r"[a-z_0-9,]+", fields)
            filters = []
            for key, value in params.items():
                if key in {"select", "order", "limit"}:
                    continue
                assert re.fullmatch(r"[a-z_]+", key)
                op, value = value.split(".", 1)
                if op == "in":
                    if key == "conversation_id":
                        assert value.startswith("(") and value.endswith(")")
                        ids = [str(UUID(item)) for item in value[1:-1].split(",")]
                        assert 1 <= len(ids) <= 50
                        literals = ",".join(literal(item) for item in ids)
                        filters.append(f"{key} in ({literals})")
                    else:
                        assert re.fullmatch(r"\(\d+(,\d+)*\)", value)
                        filters.append(f"{key} in {value}")
                else:
                    assert op in {"eq", "lt"}
                    operation = "=" if op == "eq" else "<"
                    filters.append(f"{key}{operation}{literal(value)}")
            order = params.get("order", "")
            assert re.fullmatch(r"[a-z_.,]*", order)
            order = ",".join(key.replace(".", " ") for key in order.split(","))
            limit = f" limit {int(params['limit'])}" if "limit" in params else ""
            sql = (f"select coalesce(json_agg(r),'[]') from (select {fields} from public.{table} "
                   f"where {' and '.join(filters)}" + (f" order by {order}" if order else "") + f"{limit}) r")
    if method == "POST":
        name = path.removeprefix("/rest/v1/rpc/")
        assert name in RPC_ARGUMENTS
        body = kwargs["json"]
        args = ",".join(f"{literal(json.dumps(body[key]) if kind == 'jsonb' and body[key] is not None else body[key])}::{kind}"
                        for key, kind in RPC_ARGUMENTS[name])
        sql = f"select public.{name}({args})"
    assert sql
    return json.loads(query(claims(identity, sql)))


@pytest.fixture
def client(db, monkeypatch):
    monkeypatch.setenv("SUPABASE_URL", "http://127.0.0.1:9")
    monkeypatch.setenv("SUPABASE_PUBLISHABLE_KEY", "synthetic-not-a-key")
    monkeypatch.setenv("PILOT_TENANT_CHAT_ENABLED", "true")
    monkeypatch.setenv("PILOT_USAGE_WORKER_SECRET", WORKER)
    monkeypatch.delenv("PILOT_PROVIDER_MODE", raising=False)
    monkeypatch.delenv("PILOT_ALLOW_LIVE_PROVIDERS", raising=False)

    def local_request(method, url, *, headers, **kwargs):
        assert url.startswith("http://127.0.0.1:9/")
        assert kwargs["allow_redirects"] is False
        path = url.removeprefix("http://127.0.0.1:9")
        identity = IDENTITIES.get(headers["Authorization"].removeprefix("Bearer "))
        if not identity:
            return SimpleNamespace(status_code=401)
        if path == "/auth/v1/user":
            data = {"id": identity["id"], "is_anonymous": identity.get("anonymous", False)}
        else:
            data = sql_response(db, identity, method, path, kwargs)
        return SimpleNamespace(status_code=200, json=lambda: data, content=b"{}")

    monkeypatch.setattr("university_api.private_chats.requests.request", local_request)
    with ChatServer(0) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()

        def request(path, account="city", body=None, *, headers=None, method=None):
            auth = {"Authorization": "Bearer " + account} if account is not None else {}
            all_headers = {"Content-Type": "application/json", **auth, **(headers or {})}
            connection = HTTPConnection("127.0.0.1", server.server_port, timeout=45)
            try:
                connection.request(method or ("GET" if body is None else "POST"), path,
                                   json.dumps(body) if body is not None else None, all_headers)
                response = connection.getresponse()
                content = response.read()
                data = json.loads(content) if content and response.getheader("Content-Type", "").startswith("application/json") else content
                return response.status, data, dict(response.getheaders())
            finally:
                connection.close()

        try:
            yield request, server
        finally:
            server.shutdown()
            thread.join(timeout=5)


def chat(send, tenant=CITY, account="city", key=None, **fields):
    return send(ROOT_ROUTE + tenant + "/chat", account, {"question": QUESTION, **fields},
                headers={"Idempotency-Key": key or str(uuid4())})


def traced(mock, calls):
    def record(payload):
        calls.append(payload)
        return mock(payload)
    return record


def test_demo_two_tenants_withdrawal_citations_pdf_history_and_blocked_cross_access(client):
    send, server = client
    tenant_index.cache_clear()
    drafts, reviews = [], []
    server.pilot_providers = traced(exact_mock, drafts), traced(exact_mock, reviews)
    assert send("/health")[0] == 200 and send("/api/chat/options")[0] == 200
    for tenant, account, other_tenant, other_account, day in [
        (CITY, "city", MERANTI, "meranti", 14), (MERANTI, "meranti", CITY, "city", 7),
    ]:
        before = tenant_index.cache_info().misses
        status, answer, headers = chat(send, tenant, account)
        assert status == 200 and headers["Cache-Control"] == "no-store" and answer["review"] == "reviewed"
        assert f"day {day}" in answer["text"] and "approves in writing" in answer["text"]
        assert tenant_index.cache_info().misses == before + 1
        assert answer["sources"][0]["university_id"] == tenant
        info = answer["sources"][0]
        assert all(p["evidence"][0]["source_id"] == info["id"] for p in (drafts[-1], reviews[-1]))
        assert all(f"day {day}" in p["evidence"][0]["text"] for p in (drafts[-1], reviews[-1]))
        assert "question" not in reviews[-1]
        assert send(info["source_url"], account)[1] == info
        result, pdf, pdf_headers = send(info["pdf_url"], account)
        assert result == 200 and pdf_headers["Cache-Control"] == "private, no-store"
        assert f"day {day}" in PdfReader(BytesIO(pdf)).pages[0].extract_text()
        result, partial, ranges = send(info["pdf_url"], account, headers={"Range": "bytes=0-7"})
        assert result == 206 and partial == b"%PDF-1.4" and ranges["Content-Range"].startswith("bytes 0-7/")
        assert send(info["pdf_url"], account, headers={"Range": "bytes=999999-"}, method="HEAD")[0] == 416
        assert send(info["pdf_url"], other_account, headers={"Range": "bytes=0-7"})[0] == 403
        assert send(info["pdf_url"].replace(tenant, other_tenant), other_account)[0] == 404
        assert send(info["source_url"].replace(tenant, other_tenant), other_account)[0] == 404
        history = ROOT_ROUTE + tenant + "/conversations/" + answer["conversation_id"]
        assert send(history, account)[1]["turns"][0]["answer"]["sources"] == [info]
        assert send(history, other_account)[0] == 403
        assert send(history.replace(tenant, other_tenant), other_account)[0] == 404
        print(f"{account}: teaching day {day}; review verified; PDF range 206; cross-tenant access blocked")
    unsupported = lambda payload: {"claims": [{"source_id": payload["evidence"][0]["source_id"], "text": "Unsupported day 99"}]}
    server.pilot_providers = exact_mock, unsupported
    _, answer, _ = chat(send)
    assert answer["status"] == "unverified" and answer["sources"] == [] and "99" not in answer["text"]
    print("Reviewer-proposed day 99 rejected by the final verifier")


def test_private_feedback_references_and_anonymous_access(client, db):
    send, _ = client
    _, answer, _ = chat(send)
    source, conversation = answer["sources"][0], answer["conversation_id"]
    assert chat(send, CITY, None)[0] == 401 and chat(send, CITY, "guest")[0] == 403
    assert send(ROOT_ROUTE + "invalid/chat", "city", {"question": QUESTION})[0] == 400
    assert chat(send, conversation_id="invalid")[0] == 400
    assert chat(send, conversation_id=str(MERANTI))[0] == 404
    feedback = ROOT_ROUTE + CITY + f"/conversations/{conversation}/feedback"
    assert send(feedback, "city-admin", {"turn": 1, "vote": 1})[0] == 404
    assert send(feedback, "city", {"turn": 1, "vote": 1})[0] == 200
    references = ROOT_ROUTE + CITY + "/saved-references"
    assert send(references + "/" + source["id"], "city", {"saved": True})[0] == 200
    assert send(references, "city")[1]["sources"] == [source]
    assert send(references, "city-admin")[1]["sources"] == []
    assert db(claims(CITY_ADMIN, "select count(*) from public.pilot_feedback")) == "0"
    assert db(claims(CITY_ADMIN, "select count(*) from public.pilot_turns")) == "0"
    assert db(claims(MERANTI_STUDENT, f"select count(*) from public.pilot_source_chunks where university_id='{CITY}'")) == "0"
    assert send(references + "/" + source["id"], "city", {"saved": False})[0] == 200
    assert send(references, "city")[1]["sources"] == []


@pytest.mark.parametrize("user,source", [(CITY_STUDENT, CITY), (MERANTI_STUDENT, MERANTI)])
def test_direct_database_grants_and_foreign_citation_denied(db, user, source):
    other = MERANTI if source == CITY else CITY
    wrong = fixture_bundle(other).chunks[0].id
    for role in ("anon", "service_role"):
        assert db(f"set role {role}; select * from public.pilot_source_versions", check=False).returncode
    assert db(claims(user, "update public.pilot_source_versions set withdrawn_at=now()"), check=False).returncode
    assert db(claims(user, f"select count(*) from public.pilot_source_versions where university_id='{other}'")) == "0"
    unsigned_append = db(claims(user, f"select pilot_private.pilot_append_turn('{source}','{CITY}',0,'synthetic question','en',"
                                        f"'answered',array['{wrong}']::uuid[],array['{wrong}']::uuid[])"), check=False)
    assert unsigned_append.returncode and "permission denied" in unsigned_append.stderr
    assert db("select to_regprocedure('public.pilot_append_turn(uuid,uuid,integer,text,text,text,uuid[],uuid[])') is null") == "t"
    assert db("select count(*) from public.pilot_conversations") == "0"


@pytest.mark.parametrize("stage", ["groq", "gemini"])
@pytest.mark.parametrize("change", ["withdraw", "revoke"])
def test_access_changed_during_inference(client, db, stage, change):
    send, server = client
    calls = []

    def interrupted(payload):
        if change == "withdraw":
            db(f"update public.pilot_source_versions set withdrawn_at=clock_timestamp() where university_id='{CITY}'")
        else:
            db(f"update public.pilot_memberships set status='revoked',revoked_at=clock_timestamp() "
               f"where university_id='{CITY}' and user_id='{CITY_STUDENT['id']}'")
        return exact_mock(payload)

    provider, review = ((interrupted, exact_mock) if stage == "groq" else (exact_mock, interrupted))
    server.pilot_providers = provider, traced(review, calls)
    status, answer, _ = chat(send)
    assert status == (409 if change == "withdraw" else 403)
    assert answer["sources"] == []
    assert len(calls) == (1 if stage == "gemini" else 0)
    assert db("select count(*) from public.pilot_turns") == "0"


def test_withdrawal_hides_old_text_saved_citation_pdf_and_cached_index(client, db):
    send, _ = client
    _, answer, _ = chat(send)
    source = answer["sources"][0]
    history_url = ROOT_ROUTE + CITY + "/conversations/" + answer["conversation_id"]
    references = ROOT_ROUTE + CITY + "/saved-references"
    assert send(references + "/" + source["id"], "city", {"saved": True})[0] == 200
    db(f"update public.pilot_source_versions set withdrawn_at=clock_timestamp() where university_id='{CITY}'")
    assert send(source["source_url"])[0] == send(source["pdf_url"])[0] == 404
    assert send(references)[1] == {"sources": []}
    old = send(history_url)[1]["turns"][0]["answer"]
    assert old["status"] == "missing_evidence" and old["sources"] == [] and "day 14" not in old["text"]
    assert chat(send)[1]["status"] == "missing_evidence"
    assert chat(send, MERANTI, "meranti")[1]["status"] == "answered"


@pytest.mark.parametrize("question,language,proof", [
    (QUESTION, "en", "approves in writing"),
    ("متى يمكنني الانسحاب من المقرر؟", "ar", "كتابةً"),
    ("Bilakah saya boleh menarik diri daripada subjek?", "ms", "secara bertulis"),
    ("我什么时候可以退课？", "zh", "书面批准"),
    ("Can I withdraw dari subjek? متى؟", "ar", "كتابةً"),
])
def test_multilingual_source_fidelity(client, question, language, proof):
    send, _ = client
    status, answer, _ = chat(send, question=question)
    assert status == 200 and answer["language"] == language
    assert proof in answer["text"] and "14" in answer["text"]
    assert "day 14" in answer["sources"][0]["quote"]
    _, followup, _ = chat(send, question="What about the deadline?", conversation_id=answer["conversation_id"],
                          language=language)
    assert followup["text"] == answer["text"]


def test_groq_and_gemini_timeout_and_required_optional_behavior(client, db, monkeypatch):
    send, server = client

    def timeout(_):
        raise ProviderFailure("provider_timeout")

    server.pilot_providers = timeout, exact_mock
    status, payload, _ = chat(send)
    assert status == 504 and payload["code"] == "provider_timeout" and payload["sources"] == []
    server.pilot_providers = exact_mock, timeout
    assert chat(send)[1]["code"] == "required_review_unavailable"
    assert db("select count(*) from public.pilot_turns") == "0"
    monkeypatch.setenv("PILOT_REVIEW_SAMPLE_PERCENT", "100")
    _, low_risk, _ = chat(send, question=LIBRARY)
    assert low_risk["status"] == "answered" and low_risk["review"] == "optional_review_unavailable"
    assert "North Hall" in low_risk["text"]
    server.pilot_providers = None
    monkeypatch.setenv("PILOT_PROVIDER_MODE", "live")
    assert chat(send)[1]["code"] == "provider_configuration"


def test_no_evidence_no_provider_and_readiness_rejects_hosted_database(client, monkeypatch):
    send, server = client
    calls = []
    server.pilot_providers = traced(exact_mock, calls), traced(exact_mock, calls)
    assert chat(send, question="What scholarship can I claim?")[1]["status"] == "missing_evidence"
    assert calls == []
    monkeypatch.setenv("SUPABASE_URL", "https://example.invalid")
    assert chat(send)[1]["code"] == "local_only"
    assert calls == []


def test_concurrent_revision_writes_have_one_winner(client, db):
    send, server = client
    _, answer, _ = chat(send, question=LIBRARY)
    conversation = answer["conversation_id"]
    barrier = Barrier(2)

    def simultaneous(payload):
        barrier.wait(timeout=12)
        return exact_mock(payload)

    server.pilot_providers = simultaneous, exact_mock
    with ThreadPoolExecutor(max_workers=2) as pool:
        receipts = [pool.submit(chat, send, question=LIBRARY, conversation_id=conversation) for _ in range(2)]
        results = [receipt.result(timeout=30) for receipt in receipts]
    assert sorted(result[0] for result in results) == [200, 409]
    assert db(f"select count(*) from public.pilot_turns where conversation_id='{conversation}'") == "2"
    assert db(f"select revision from public.pilot_conversations where id='{conversation}'") == "2"


def test_conflicting_sources_abstain_even_when_reviewer_agrees(client, db, monkeypatch, tmp_path):
    from university_api import tenant_corpus

    send, server = client
    definitions = json.loads(tenant_corpus.BUNDLES.read_text())
    item = definitions[CITY]
    for index, chunk in enumerate(item["chunks"], 1):
        chunk["id"] = f"42001000-0000-4000-8000-{index:012d}"
    original = item["chunks"][0]
    conflict_id = "42001000-0000-4000-8000-000000000003"
    item["version"] = 2
    item["chunks"].append({**original, "id": conflict_id, "page": 2,
                           "text": {key: text.replace("14", "19") for key, text in original["text"].items()}})
    alternate = tmp_path / "conflict.json"
    alternate.write_text(json.dumps(definitions))
    monkeypatch.setattr(tenant_corpus, "BUNDLES", alternate)
    bundle = fixture_bundle(CITY)
    db(f"update public.pilot_source_versions set withdrawn_at=clock_timestamp() where university_id='{CITY}'; "
       f"insert into public.pilot_source_versions(university_id,document_id,version,bundle_sha256) values "
       f"('{CITY}','{bundle.document_id}',2,'{bundle.digest}');")
    for chunk in bundle.chunks:
        db(f"insert into public.pilot_source_chunks values ('{CITY}','{bundle.document_id}',2,'{chunk.id}',{chunk.page})")
    calls = []
    server.pilot_providers = traced(exact_mock, calls), traced(exact_mock, calls)
    code, data, _ = chat(send)
    assert code == 200 and data["status"] == "source_conflict" and data["sources"] == []
    assert len(calls) == 1 and "question" not in calls[0]


def test_integrity_mismatch_never_reaches_ai_or_pdf(client, db, monkeypatch, tmp_path):
    from university_api import tenant_corpus

    send, server = client
    valid, answer, _ = chat(send)
    assert valid == 200
    definitions = json.loads(tenant_corpus.BUNDLES.read_text())
    definitions[CITY]["chunks"][0]["text"]["en"] += " Tampered fixture."
    alternate = tmp_path / "tampered.json"
    alternate.write_text(json.dumps(definitions))
    monkeypatch.setattr(tenant_corpus, "BUNDLES", alternate)
    calls = []
    server.pilot_providers = traced(exact_mock, calls), traced(exact_mock, calls)
    assert chat(send)[1]["code"] == "corpus_unavailable"
    assert send(answer["sources"][0]["pdf_url"])[0] == 503
    assert not calls

def test_published_bundle_and_chunk_bindings_are_immutable(db):
    changed = db(f"update public.pilot_source_versions set bundle_sha256=repeat('0',64) "
                 f"where university_id='{CITY}'", check=False)
    assert changed.returncode and "immutable" in changed.stderr
    changed = db(f"update public.pilot_source_chunks set pdf_page=99 where university_id='{CITY}'", check=False)
    assert changed.returncode and "immutable" in changed.stderr
    db(f"update public.pilot_source_versions set withdrawn_at=clock_timestamp() where university_id='{CITY}'")
    changed = db(f"update public.pilot_source_versions set withdrawn_at=null where university_id='{CITY}'", check=False)
    assert changed.returncode and "immutable" in changed.stderr


def test_successive_followups_keep_topic_but_unsupported_turns_break_context(client):
    send, _ = client
    _, response, _ = chat(send)
    conversation = response["conversation_id"]
    _, first, _ = chat(send, question="What about the deadline?", conversation_id=conversation)
    assert first["text"] == response["text"]
    _, second, _ = chat(send, question="And what if I need permission?", conversation_id=conversation)
    assert second["text"] == response["text"]
    _, unsupported, _ = chat(send, question="Can I claim a scholarship?", conversation_id=conversation)
    assert unsupported["status"] == "missing_evidence"
    _, third, _ = chat(send, question="What about the deadline?", conversation_id=conversation)
    assert third["status"] == "missing_evidence" and third["sources"] == []

def test_student_can_delete_only_own_confirmed_chat_without_resetting_usage(client, db):
    send, server = client
    server.pilot_providers = exact_mock, exact_mock
    status, answer, _ = chat(send)
    assert status == 200 and answer["status"] == "answered"
    path = ROOT_ROUTE + CITY + "/conversations/" + answer["conversation_id"]
    snapshot = "select coalesce(jsonb_agg(to_jsonb(r) order by id),'[]') from pilot_private.inference_requests r"
    before = db(snapshot)
    assert send(path + "/delete", "city-admin", {"confirm": True})[0] == 403
    assert send(path + "/delete", "city", {"confirm": False})[0] == 400
    assert send(path, "city")[0] == 200
    assert send(path + "/delete", "city", {"confirm": True})[:2] == (200, {"deleted": answer["conversation_id"]})
    assert send(path, "city")[0] == 404
    assert send(path + "/delete", "city", {"confirm": True})[0] == 404
    assert db(snapshot) == before


def test_history_list_includes_only_owners_original_first_question(client):
    send, server = client
    server.pilot_providers = exact_mock, exact_mock
    first = "Can I enter the exam room 15 minutes late?"
    later = "How long can a student arrive late for the exam?"
    status, answer, _ = chat(send, question=first)
    assert status == 200
    conversation = answer["conversation_id"]
    assert chat(send, question=later, conversation_id=conversation)[0] == 200
    url = ROOT_ROUTE + CITY + "/conversations"
    owner = send(url, "city")
    assert owner[0] == 200
    item = next(item for item in owner[1]["conversations"] if item["id"] == conversation)
    assert item["opening_question"] == first
    assert send(url, "city-admin")[1]["conversations"] == []
    assert send(url, "meranti")[0] == 403
