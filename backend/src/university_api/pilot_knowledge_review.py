"""Local preparation and conservative passage comparison for reviewed knowledge."""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from hashlib import sha256
import json
import os
import re
from threading import BoundedSemaphore, Lock
from time import monotonic
from uuid import UUID, uuid5
from zoneinfo import ZoneInfo

from university_api.hybrid_retrieval import HybridRetriever
from university_api.pilot_access import PilotError
from university_api.pilot_claims import amount_anchored_paraphrase, distinct_passages, statement_units, semantic_pairs
from university_api.tenant_corpus import fixture_bundle, search_terms
from university_api.pilot_academic import overlaps

TIMEZONE = ZoneInfo("Asia/Kuala_Lumpur")
INDEX_SLOTS = BoundedSemaphore(1)
_REVIEW_WORKER = ThreadPoolExecutor(max_workers=1, thread_name_prefix="publication-review")
_REVIEW_LOCK = Lock()
_REVIEW_JOB = None
_REVIEW_TTL = 300
MAX_PASSAGE = 1350
QUANTITIES = re.compile(r"\b\d+(?:[.,:/-]\d+)*\b")
POLARITY = re.compile(r"\b(?:not|never|prohibited|optional|mandatory|required|must|may|cannot|allowed)\b", re.I)


def invalid(message, code="invalid_input", status=400):
    return PilotError(status, code, message)


def revision(value):
    if type(value) is not int or not 1 <= value <= 2147483647:
        raise invalid("Provide the current draft revision.")
    return value


def reason(value, *, required=False):
    if value is None and not required:
        return None
    if not isinstance(value, str) or not 1 <= len(value.strip()) <= 1000 or "\0" in value:
        raise invalid("Provide a reason of up to 1,000 characters.")
    try:
        value.encode("utf-8")
    except UnicodeError:
        raise invalid("The reason has invalid text encoding.") from None
    return value.strip()


def timestamp(value):
    if value in (None, ""):
        return None
    if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(?::\d{2})?", value):
        raise invalid("Enter a local date and time in Asia/Kuala_Lumpur.")
    try:
        return datetime.fromisoformat(value).replace(tzinfo=TIMEZONE).isoformat()
    except ValueError:
        raise invalid("Enter a valid university date and time.") from None


def publication_units(draft):
    if draft["kind"] in ("pdf", "image") and (draft["file"] or {}).get("extraction") != "extracted":
        raise invalid("Complete and review the missing text before publication.", "knowledge_ocr_pending", 409)
    pages = draft["file"]["pages"] if draft["kind"] in ("pdf", "image") else [{"page": 1, "text": draft["body"]}]
    ready = []
    namespace = UUID(draft["id"])
    for page in pages:
        # Keep contiguous sentences together where possible so qualifications
        # are available to the verifier. Chunks never cross PDF page bounds.
        for paragraph in re.split(r"\n\s*\n", page["text"].strip()):
            buffer = ""
            sentences = re.split(r"(?<=[.!?。！？])\s+", paragraph.strip())
            # Extracted tables and numbered lists may contain no punctuation.
            # Retain their original line boundaries and still cap every passage.
            units = []
            for sentence in sentences:
                if len(sentence) <= MAX_PASSAGE:
                    units.append((sentence, False))
                    continue
                if draft["kind"] != "pdf":
                    raise invalid("A passage is too long to verify. Break it into complete statements before publishing.")
                # Older extracts normalized line breaks, especially in contents
                # tables. Preserve every word and its page, but never offer a
                # partial row or paragraph as a replaceable individual claim.
                for line in sentence.splitlines():
                    fragment = ""
                    for word in line.split():
                        if len(word) > MAX_PASSAGE:
                            raise invalid("A PDF token is too long. Review and correct that page before publishing.")
                        if fragment and len(fragment) + 1 + len(word) > MAX_PASSAGE:
                            units.append((fragment, True))
                            fragment = ""
                        fragment = (fragment + " " + word).strip()
                    if fragment:
                        units.append((fragment, True))
            fragmented = False
            for sentence, partial in units:
                if buffer and len(buffer) + len(sentence) + 1 > MAX_PASSAGE:
                    ready.append((page["page"], buffer, fragmented))
                    buffer, fragmented = "", False
                if sentence:
                    buffer = (buffer + " " + sentence).strip()
                    fragmented |= partial
            if buffer:
                ready.append((page["page"], buffer, fragmented))
    if not 1 <= len(ready) <= (2000 if draft["kind"] == "pdf" else 350):
        raise invalid("The source exceeds the reviewable passage limit.")
    return [{"id": str(uuid5(namespace, f"{draft['revision']}:{sequence}:{page}:{text}")),
             "page": page, "text": text, **({"fragmented": True} if partial else {})}
            for sequence, (page, text, partial) in enumerate(ready)]


def existing_units(university, corpus, *, allow_legacy=False):
    for row in corpus:
        if row["manifest"] is not None:
            if sha256(row["manifest"].encode()).hexdigest() != row["digest"]:
                raise invalid("The registered source could not be verified.", "corpus_unavailable", 503)
            value = json.loads(row["manifest"])
            title, chunks = value["title"], value["chunks"]
        elif not allow_legacy:
            raise invalid("An admitted source has no verified publication manifest.", "corpus_unavailable", 503)
        elif row["event_quote"] and row["event_source"]:
            if sha256(row["event_quote"].encode()).hexdigest() != row["digest"]:
                raise invalid("The registered event could not be verified.", "corpus_unavailable", 503)
            title = row["event_title"]
            chunks = [{"id": row["event_source"], "page": 1, "text": row["event_quote"]}]
        else:
            try:
                fixture = fixture_bundle(university)
            except KeyError:
                raise invalid("A registered source is unavailable for comparison.", "corpus_unavailable", 503) from None
            if (row["id"], row["version"], row["digest"]) != (fixture.document_id, fixture.version, fixture.digest):
                raise invalid("A registered source is unavailable for comparison.", "corpus_unavailable", 503)
            title = "University handbook"
            chunks = [{"id": chunk.id, "page": chunk.page, "text": chunk.wording("en")} for chunk in fixture.chunks]
        for chunk in chunks:
            yield {**chunk, "effective_at": row.get("effective_at"), "expires_at": row.get("expires_at"), "title": title, "source_id": row["id"], "version": row["version"]}


def normal(text):
    return " ".join(re.findall(r"\w+", text.casefold()))


def compare(left, right, left_terms, right_terms):
    if normal(left) == normal(right):
        return "potential_duplicate"
    overlap = len(left_terms & right_terms)
    if overlap < 3 or overlap / max(len(left_terms), len(right_terms), 1) < .62:
        return None
    if QUANTITIES.findall(left) != QUANTITIES.findall(right):
        return "different_amount_or_date"
    if {word.casefold() for word in POLARITY.findall(left)} != {word.casefold() for word in POLARITY.findall(right)}:
        return "different_requirement"
    return "overlapping_rule"


def publication_plan(store, draft, *, scope=None, bounded=False):
    scope = scope if scope is not None else store.rpc("pilot_academic_comparison", store.university, p_draft=draft["id"])
    if scope["draft"] is None:
        raise invalid("Confirm the academic scope before reviewing publication.", "academic_scope_required", 409)
    chunks = publication_units(draft)
    if not scope.get("legacy_preview", False):
        chunks = statement_units(chunks, draft)
        if not 1 <= len(chunks) <= 2000:
            raise invalid("Provide no more than 2,000 reviewable statements per version.")
    existing = list(existing_units(store.university, draft["corpus"], allow_legacy=scope.get("legacy_preview") is True))
    flags = []
    scopes = {(row["id"], row["version"]): row["targets"] for row in scope["published"]}
    audiences = {(row["id"], row["version"]): row.get("student_audience", "all") for row in scope["published"]}
    draft_audience = scope.get("student_audience", "all")
    comparisons = [
        (old, search_terms(old["text"])) for old in existing if old["source_id"] != draft["source_id"]
        and (draft_audience == "all" or audiences.get((old["source_id"], old["version"]), "all") in ("all", draft_audience))
        and overlaps(scope["draft"], scopes.get((old["source_id"], old["version"]), []), scope["entities"])
    ]
    try:
        candidates = {} if scope.get("legacy_preview", False) else semantic_pairs(
            store.university, chunks, [row for row, _ in comparisons], **({"bounded": True} if bounded else {}),
        )
    except (OSError, RuntimeError, ValueError, ImportError):
        raise invalid("The offline comparison model is unavailable. Review cannot proceed.", "knowledge_index_failed", 503) from None
    for i, candidate in enumerate(chunks):
        terms = search_terms(candidate["text"])
        for j, (old, old_terms) in enumerate(comparisons):
            flag = compare(candidate["text"], old["text"], terms, old_terms)
            similarity = candidates.get((i, j))
            if not flag and similarity is not None:
                if amount_anchored_paraphrase(candidate["text"], old["text"], similarity):
                    flag = "possible_paraphrase"
                elif QUANTITIES.findall(candidate["text"]) != QUANTITIES.findall(old["text"]):
                    flag = "possible_changed_quantity"
                elif bool(re.search(r"\b(not|never|prohibited|forbidden|cannot)\b", candidate["text"], re.I)) != bool(
                      re.search(r"\b(not|never|prohibited|forbidden|cannot)\b", old["text"], re.I)):
                    flag = "possible_changed_requirement"
                else:
                    flag = "possible_paraphrase" if similarity >= .86 else "related_statement_for_review"
            if not flag:
                continue
            old_scope = scopes.get((old["source_id"], old["version"]), [])
            old_audience = audiences.get((old["source_id"], old["version"]), "all")
            flags.append({"type": flag, "source_claim": old["id"], "proposed_claim": candidate["id"],
                          "can_supersede": bool(old.get("statement") and candidate.get("statement")
                              and len(distinct_passages(old["text"])) == 1 and old_scope == scope["draft"] and old_audience == draft_audience),
                          "student_audience": old_audience, "academic_targets": old_scope,
                          "effective_at": old.get("effective_at"), "expires_at": old.get("expires_at"), "proposed_page": candidate["page"], "proposed_text": candidate["text"],
                          "source_id": old["source_id"], "source_title": old["title"], "source_version": old["version"],
                          "source_page": old["page"], "source_text": old["text"]})
            if len(flags) > 70:
                raise invalid("Too many overlapping passages. Review a smaller source before publishing.")
    manifest = json.dumps({"title": draft["title"], "kind": draft["kind"], "chunks": chunks},
                          ensure_ascii=False, separators=(",", ":"), sort_keys=True)
    fingerprint = sha256((draft["snapshot"] + manifest + json.dumps([scope["draft"], flags], sort_keys=True)).encode()).hexdigest()
    owner_tenant = None if scope.get("legacy_preview") is True else store.university
    return manifest, fingerprint, flags, existing, owner_tenant


def hosted_review(store, draft):
    """Poll one comparison, after reading the caller's fresh authorized snapshot.

    No account, session, or API secret enters the worker. The exact corpus,
    draft revision and complete academic-scope snapshot bind its result.
    """
    from types import SimpleNamespace

    global _REVIEW_JOB
    scope = store.rpc("pilot_academic_comparison", store.university, p_draft=draft["id"])
    if scope["draft"] is None:
        raise invalid("Confirm the academic scope before reviewing publication.", "academic_scope_required", 409)
    if draft["status"] not in {"in_review", "approved"}:
        raise invalid("Submit the current draft before reviewing publication.", "knowledge_changed", 409)
    scope_hash = sha256(json.dumps(scope, sort_keys=True).encode()).hexdigest()
    key = (store.university, draft["id"], draft["revision"], draft["snapshot"], scope_hash)
    with _REVIEW_LOCK:
        now = monotonic()
        if _REVIEW_JOB:
            previous, job, deadline = _REVIEW_JOB
            if previous == key and (not job.done() or now < deadline):
                if not job.done():
                    return None
                return job.result()
            if not job.done():
                return None  # Do not queue more heavy work against the same RAM.
        worker_context = SimpleNamespace(university=store.university)
        job = _REVIEW_WORKER.submit(publication_plan, worker_context, draft, scope=scope, bounded=True)
        _REVIEW_JOB = (key, job, now + _REVIEW_TTL)
    return None


def validate_hosted_new_index(manifest, owner_tenant):
    """Check just the new search views before publishing.

    Current registered sources have already passed ingest checks. The normal
    student warmup prepares the complete newly authorized index after commit.
    """
    from university_api.onnx_retrieval import publication_vectors
    from university_api.hybrid_retrieval import search_views

    if not INDEX_SLOTS.acquire(blocking=False):
        raise invalid("Another local index is being prepared. Try again.", "knowledge_index_failed", 503)
    try:
        data = json.loads(manifest)
        rows = [(row["id"], text) for row in data["chunks"] for text in search_views(
            {"id":row["id"], "title":data["title"], "quote":row["text"], "pdf_page":row["page"], "kind":"passage"}
        )]
        vectors = publication_vectors(owner_tenant, rows)
        import numpy as np
        if len(vectors) != len(rows) or vectors.shape[1] != 384 or not np.isfinite(vectors).all():
            raise ValueError("Invalid new source embeddings.")
    except (OSError, RuntimeError, ValueError, LookupError):
        raise invalid("The new source could not be indexed. The existing version is still in use.",
                      "knowledge_index_failed", 503) from None
    finally:
        INDEX_SLOTS.release()


def prepare_index(manifest, existing, source_id, owner_tenant=None):
    data = json.loads(manifest)
    units = [
        {"id": part["id"], "title": part["title"], "quote": part["text"], "pdf_page": part["page"], "kind": "passage"}
        for part in existing if part["source_id"] != source_id
    ] + [
        {"id": part["id"], "title": data["title"], "quote": part["text"], "pdf_page": part["page"], "kind": "passage"}
        for part in data["chunks"]
    ]
    if not INDEX_SLOTS.acquire(blocking=False):
        raise invalid("Another local index is being prepared. Try again.", "knowledge_index_failed", 503)
    try:
        HybridRetriever.from_units(units, owner_tenant=owner_tenant)
    except (OSError, RuntimeError, ValueError, LookupError):
        raise invalid("The search index could not be prepared. The existing version is still in use.",
                      "knowledge_index_failed", 503) from None
    finally:
        INDEX_SLOTS.release()


def publish(store, draft_id, body):
    required = {"revision", "effective", "expires", "fingerprint", "override_reason", "confirm"}
    if (set(body) - {"replacements", "allow_original"} != required or body["confirm"] is not True
            or type(body.get("allow_original", False)) is not bool):
        raise invalid("Provide the reviewed publication plan and validity dates.")
    expected = revision(body["revision"])
    effective, expires = timestamp(body["effective"]), timestamp(body["expires"])
    info = store.rpc("pilot_knowledge_workflow", store.university, p_id=None)
    if not info["permissions"]["knowledge_publish"]:
        raise invalid("Publication permission is required.", "forbidden", 403)
    draft = store.rpc("pilot_knowledge_workflow", store.university, p_id=draft_id)
    if draft["status"] != "approved" or draft["revision"] != expected:
        raise invalid("Approve the current draft before publishing.", "knowledge_changed", 409)
    open_original = body.get("allow_original") is True
    if open_original and (draft["kind"] not in {"image", "pdf"} or not info["permissions"].get("knowledge_download")):
        raise invalid("Original-file viewing permission is required.", "forbidden", 403)
    hosted = os.getenv("PILOT_HOSTED_ENABLED") == "true"
    plan = hosted_review(store, draft) if hosted else publication_plan(store, draft)
    if plan is None:
        raise invalid("The publication review is still preparing. Refresh it before publishing.",
                      "knowledge_review_preparing", 409)
    manifest, fingerprint, cached_flags, existing, owner_tenant = plan
    flags = [dict(flag) for flag in cached_flags]  # Never mutate the shared review result.
    if body["fingerprint"] != fingerprint:
        raise invalid("Sources changed. Recheck publication conflicts.", "knowledge_changed", 409)
    if flags and not body["override_reason"]:
        raise invalid("Resolve flagged conflicts or provide an authorized override reason.", "knowledge_conflict", 409)
    choices = body.get("replacements", [])
    if not isinstance(choices, list) or len(choices) > 70:
        raise invalid("Check the selected statements.")
    available = {(flag["source_claim"], flag["proposed_claim"]): flag for flag in flags if flag["can_supersede"]}
    replaced = set()
    for choice in choices:
        if not isinstance(choice, dict) or set(choice) != {"previous","replacement"} or not all(
                isinstance(item, str) for item in choice.values()):
            raise invalid("Check the selected statements.")
        key = (choice["previous"], choice["replacement"])
        if key not in available or key[0] in replaced:
            raise invalid("Recheck the exact source, version and scope of each replacement.")
        available[key]["resolution"] = "supersede"
        replaced.add(key[0])
    override = reason(body["override_reason"] or None, required=bool(flags))
    if flags and not info["permissions"]["knowledge_override"]:
        raise invalid("Override permission is required.", "forbidden", 403)
    worker = os.getenv("PILOT_KNOWLEDGE_UPLOAD_SECRET", "")
    if not 24 <= len(worker) <= 128:
        raise invalid("Validated publication is unavailable.", "knowledge_index_failed", 503)
    if hosted and owner_tenant:
        validate_hosted_new_index(manifest, owner_tenant)
    else:
        prepare_index(manifest, existing, draft["source_id"], owner_tenant)
    return store.rpc("pilot_knowledge_publish_with_original" if open_original else "pilot_knowledge_publish", store.university, p_id=draft_id, p_revision=expected,
                     p_effective=effective, p_expires=expires, p_snapshot=draft["snapshot"], p_manifest=manifest,
                     p_conflicts=flags, p_override=override, p_worker=worker)
