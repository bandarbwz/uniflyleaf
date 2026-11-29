"""Verified, revision-bound pilot corpora. Only synthetic local bundles are registered."""

from collections import OrderedDict
from dataclasses import dataclass
from functools import lru_cache
from hashlib import sha256
import json
from pathlib import Path
import re
from textwrap import wrap
from threading import Lock

from university_api.hybrid_retrieval import HybridRetriever, terms as hybrid_terms
from university_api.pilot_access import PilotError
from university_api.pilot_attendance import attendance_evidence, attendance_relation
from university_api.pilot_procedure import procedure_evidence, procedure_request, registration_window, window_evidence
from university_api.pilot_intent import FOLLOWUP_ALIASES, academic_intents, normalize, original_language, search_aliases
from university_api.pilot_question_intent import policy_operation_view, source_question
from university_api.pilot_policy_language import canonical_policy_query, defines_subject, definition_subject
from university_api.stage_timing import stage

BUNDLES = Path(__file__).resolve().parents[3] / "data/knowledge/pilot-synthetic.json"
LANGUAGES = ("en", "ar", "ms", "zh")
TOPICS = {
    "withdrawal": (
        r"\bwithdraw\w*\b|\bdrop (?:a |my |the )?(?:course|subject)\b|انسحاب|الانسحاب|أنسحب|"
        r"\bmenarik diri\b|\bgugur(?:kan)? subjek\b|退课|撤课",
        "When may a student withdraw from a subject?",
    ),
    "library": (r"\blibrary\b|المكتبة|مكتبة|\bperpustakaan\b|图书馆", "Where is the study library?"),
}
FOLLOWUP = re.compile(
    r"^(?:and |what about |how about |what if |until when|when\??$|why\??$|"
    r"وإذا|وماذا|ومتى|متى\s*؟?$|bagaimana jika|sampai bila|那|如果|什么时候)", re.I
)


def requested_topics(question, previous):
    topics = {topic for topic, (pattern, _) in TOPICS.items() if re.search(pattern, question, re.I)}
    if not topics and previous and FOLLOWUP.search(question):
        return requested_topics(previous, "")
    return topics


def language_for(question, language=None, previous=""):
    if language:
        return language
    classified = original_language(question)
    if classified:
        return classified
    if re.search(r"[\u0600-\u06ff]", question):
        return "ar"
    if re.search(r"[\u3400-\u9fff]", question):
        return "zh"
    if re.search(r"\b(?:boleh|bilakah|bila|pelajar|subjek|perpustakaan|menarik diri|sampai)\b", question, re.I):
        return "ms"
    if previous and FOLLOWUP.search(question):
        return language_for(previous)
    return "en"


@dataclass(frozen=True)
class Chunk:
    university_id: str
    document_id: str
    version: int
    id: str
    page: int
    title: str
    topic: str
    clause: str
    risk: str
    translations: tuple[str, ...]
    kind: str = "handbook"
    external_restricted: bool = True
    full_manifest_position: int | None = None

    def wording(self, language):
        return self.translations[LANGUAGES.index(language)]

    def citation(self):
        base = f"/api/pilot/universities/{self.university_id}"
        if self.kind == "event":
            return {
                "id": self.id, "university_id": self.university_id, "document_id": self.document_id,
                "version": self.version, "kind": "event", "title": self.title, "quote": self.wording("en"),
                "source_url": f"{base}/sources/{self.id}",
                "poster_url": f"{base}/events/{self.document_id}/poster",
            }
        return {
            "id": self.id, "university_id": self.university_id, "document_id": self.document_id,
            "version": self.version, "pdf_page": self.page, "title": self.title, "quote": self.wording("en"),
            "source_url": f"{base}/sources/{self.id}",
            "pdf_url": f"{base}/documents/{self.document_id}/{self.version}/pdf",
        }


@dataclass(frozen=True)
class Bundle:
    university_id: str
    document_id: str
    version: int
    digest: str
    chunks: tuple[Chunk, ...]
    pdf: bytes


def fixture_pdf(title, chunks):
    """Build the small ASCII-only fixture PDF in memory. The original City PDF stays separate."""
    def literal(text):
        return text.replace(chr(92), chr(92)*2).replace("(", chr(92)+"(").replace(")", chr(92)+")")

    pages = sorted({chunk.page for chunk in chunks})
    if not pages or pages != list(range(1, len(pages) + 1)):
        raise ValueError("Synthetic PDF page numbers must be contiguous.")
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        f"<< /Type /Pages /Count {len(pages)} /Kids [{' '.join(f'{4+i*2} 0 R' for i in range(len(pages)))}] >>".encode(),
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    for index, page in enumerate(pages):
        lines = [title, "Synthetic fixture. For local testing only.", ""]
        for chunk in chunks:
            if chunk.page == page:
                lines.extend(wrap(chunk.wording("en"), 78))
        stream = ("BT /F1 12 Tf 16 TL 48 745 Td " +
                  " T* ".join(f"({literal(line)}) Tj" for line in lines) + " ET").encode("ascii")
        objects.append((f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
                        f"/Resources << /Font << /F1 3 0 R >> >> /Contents {5+index*2} 0 R >>").encode())
        objects.append(f"<< /Length {len(stream)} >>\nstream\n".encode() + stream + b"\nendstream")
    pdf = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for number, item in enumerate(objects, 1):
        offsets.append(len(pdf))
        pdf.extend(f"{number} 0 obj\n".encode() + item + b"\nendobj\n")
    xref = len(pdf)
    pdf.extend(f"xref\n0 {len(offsets)}\n0000000000 65535 f \n".encode())
    pdf.extend("".join(f"{offset:010d} 00000 n \n" for offset in offsets[1:]).encode())
    pdf.extend(f"trailer\n<< /Size {len(offsets)} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode())
    return bytes(pdf)


def fixture_bundle(university_id):
    item = json.loads(BUNDLES.read_text())[university_id]
    document_id, version = item["document_id"], item["version"]
    chunks = tuple(
        Chunk(university_id, document_id, version, row["id"], row["page"], item["title"], row["topic"],
              row["clause"], row["risk"], tuple(row["text"][lang] for lang in LANGUAGES))
        for row in item["chunks"]
    )
    pdf = fixture_pdf(item["title"], chunks)
    manifest = json.dumps([university_id, item], sort_keys=True, ensure_ascii=False).encode()
    return Bundle(university_id, document_id, version, sha256(manifest + b"\0" + pdf).hexdigest(), chunks, pdf)


def visible_bundle(university_id, row):
    try:
        bundle = fixture_bundle(university_id)
    except KeyError:
        raise PilotError(503, "corpus_unavailable", "University sources are unavailable.") from None
    if (row["university_id"], row["document_id"], row["version"], row["bundle_sha256"]) != (
        bundle.university_id, bundle.document_id, bundle.version, bundle.digest
    ):
        raise PilotError(503, "corpus_unavailable", "University sources are unavailable.")
    return bundle


def revision_key(university_id, rows):
    return university_id, tuple(sorted((row["document_id"], row["version"], row["bundle_sha256"]) for row in rows))


SEARCH_COMMON = frozenset("the a an is are at in on of and to for be do does what which how when where can may must "
                          "need i my students student rule policy university about from please".split())


def search_terms(text):
    return {word for word in re.findall(r"[^\W_]+", normalize(text)) if len(word) >= 3 and word not in SEARCH_COMMON}


def verified_manifest(row, manifest):
    expected_digest = row["bundle_sha256"]
    if isinstance(manifest, tuple):
        origin_digest, manifest, projected_digest = manifest
        if origin_digest != expected_digest or not isinstance(projected_digest, str):
            raise PilotError(503, "corpus_unavailable", "University sources are unavailable.")
        expected_digest = projected_digest
    if not isinstance(manifest, str) or sha256(manifest.encode()).hexdigest() != expected_digest:
        raise PilotError(503, "corpus_unavailable", "University sources are unavailable.")
    try:
        data = json.loads(manifest)
    except (ValueError, TypeError, RecursionError):
        raise PilotError(503, "corpus_unavailable", "University sources are unavailable.") from None
    if (not isinstance(data, dict) or not isinstance(data.get("chunks"), list)
            or not isinstance(data.get("title"), str) or data.get("kind") not in {"pdf", "instruction", "image", "announcement"}):
        raise PilotError(503, "corpus_unavailable", "University sources are unavailable.")
    return data


# A projection can omit a private header or a record-bearing claim. Only
# classification of its exact complete original can permit it to share the
# original document verdict; the outbound passage screen still runs.
DOCUMENT_CLASSIFICATION_LIMIT = 256
_document_classification = OrderedDict()
_document_classification_lock = Lock()


def _document_restricted(university, row, data, projected):
    material = json.dumps([university, row["document_id"], row["version"], row["bundle_sha256"]],
                          ensure_ascii=False, separators=(",", ":")).encode()
    digest = sha256(material).digest()
    with _document_classification_lock:
        if digest in _document_classification:
            _document_classification.move_to_end(digest)
            return _document_classification[digest]
    if projected:
        return True
    from university_api.pilot_disclosure_privacy import restricted_document
    restricted = restricted_document(data["title"], [part["text"] for part in data["chunks"]]) is not False
    with _document_classification_lock:
        # Concurrent full scans are safe. A disagreement is never resolved
        # toward disclosure. Keep only the binding digest and a boolean.
        restricted = restricted or _document_classification.get(digest) is True
        _document_classification[digest] = restricted
        _document_classification.move_to_end(digest)
        if len(_document_classification) > DOCUMENT_CLASSIFICATION_LIMIT:
            _document_classification.popitem(last=False)
    return restricted


def managed_units(university, row, manifest):
    if row.get("university_id", university) != university:
        raise PilotError(503, "corpus_unavailable", "University sources are unavailable.")
    projected = isinstance(manifest, tuple)
    data = verified_manifest(row, manifest)
    kind = {"pdf": "managed_pdf", "image": "managed_image", "announcement": "managed_announcement"}.get(
        data["kind"], "managed_instruction")
    seen = set()
    for part in data["chunks"]:
        if (not isinstance(part, dict) or not isinstance(part.get("id"), str) or part["id"] in seen
                or type(part.get("page")) is not int or part["page"] < 1
                or not isinstance(part.get("text"), str) or not part["text"].strip()):
            raise PilotError(503, "corpus_unavailable", "University sources are unavailable.")
        seen.add(part["id"])
    restricted = _document_restricted(university, row, data, projected)
    return tuple(Chunk(university, row["document_id"], row["version"], part["id"], part["page"], data["title"],
                       "managed:" + row["document_id"], part["id"], "deadline",
                       (part["text"],) * len(LANGUAGES), kind, restricted,
                       None if projected else index)
                 for index, part in enumerate(data["chunks"]))


@lru_cache(maxsize=16)
def tenant_index(university_id, revision, chunks, owner_publications_only=False):
    return build_tenant_index(university_id, revision, chunks, owner_publications_only)


def build_tenant_index(university_id, revision, chunks, owner_publications_only=False, *, published_cache=None):
    if not revision or not chunks or any(chunk.university_id != university_id or (
            owner_publications_only and not chunk.kind.startswith("managed_")) for chunk in chunks):
        raise ValueError("Mixed university corpus.")
    return HybridRetriever.from_units([
        {"id": chunk.id, "pdf_page": chunk.page, "title": chunk.title, "chapter": chunk.topic,
         "quote": chunk.wording("en"), "kind": "passage"}
        for chunk in chunks
    ], owner_tenant=university_id if owner_publications_only else None, published=owner_publications_only,
       **({"published_cache": published_cache} if published_cache is not None else {}))


def scoped_chunks(university_id, versions, authorized, published=(), managed=None, *, owner_publications_only=False):
    chunks = {}
    event_by_id = {event["id"]: event for event in published}
    for row in versions:
        if row.get("university_id") != university_id or (owner_publications_only and not row.get("effective_at")):
            raise PilotError(503, "corpus_unavailable", "University sources are unavailable.")
        event = event_by_id.get(row["document_id"])
        if row.get("effective_at") is not None:
            units = managed_units(university_id, row, (managed or {}).get((row["document_id"], row["version"])))
        elif event:
            excerpt = event["quote"]
            if (row["university_id"], row["version"], event["university_id"], event["status"],
                row["bundle_sha256"]) != (university_id, 1, university_id, "published", sha256(excerpt.encode()).hexdigest()):
                raise PilotError(503, "corpus_unavailable", "University sources are unavailable.")
            units = (Chunk(university_id, event["id"], 1, event["source_id"], 1, event["title"],
                           "event:" + event["id"], "schedule", "routine", (excerpt,) * len(LANGUAGES), "event"),)
        else:
            units = visible_bundle(university_id, row).chunks
        for chunk in units:
            registration = authorized.get(chunk.id)
            binding = (chunk.university_id, chunk.document_id, chunk.version, chunk.page)
            if not registration and chunk.kind.startswith("managed_"):
                # The immutable version manifest may retain superseded claims.
                # Authorization and current claim allowlisting come from the registry.
                continue
            if not registration or (
                registration["university_id"], registration["document_id"],
                registration["version"], registration["pdf_page"]
            ) != binding or chunk.id in chunks:
                raise PilotError(503, "corpus_unavailable", "University sources are unavailable.")
            chunks[chunk.id] = chunk
    if set(chunks) != set(authorized):
        raise PilotError(503, "corpus_unavailable", "University sources are unavailable.")
    return chunks


# A lending restriction needs more evidence than a generic library-intent
# match. Keep the borrow, financial obligation, and access-effect facets
# together. This handles inflections without changing the original quote.
LIBRARY_SCOPE = re.compile(r"\blibrar(?:y|ies)\b", re.I)
LENDING_ACTION = re.compile(
    r"\b(?:borrow(?:ed|ing|s|er[s]?)?|lend(?:ing|s)?|loan(?:ed|ing|s)?|check[ -]?out|checking out)\b", re.I)
LIABILITY = r"(?:charges?|fines?|fees?|bills?|balances?|debts?|arrears|dues)"
LIABILITY_WORD = re.compile(rf"\b{LIABILITY}\b", re.I)
LENDING_EFFECT = re.compile(
    r"\b(?:suspend\w*|block\w*|barred|prevent\w*|restrict\w*|prohibit\w*|refus\w*"
    r"|ineligible|not (?:allowed|permitted|eligible)|cannot|may not|can still|may still|remain eligible)\b", re.I)
CONDITION = re.compile(r"\b(?:if|while|when|with|because|until|for borrowers|as long as|subject to|above|at least|or more)\b", re.I)
ACCOUNT_SCOPE = r"(?:parking|tuition|housing|hostel|residenc\w*|dorm\w*|cafeteria|meal|laborator\w*|lab|sports?)"
OTHER_LIABILITY = re.compile(
    rf"\b(?:(?P<before>{ACCOUNT_SCOPE})(?:[-\s]+(?:unpaid|outstanding|overdue))?[-\s]+{LIABILITY}"
    rf"|{LIABILITY}\s+(?:for|from|on|at|related to)\s+(?:(?:a|an|the)\s+)?(?P<after>{ACCOUNT_SCOPE}))\b", re.I)
RULE_SENTENCE = re.compile(r"(?<=[.!?])\s+(?=[A-Z])|[;\r\n]+")
CHARGE_CONDITION = re.compile(r"\b(?:outstanding|unpaid|overdue|unsettled|owe\w*|accumulat\w*)\b", re.I)
CONDITION_AMOUNT = re.compile(r"(?<!\d)\d+(?:[.,]\d+)*(?!\d)")


def liability_contexts(text):
    domains = set()
    for match in OTHER_LIABILITY.finditer(text):
        domain = (match["before"] or match["after"]).lower()
        if domain.startswith(("lab", "laborator")):
            domain = "lab"
        elif domain.startswith(("hostel", "hous", "residenc", "dorm")):
            domain = "housing"
        elif domain in ("cafeteria", "meal"):
            domain = "meal"
        domains.add(domain)
    return frozenset(domains)


def borrowing_condition(question):
    """Distinguish a library-account restriction from an unrelated obligation."""
    if not (LIBRARY_SCOPE.search(question) and LENDING_ACTION.search(question) and LIABILITY_WORD.search(question)):
        return None
    return liability_contexts(question)


def borrowing_evidence(chunks, requested_contexts):
    """Build small, exact rule groups from the already admitted source order."""
    units = [chunk for chunk in chunks.values() if chunk.kind.startswith("managed_")]
    groups = {}
    def loc(chunk):
        return chunk.document_id, chunk.version, chunk.page

    def has_liability_effect(text):
        return any(LENDING_ACTION.search(clause) and LIABILITY_WORD.search(clause)
                   and LENDING_EFFECT.search(clause)
                   and (CONDITION.search(clause) or CHARGE_CONDITION.search(clause))
                   and liability_contexts(clause) == requested_contexts
                   for clause in RULE_SENTENCE.split(text))

    for i, chunk in enumerate(units):
        text = chunk.wording("en")
        if not has_liability_effect(text):
            continue
        exact = [chunk]
        if not LIBRARY_SCOPE.search(text):
            # A neighboring section heading can establish scope, but only on
            # the same original page of this exact registered version.
            if not i or loc(units[i - 1]) != loc(chunk):
                continue
            prior = units[i - 1]
            context = prior.wording("en")
            if not (LIBRARY_SCOPE.search(context) and LIABILITY_WORD.search(context)
                    and (LENDING_ACTION.search(context) or CHARGE_CONDITION.search(context))):
                continue
            exact.insert(0, prior)
        if i + 1 < len(units) and loc(units[i + 1]) == loc(chunk):
            # Include an immediately following clarification of the same
            # restricted account, not simply another financial rule nearby.
            follow = units[i + 1]
            separate = follow.wording("en")
            if (LENDING_EFFECT.search(separate) and LIABILITY_WORD.search(separate)
                    and CHARGE_CONDITION.search(separate) and liability_contexts(separate) == requested_contexts
                    and set(CONDITION_AMOUNT.findall(text)) & set(CONDITION_AMOUNT.findall(separate))):
                exact.append(follow)
        groups[chunk.id] = tuple(exact)
    return groups


CREDIT_UNIT = re.compile(r"\b(?:credits?|credit\s+(?:hours?|units?))\b", re.I)
CREDIT_ENROLLMENT = re.compile(
    r"\b(?:full[- ]time|part[- ]time|academic|study|semesters?|terms?|course load|register\w*|enrol\w*|take|taking)\b",
    re.I)
CREDIT_QUANTIFIER = re.compile(
    r"\b(?:how many|maximum|minimum|normal(?:ly)?|range|limit\w*|standard|total|more|additional|extra|overload|exceed\w*)\b",
    re.I)
CREDIT_EXCEED = re.compile(r"\b(?:more|additional|extra|above|overload|exceed\w*|beyond|go over)\b", re.I)
CREDIT_OTHER = re.compile(
    r"\b(?:credit\s+(?:card|balance|transfer|exemption)|transfer\s+credits?|tuition refund|scholarship|graduation)\b",
    re.I)
CREDIT_MODE = re.compile(r"\b(full|part)[-\s]time\b", re.I)
CREDIT_APPROVAL = re.compile(r"\b(?:approval|approve\w*|permission|authori[sz]\w*|consent)\b", re.I)
CREDIT_RANGE = re.compile(r"\b\d+(?:\.\d+)?\s*(?:to|and|[-–—])\s*\d+(?:\.\d+)?\b", re.I)
CREDIT_BOUND = re.compile(r"\b(?:at least|at most|minimum|maximum|up to|no more than|not less than)\b", re.I)


def credit_load_condition(question):
    if not (CREDIT_UNIT.search(question) and CREDIT_ENROLLMENT.search(question)
            and CREDIT_QUANTIFIER.search(question)) or CREDIT_OTHER.search(question):
        return None
    return frozenset(word.lower() for word in CREDIT_MODE.findall(question)), bool(CREDIT_EXCEED.search(question))


def credit_load_evidence(chunks, condition):
    """Find an exact enrollment rule and, if asked, its supported overload qualifier."""
    modes, wants_overload = condition
    if len(modes) > 1:
        return {}
    items = [chunk for chunk in chunks.values() if chunk.kind.startswith("managed_")]
    groups = {}

    def location(item):
        return item.document_id, item.version, item.page

    def enrollment_rule(text):
        candidate_modes = frozenset(word.lower() for word in CREDIT_MODE.findall(text))
        return (CREDIT_UNIT.search(text) and not CREDIT_OTHER.search(text)
                and (modes <= candidate_modes and bool(candidate_modes) if modes else CREDIT_ENROLLMENT.search(text))
                and (CREDIT_RANGE.search(text) or CREDIT_BOUND.search(text) and re.search(r"\d", text)))

    def overload_rule(text):
        candidate_modes = frozenset(word.lower() for word in CREDIT_MODE.findall(text))
        return (CREDIT_UNIT.search(text) and not CREDIT_OTHER.search(text)
                and (not candidate_modes or not modes or modes <= candidate_modes)
                and CREDIT_ENROLLMENT.search(text) and CREDIT_EXCEED.search(text) and CREDIT_APPROVAL.search(text))

    for idx, item in enumerate(items):
        text = item.wording("en")
        if not enrollment_rule(text):
            continue
        if not wants_overload or overload_rule(text):
            groups[item.id] = (item,)
            continue
        neighbors = [items[j] for j in (idx - 1, idx + 1) if 0 <= j < len(items)
                     and location(items[j]) == location(item) and overload_rule(items[j].wording("en"))]
        if neighbors:
            groups[item.id] = (item, *neighbors)
    return groups


# Deliberately narrow: require an explicit navigation label AND dense
# ordinal-to-page mappings. A long digit-heavy chunk alone may be an operative
# grade, fee or disciplinary table and must remain reachable.
_DIRECTORY_TITLE = re.compile(
    r"\b(?:table\s+of\s+contents|no\.?\s+contents?\s+page|contents?\s+page\s+no\.?)\b",
    re.IGNORECASE,
)
_DIRECTORY_ROW = re.compile(
    r"(?<!\w)(\d{1,3})[.)]\s+([A-Za-z][A-Za-z&()'’/ -]{2,110}?)\s+(\d{1,3})"
    r"(?=\s+(?:\d{1,3}[.)]\s+|\d{1,3}\s+[A-Za-z])|$)"
)
_DIRECTORY_RULE_CUE = re.compile(
    r"[$€£]|\d\s*%|\b[A-Z]{2,3}\s*\d+\b|\b\d+\s*[-–—/]\s*\d+\b|"
    r"\b\d+\.\d+\b|\b(?i:must|shall|should|may|unless|within|except|subject to|"
    r"do not|only if|equivalent to|equal to|incurs?|applies to|is required|are required)\b"
)
_DIRECTORY_COMMAND = re.compile(r"^(?:attach|bring|complete|contact|pay|provide|read|send|submit|use)\b", re.I)
_DIRECTORY_QUESTION = re.compile(
    r"\b(?:table of contents|contents page|(?:chapter|section|subject) index|"
    r"(?:what|which)\s+(?:page|chapter|section)\b|"
    r"where\s+(?:is|are|can i find|do i find|in)\b.{0,80}\b(?:section|chapter|contents|index|handbook)\b)"
    r"|(?:فهرس المحتويات|جدول المحتويات|اي صفحه|رقم الصفحه|اين.{0,50}(?:الفصل|القسم|الفهرس))",
    re.I,
)


def unambiguous_contents(chunk):
    if chunk.kind != "managed_pdf":
        return False
    raw = chunk.wording("en")
    if not _DIRECTORY_TITLE.search(raw[:240]):
        return False
    text = " ".join(raw.split())
    if _DIRECTORY_RULE_CUE.search(text):
        return False
    rows = tuple(_DIRECTORY_ROW.finditer(text))
    if len(rows) < 8 or sum(len(row[0]) for row in rows) * 100 < 72 * len(text):
        return False
    ordinals = [int(row[1]) for row in rows]
    pages = [int(row[3]) for row in rows]
    orderly = sum(right == left + 1 or right == 1 and left >= 4
                  for left, right in zip(ordinals, ordinals[1:]))
    return (len(set(pages)) >= 4 and pages == sorted(pages) and 0 not in pages and 0 not in ordinals
            and orderly * 4 >= (len(rows) - 1) * 3
            and not any(_DIRECTORY_COMMAND.match(row[2]) for row in rows))


_QUALIFIER = re.compile(r"^\s*(?:(?:\d{1,3})[.)]\s*)?(?:however|but|unless|except|provided that|subject to|nevertheless)\b", re.I)


def _concepts(text):
    return set(hybrid_terms(" ".join(sorted(search_terms(text)))))


def _extend_policy_context(chunks, selected, ranked, match, cap, *, linked_block=False):
    """Rejoin linked qualifications without collecting an entire unrelated page."""
    if not selected or cap <= len(selected):
        return selected
    by_position = {(c.document_id, c.version, c.page, c.full_manifest_position): c
                   for c in chunks.values() if c.full_manifest_position is not None}
    # Only consider immediate neighbors inside the audience-filtered edition.
    for anchor in tuple(selected):
        n = anchor.full_manifest_position
        if n is None:
            continue
        for pos in (n - 1, n + 1):
            related = by_position.get((anchor.document_id, anchor.version, anchor.page, pos))
            if not related or related in selected or related.external_restricted != anchor.external_restricted:
                continue
            wording = related.wording("en")
            if not (match(wording) or pos > n and (linked_block or related.id in ranked) and _QUALIFIER.match(wording)):
                continue
            if sum(len(c.wording("en").encode()) for c in (*selected, related)) > 4200:
                continue
            selected.append(related)
            if len(selected) >= cap:
                return selected
    return selected


_INSTRUCTION_LINK = re.compile(
    r"^\s*(?:however\b|but\b|unless\b|except\b|provided that\b|subject to\b|nevertheless\b"
    r"|this (?:rule|requirement|permission|exception|limit)\b)", re.I,
)


def _instruction_position(chunk):
    return chunk.university_id, chunk.document_id, chunk.version, chunk.page, chunk.full_manifest_position


def instruction_positions(chunks):
    return {_instruction_position(chunk): chunk for chunk in chunks
            if chunk.kind == "managed_instruction" and type(chunk.full_manifest_position) is int}


def linked_instruction_block(chunk, positions):
    """Keep instructions and adjoining qualifications from one exact edition."""
    wording = chunk.wording("en")
    if type(chunk.full_manifest_position) is not int:
        return () if _INSTRUCTION_LINK.match(wording) else (chunk,)
    *key, position = _instruction_position(chunk)
    first = chunk
    while _INSTRUCTION_LINK.match(first.wording("en")):
        position -= 1
        first = positions.get((*key, position))
        if first is None or chunk.full_manifest_position - position >= 6:
            return ()
    group = [first]
    for offset in range(1, 7):
        following = positions.get((*key, position + offset))
        if following is None or not _INSTRUCTION_LINK.match(following.wording("en")):
            return tuple(group)
        if following.external_restricted != first.external_restricted:
            return ()
        group.append(following)
    return ()  # More than six inseparable units: do not send a partial rule.


def _complete_instruction_groups(candidates, chunks, cap):
    if not any(chunk.kind == "managed_instruction" for chunk in candidates):
        return candidates[:cap]
    positions = instruction_positions(chunks.values())
    packet = []
    for chunk in candidates:
        if chunk in packet:
            continue
        group = linked_instruction_block(chunk, positions) if chunk.kind == "managed_instruction" else (chunk,)
        combined = tuple(dict.fromkeys((*packet, *group)))
        if len(combined) <= cap and sum(len(row.wording("en").encode()) for row in combined) <= 6000:
            packet[:] = combined
    return packet

def _definition_evidence(chunks, subject):
    if not subject:
        return ()
    from university_api.pilot_disclosure_privacy import _NUMBERED_DEFINITION, bound_passages_clear

    starts = []
    positioned = {}
    for item in chunks.values():
        if (item.kind != "managed_pdf" or item.external_restricted is not False
                or type(item.full_manifest_position) is not int):
            continue
        key = item.university_id, item.document_id, item.version, item.page
        positioned[(*key, item.full_manifest_position)] = item
        match = _NUMBERED_DEFINITION.fullmatch(item.wording("en"))
        if match and normalize(match["label"]) == subject:
            starts.append((key, item))
    # Multiple original pages sometimes repeat a rule word for word. Keep the
    # first edition-bound occurrence; non-identical rules remain separate.
    found = {}
    for key, start in starts:
        pos = start.full_manifest_position
        body = positioned.get((*key, pos + 1))
        if body is None:
            continue
        following = positioned.get((*key, pos + 2))
        group = (start, body)
        if following is not None and normalize(following.wording("en")).rstrip(".").endswith(" " + subject):
            group += (following,)
        if bound_passages_clear(group, "en"):
            found.setdefault(tuple(item.wording("en") for item in group), group)
    result = tuple(item for group in found.values() for item in group)
    return result if len(result) <= 6 else ()


def _named_award_fee_evidence(chunks, query):
    """A named award's own fee schedule precedes unscoped, similar terms."""
    if ("scholarship" not in query
            or not re.search(r"\b(?:cover\w*|includ\w*|exclud\w*|pays?)\b", query)
            or not re.search(r"\b(?:tuition|fees?|charges?|costs?|payments?)\b", query)
            or re.search(r"[;؛]|\b(?:if|unless|and (?:what|when|where|how)|eligib\w*|cgpa|gpa)\b", query)
            or len([clause for clause in query.split("?") if clause.strip()]) != 1):
        return ()
    from university_api.pilot_disclosure_privacy import (
        _SCHOLARSHIP_LABEL, _SCHOLARSHIP_SCHEDULE, bound_passages_clear,
    )

    labels = set(re.findall(r"\b(?:" + _SCHOLARSHIP_LABEL + r")\b", query))
    if not labels:
        return ()
    matches = {}
    for chunk in chunks.values():
        if chunk.kind != "managed_pdf" or chunk.external_restricted is not False:
            continue
        pattern = _SCHOLARSHIP_SCHEDULE.fullmatch(chunk.wording("en"))
        if (pattern and pattern["label"].casefold() in labels
                and bound_passages_clear((chunk,), "en")):
            matches.setdefault(pattern["label"].casefold(), []).append(chunk)
    if labels != matches.keys() or any(len(rows) != 1 for rows in matches.values()):
        return ()
    return tuple(rows[0] for label, rows in sorted(matches.items()))


def select_evidence(university_id, versions, authorized, question, previous, topics, published=(), managed=None,
                    *, owner_publications_only=False, prepared=None, recovery_candidates=None):
    """Select exact evidence, optionally retaining the bounded, scoped runner-up pool."""
    managed_available = bool(managed) or prepared is not None
    if not versions or not (topics or managed_available):
        return ()
    if owner_publications_only:
        # Legacy topics can never select a canned answer in the new experience.
        topics, published = set(), ()
    chunks, ready_index = prepared if prepared is not None else (
        scoped_chunks(university_id, versions, authorized, published, managed,
                      owner_publications_only=owner_publications_only), None
    )
    if not chunks:
        return ()
    source_excluded = ()
    if owner_publications_only:
        question, chosen_title = source_question(question, {c.title for c in chunks.values()})
        if not question:
            return ()
        if chosen_title:
            allowed = {key: c for key, c in chunks.items() if normalize(c.title).strip() == chosen_title}
            if ready_index is not None:
                source_excluded = tuple(chunks.keys() - allowed.keys())
            chunks = allowed
        normalized_question = normalize(question)
        definitions = _definition_evidence(chunks, definition_subject(normalized_question))
        if definitions:
            return definitions
        award_fees = _named_award_fee_evidence(chunks, normalized_question)
        if award_fees:
            return award_fees
    condition = borrowing_condition(question) if owner_publications_only else None
    if condition is not None and len(condition) > 1:
        return ()  # Do not collapse distinct accounts into one obligation.
    credit = credit_load_condition(question) if owner_publications_only and condition is None else None
    attendance = (
        attendance_relation(question) if owner_publications_only and condition is None and credit is None else None
    )
    procedure = procedure_request(question) if owner_publications_only and condition is None and credit is None and attendance is None else None
    if attendance == "exception":
        # A documentation requirement alone does not establish a waiver.
        return ()
    window = registration_window(question) if owner_publications_only and not any((condition, credit, attendance, procedure)) else ()
    if window:
        dates = window_evidence(chunks, window)
        if dates and len(academic_intents(question)) == 1:
            # These are exact current clauses for the requested action, not the
            # time that a different department takes to process its web form.
            return dates
    policy_groups = (borrowing_evidence(chunks, condition) if condition is not None
                     else credit_load_evidence(chunks, credit) if credit is not None
                     else attendance_evidence(chunks, threshold_only=attendance == "threshold", proof_only=attendance == "proof")
                     if attendance in {"requirements", "threshold", "proof"}
                     else procedure_evidence(chunks, procedure) if procedure is not None else {})
    if (condition is not None or credit is not None or attendance in {"requirements", "proof"} or procedure and procedure[1]) and not policy_groups:
        return ()
    # A single deterministic policy group has no competitors to rerank.
    # Its membership and complete bounds are identical to the ranked path.
    if ready_index is not None and len(policy_groups) == 1:
        anchor, group = next(iter(policy_groups.items()))
        indexed_ids = getattr(ready_index, "by_id", {})
        if anchor in indexed_ids and all(item.id in indexed_ids for item in group):
            return group if len(group) <= 6 and sum(len(item.wording("en").encode()) for item in group) <= 6000 else ()
    with stage("corpus_index"):
        index = ready_index if ready_index is not None else tenant_index(
            *revision_key(university_id, versions), tuple(chunks.values()), owner_publications_only)
    # Add an English search view for reviewed local aliases in other languages.
    expansion = " ".join(TOPICS[topic][1] for topic in sorted(topics) if topic in TOPICS)
    aliases = search_aliases(question)
    if not aliases and previous and FOLLOWUP_ALIASES.search(normalize(question)):
        aliases = search_aliases(previous)
    expanded_aliases = " ".join(dict.fromkeys(word for option in aliases for word in option))
    if policy_groups:
        # An independently verified relation is admitted to reranking even when
        # its inflection or surrounding page text depresses ordinary BM25 rank.
        required = tuple(policy_groups)
        if len(required) > 6:
            return ()
        policy_view = ("library borrowing privileges outstanding overdue fines charges " + " ".join(sorted(condition))
                       if condition is not None else
                       "academic credit hours course load limits semester approval " + " ".join(sorted(credit[0]))
                       if credit is not None else
                       "processing time submitted form requests " + expanded_aliases if procedure is not None else
                       "minimum class attendance required percentage document proof absence medical certificate")
        ranked = index.rank(question, policy_view, limit=32, policy_candidates=required)
        groups = [policy_groups[row["id"]] for row in ranked if row["id"] in policy_groups]
        exact = tuple(dict.fromkeys(chunk for group in groups for chunk in group))
        if len(groups) != len(policy_groups) or len(exact) > 6 or sum(
            len(chunk.wording("en").encode()) for chunk in exact
        ) > 6000:
            return ()
        return exact
    omitted = source_excluded
    if owner_publications_only and not _DIRECTORY_QUESTION.search(normalize(question)):
        omitted += tuple(chunk.id for chunk in chunks.values() if unambiguous_contents(chunk))
    rank_filters = {"exclude_candidates": omitted} if omitted else {}
    normalized = normalize(question)
    search_view = canonical_policy_query(normalized, search=True) if owner_publications_only else normalized
    operation_view = policy_operation_view(search_view) if owner_publications_only else search_view
    local_aliases = " ".join(view for view in dict.fromkeys((search_view, operation_view)) if view != normalized)
    expansion_view = " ".join(part for part in (expansion, expanded_aliases, local_aliases, previous[-250:]) if part)
    ranked = index.rank(question, expansion_view,
                        limit=32 if managed_available else 16, **rank_filters)
    ranked = [row for row in ranked if row["id"] in chunks]
    selected = tuple(chunks[row["id"]] for row in ranked if chunks[row["id"]].topic in topics)
    eligible = {chunk.id for chunk in chunks.values() if chunk.topic in topics}
    if {chunk.id for chunk in selected} != eligible or {chunk.topic for chunk in selected} != topics:
        return ()
    if managed_available:
        requested = (search_terms(question), search_terms(search_view))
        definition = definition_subject(normalized) if owner_publications_only else ""
        operation_concepts = (_concepts(operation_view) if operation_view != search_view else set())
        clause_concepts = [_concepts(part) for view in dict.fromkeys((normalized, search_view))
                           for part in re.split(r"[?؟;]\s*", view) if part.strip()]
        alias_concepts = [_concepts(" ".join(words)) for words in aliases]

        def related(text):
            if not alias_concepts:
                return False
            passages = [_concepts(part) for part in re.split(r"[.!?؟;\n]", text) if part.strip()]
            return any(want and want <= have for want in alias_concepts for have in passages)

        dynamic = []
        for result in ranked:
            candidate = chunks[result["id"]]
            if not candidate.kind.startswith("managed_"):
                continue
            passage_words = search_terms(candidate.wording("en"))
            overlaps = [(request, request & passage_words) for request in requested]
            sentence_terms = [search_terms(sentence) for sentence in re.split(r"[.!?؟;\n]", candidate.wording("en"))]
            if owner_publications_only:
                # Match inflected public topic aliases in an already authorized
                # passage ("library opens" / "library open"). Keep the original
                # evidence and every specialist policy/quantity check intact.
                sentence_terms = [terms | {word[:-1] for word in terms
                                           if word.isascii() and len(word) > 3 and word.endswith("s")
                                           and not word.endswith("ss")} for terms in sentence_terms]
            bridge_match = any(search_terms(" ".join(option)) <= terms
                               for option in aliases for terms in sentence_terms)
            coarse = _concepts(candidate.wording("en")) if owner_publications_only else set()
            clause_match = any(len(need & coarse) >= 2 and len(need & coarse) * 3 >= len(need) * 2
                               for need in clause_concepts if 2 <= len(need) <= 16)
            if not clause_match and operation_concepts and candidate.kind.startswith("managed_"):
                # The local semantic ranker has already selected the candidate.
                # This extra lexical witness prevents rejecting it solely for
                # surface wording while requiring multiple specific anchors.
                bridged = _concepts(policy_operation_view(normalize(candidate.wording("en"))))
                shared = operation_concepts & bridged
                clause_match = len(shared) >= 2 and len(shared) * 3 >= len(operation_concepts) * 2
            title_terms = search_terms(candidate.title)
            title_overlap = requested[0] & title_terms
            named_announcement = candidate.kind == "managed_announcement" and (
                len(title_overlap) >= 2 and title_overlap == search_terms(candidate.title)
            )
            if (named_announcement or bridge_match or (owner_publications_only and related(candidate.wording("en")))
                    or clause_match or defines_subject(normalize(candidate.wording("en")), definition) or any(
                        len(overlap) >= 2 and len(overlap) * 2 >= len(wanted)
                        or len(wanted) == 1 and overlap and wanted & title_terms
                        for wanted, overlap in overlaps
                    )):
                dynamic.append(candidate)
        if owner_publications_only and recovery_candidates is not None:
            # One search/rerank only. Pass a local pool, never additional
            # evidence to the providers or candidates from a different edition.
            recovery_candidates.extend(dynamic[:16])
        cap = max(0, 6 - len(selected))
        anchored = dynamic[:cap]
        linked_block = False
        if owner_publications_only and aliases and len(academic_intents(question)) == 1:
            # A strongly grounded policy block beats loose word matches elsewhere.
            # Require two independent anchors close together in one edition and
            # page, so a single coincidental hit never suppresses other sources.
            blocks = {}
            for chunk in dynamic:
                if chunk.full_manifest_position is not None and related(chunk.wording("en")):
                    key = chunk.document_id, chunk.version, chunk.page
                    blocks.setdefault(key, []).append(chunk)
            nearby = []
            for entries in blocks.values():
                for item in entries:
                    cluster = [entry for entry in entries
                               if abs(entry.full_manifest_position - item.full_manifest_position) <= 3]
                    if len(cluster) >= 2:
                        nearby.append(cluster)
            if nearby:
                anchored = max(nearby, key=len)[:cap]
                linked_block = True
        if owner_publications_only and aliases:
            anchored = _extend_policy_context(chunks, anchored, {row["id"] for row in ranked}, related, cap,
                                              linked_block=linked_block)
        if owner_publications_only:
            if not linked_block and any(item.kind == "managed_instruction" for item in anchored):
                # Preserve the order of the selected candidates, with room for
                # represented policy groups even when an early group is too big.
                anchored = [*anchored, *(item for item in dynamic if item not in anchored)]
            anchored = _complete_instruction_groups(anchored, chunks, cap)
        selected += tuple(anchored)
    if len(selected) > 6 or sum(len(chunk.wording("en").encode()) for chunk in selected) > 6000:
        return ()
    return selected
