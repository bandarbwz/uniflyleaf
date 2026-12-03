"""Conservative retrieval of reviewed answers; no model-generated policy claims.

The classifier remains independent: a category prediction is not evidence for an
answer. Only reviewed cards can supply display text and citations. Unreviewed PDF
pages are retained for auditing, never automatically turned into answers.
"""

import hashlib
import json
import re
import unicodedata
from functools import lru_cache
from pathlib import Path
from uuid import uuid4

from nltk.stem import PorterStemmer
from sklearn.feature_extraction.text import ENGLISH_STOP_WORDS, TfidfVectorizer

BUNDLE_SHA256 = "772df0df26b7142970a83f179bf007568641b0e91f070c7915cbd2c62058dabe"
SOURCE_SHA256 = "ef932fdd8cc0e9a014e3b6a5b8e1de25c7b24c940b253d760a8bb513cf0c9cd8"
KNOWLEDGE_DIR = Path(__file__).resolve().parents[3] / "data/knowledge/handbook-v1"
STEMMER = PorterStemmer()
MIN_SIMILARITY = 0.28
MIN_MARGIN = 0.08
NOTICE = (
    "Based on the supplied Student Handbook v5.10122025. "
    "Current policy applicability has not been verified."
)
# Retain negation and question intent words so they cannot silently change meaning.
STOP_WORDS = (set(ENGLISH_STOP_WORDS) - {"not", "never", "no", "why", "how", "much"}) | {
    "please",
    "hi",
    "hello",
    "lah",
    "ya",
    "tell",
    "know",
    "handbook",
    "university",
    "city",
    "cityu",
    "according",
    "student",
    "students",
    "how",
    "could",
    "would",
    "want",
    "like",
    "kindly",
}
ALIASES = {
    "programme": "program",
    "programmes": "program",
    "programs": "program",
    "subjects": "subject",
    "semesters": "semester",
    "fees": "fee",
    "refunds": "refund",
    "months": "month",
    "grades": "grade",
    "credits": "credit",
    "hours": "hour",
    "pets": "pet",
    "animals": "animal",
    "visitors": "visitor",
    "rules": "rule",
    "requirements": "requirement",
    "documents": "document",
    "studies": "study",
    "dorm": "hostel",
    "dormitory": "hostel",
    "accommodation": "hostel",
    "renewing": "renew",
    "renewal": "renew",
    "expired": "expire",
    "expiration": "expire",
    "expiry": "expire",
    "expires": "expire",
    "changing": "change",
    "withdrawal": "withdraw",
    "withdrawing": "withdraw",
    "dropping": "drop",
    "adding": "add",
    "registering": "register",
    "registration": "register",
    "required": "need",
    "needed": "need",
    "minimum": "minimum",
    "allowed": "allow",
    "permitted": "allow",
    "applications": "application",
    "qualifications": "qualification",
    "begin": "start",
    "begins": "start",
    "commence": "start",
    "percentage": "attendance",
    "attend": "attendance",
    "cost": "fee",
    "costs": "fee",
    "price": "fee",
    "renewed": "renew",
    "replace": "replacement",
    "replacing": "replacement",
    "refunded": "refund",
    "eligible": "eligibility",
    "exam": "examination",
    "exams": "examination",
    "deadline": "when",
    "timing": "when",
}


def normalized_words(text: str) -> list[str]:
    """Preserve token order for retrieval bigrams and unknown words for abstention."""
    text = unicodedata.normalize("NFKC", text).casefold()
    return [
        STEMMER.stem(ALIASES.get(word, word))
        for word in re.findall(r"[a-z]+", text)
        if word not in STOP_WORDS
    ]


def tokens(text: str) -> set[str]:
    """Return a set only for the separate topic and vocabulary coverage checks."""
    return set(normalized_words(text))


class HandbookAnswerer:
    """Verify immutable evidence once, then rank reviewed question formulations."""

    def __init__(self, directory: Path = KNOWLEDGE_DIR):
        raw = (directory / "handbook-v1.json").read_bytes()
        if hashlib.sha256(raw).hexdigest() != BUNDLE_SHA256:
            raise RuntimeError("Knowledge bundle checksum mismatch.")
        self.bundle = json.loads(raw)
        if self.bundle["source"]["sha256"] != SOURCE_SHA256:
            raise RuntimeError("Unexpected handbook identity.")
        self.cards = self.bundle["cards"]
        self._validate_evidence()
        # Fit a separate retrieval vocabulary, not the frozen classification pipeline.
        self.vectorizer = TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True)
        self.rows = []
        self.owners = []
        self.vocabularies = []
        # Former v1 evaluation is explicitly development data for v2.
        examples = json.loads((Path(__file__).with_name("retrieval_v2.json")).read_text())
        for index, card in enumerate(self.cards):
            questions = card["questions"] + examples.get(card["id"], [])
            self.vocabularies.append(tokens(" ".join(questions + [card["title"]])))
            for question in questions:
                self.rows.append(" ".join(normalized_words(question)))
                self.owners.append(index)
        self.matrix = self.vectorizer.fit_transform(self.rows)

    def _validate_evidence(self) -> None:
        """Reject missing, out-of-range, or altered supporting quotations."""
        pages = self.bundle["pages"]
        if len(pages) != 59 or len({c["id"] for c in self.cards}) != len(self.cards):
            raise RuntimeError("Invalid knowledge structure.")
        for card in self.cards:
            if card["review_status"] != "reviewed" or not card["evidence"]:
                raise RuntimeError("Unreviewed knowledge record.")
            for reference in card["evidence"]:
                page = reference["pdf_page"]
                if not 1 <= page <= len(pages):
                    raise RuntimeError("Invalid citation page.")
                original = pages[page - 1]["text"]
                quote = original[reference["start"] : reference["end"]]
                if not quote or quote != reference["quote"]:
                    raise RuntimeError("Citation does not match source text.")

    def _response(self, status: str, text: str, reason: str, card=None, score=None) -> dict:
        """Keep display text, exact evidence and retrieval scores separately labelled."""
        sources = []
        if card:
            for reference in card["evidence"]:
                sources.append({**self.bundle["source"], **reference, "section": card["title"]})
        return {
            "request_id": str(uuid4()),
            "status": status,
            "answer": text,
            "sources": sources,
            "knowledge_version": "handbook-v1",
            "retrieval_version": "handbook-retrieval-v2",
            "matched_card_id": card["id"] if card else None,
            "reason": reason,
            "source_notice": NOTICE,
            "retrieval": {
                "similarity": round(score, 6) if score is not None else None,
                "is_probability": False,
            },
        }

    def answer(self, question: str) -> dict:
        """Answer a single English question only when its scope passes conservative gates."""
        if not isinstance(question, str) or not question.strip() or len(question) > 4000:
            raise ValueError("Question must contain 1–4,000 characters.")
        # Normalize English typography without claiming multilingual understanding.
        question = unicodedata.normalize("NFKC", question).translate(
            str.maketrans({"’": "'", "‘": "'", "“": '"', "”": '"', "–": "-", "—": "-"})
        )
        # No conversation state, current-policy lookup, or personal eligibility calculator exists.
        if re.search(r"[^\x00-\x7f]", question):
            return self._response(
                "unsupported", "Please ask this initial version in English.", "unsupported_language"
            )
        if re.search(
            r"\b(today|current|currently|latest|tomorrow|this year|this semester)\b",
            question,
            re.IGNORECASE,
        ):
            return self._response(
                "unsupported",
                "I cannot verify current dates or policy from this supplied handbook version.",
                "current_policy_unverified",
            )
        if re.search(r"\d|\bwhy\b", question, re.IGNORECASE):
            return self._response(
                "unsupported",
                "This version cannot reliably assess numerical personal scenarios or explain reasons absent from its reviewed answers. Please ask about the general handbook rule.",
                "unreviewed_scenario",
            )
        query = tokens(question)
        if not query:
            return self._response(
                "clarification",
                "Which university topic would you like to ask about?",
                "missing_topic",
            )
        vector = self.vectorizer.transform([" ".join(normalized_words(question))])
        similarities = (self.matrix @ vector.T).toarray().ravel()
        scores = {}
        for index, score in zip(self.owners, similarities, strict=True):
            scores[index] = max(scores.get(index, 0.0), float(score))
        candidates = []
        for index, score in scores.items():
            card = self.cards[index]
            # Every meaningful query token must be within the reviewed retrieval scope.
            # This intentionally sacrifices recall rather than inventing omitted details.
            scope_matches = any(tokens(term) <= query for term in card["topic_terms"])
            if score >= MIN_SIMILARITY and query <= self.vocabularies[index] and scope_matches:
                candidates.append((score, index))
        candidates.sort(reverse=True)
        if not candidates:
            return self._response(
                "unsupported",
                "I do not have a sufficiently specific reviewed answer for this question. Please ask one question about a handbook topic, or confirm it with the university.",
                "no_reviewed_match",
            )
        best, index = candidates[0]
        if len(candidates) > 1 and best - candidates[1][0] < MIN_MARGIN:
            return self._response(
                "clarification",
                "Please specify the procedure or study context you mean; more than one reviewed topic matches.",
                "ambiguous_match",
            )
        card = self.cards[index]
        return self._response(
            card["status"],
            card["response"],
            "reviewed_source_limitation" if card["status"] != "answer" else "reviewed_evidence",
            card,
            best,
        )


@lru_cache(maxsize=1)
def get_answerer() -> HandbookAnswerer:
    """Cache only the source index; never cache or log user questions."""
    return HandbookAnswerer()


def answer_question(question: str) -> dict:
    """Public backend boundary, independent of expensive classifier loading."""
    return get_answerer().answer(question)
