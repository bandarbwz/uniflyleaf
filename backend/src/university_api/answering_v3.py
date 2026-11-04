"""Reviewed handbook answers with hybrid retrieval, table lookup and clear referrals.

MiniLM chooses among reviewed evidence; it does not invent response text. Knowledge
and assessed classification models have separate versions and evaluation histories.
"""

import hashlib
import json
import re
import unicodedata
from functools import lru_cache
from pathlib import Path
from uuid import uuid4

import numpy as np
from nltk.stem import PorterStemmer
from sklearn.feature_extraction.text import ENGLISH_STOP_WORDS, TfidfVectorizer

from university_api.semantic_v3 import encode

ROOT = Path(__file__).resolve().parents[3]
DIRECTORY = ROOT / "data/knowledge/handbook-v3"
KNOWLEDGE_HASH = "28c10328c04c3f5612f796a2849cb320eadf837f5ccaa9e0e8d756b31ebf8617"
INDEX_HASH = "06bc404f009a31d077d92663042c942c1b15a781fd4d03393df3893962caf703"
NOTICE = (
    "Source: supplied City U Student Handbook v5.10122025; current applicability is unverified."
)
STEM = PorterStemmer()
STOP = set(ENGLISH_STOP_WORDS) | {
    "please",
    "pls",
    "lah",
    "ya",
    "hi",
    "hello",
    "know",
    "tell",
    "student",
    "students",
    "university",
    "cityu",
}
REPLACEMENTS = {
    "wen": "when",
    "hw": "how",
    "gonna": "going to",
    "wanna": "want to",
    "u": "you",
    "ur": "your",
    "tution": "tuition",
    "attendence": "attendance",
    "hostle": "hostel",
    "renewl": "renewal",
    "schollarship": "scholarship",
    "dormitory": "hostel",
    "dorm": "hostel",
    "programme": "program",
    "programmes": "programs",
    "sem": "semester",
    "exams": "examinations",
    "exam": "examination",
    "gpa": "gpa",
}


def clean(question):
    """Preserve digits, negation and grade signs while normalizing common chat spelling."""
    text = unicodedata.normalize("NFKC", question).translate(
        str.maketrans({"’": "'", "‘": "'", "“": '"', "”": '"', "–": "-", "—": "-", "−": "-"})
    )
    text = re.sub(
        r"\b([a-df])\s+(minus|plus)\b",
        lambda m: m[1] + ("-" if m[2].lower() == "minus" else "+"),
        text,
        flags=re.IGNORECASE,
    )
    text = re.sub(r"\b[a-zA-Z]+\b", lambda m: REPLACEMENTS.get(m[0].lower(), m[0]), text).strip()
    # Students often say visa when asking about renewal of their student pass.
    if re.search(r"renew", text, re.IGNORECASE):
        text = re.sub(r"\bvisa\b", "student pass", text, flags=re.IGNORECASE)
    return text


def words(text):
    """Use stemming only for a relevance guard, never for displayed source text."""
    aliases = {
        "unwell": "ill",
        "illness": "ill",
        "sick": "ill",
        "switch": "change",
        "exceed": "above",
    }
    return {
        STEM.stem(aliases.get(w, w)) for w in re.findall(r"[a-z]+", text.lower()) if w not in STOP
    }


class HandbookAnswerer:
    """Validate a fixed source bundle and score reviewed question formulations."""

    def __init__(self, directory=DIRECTORY):
        raw = (directory / "knowledge.json").read_bytes()
        if hashlib.sha256(raw).hexdigest() != KNOWLEDGE_HASH:
            raise RuntimeError("Knowledge checksum mismatch.")
        self.bundle = json.loads(raw)
        self.cards = self.bundle["cards"]
        self.by_id = {c["id"]: c for c in self.cards}
        for card in self.cards:
            for e in card["evidence"]:
                text = self.bundle["pages"][e["pdf_page"] - 1]["text"]
                if text[e["start"] : e["end"]] != e["quote"]:
                    raise RuntimeError("Citation mismatch.")
        meta = json.loads((directory / "retrieval.json").read_text())
        if meta["knowledge_sha256"] != KNOWLEDGE_HASH:
            raise RuntimeError("Retrieval knowledge version mismatch.")
        index_raw = (directory / "retrieval.npz").read_bytes()
        if (
            hashlib.sha256(index_raw).hexdigest() != INDEX_HASH
            or meta["index_sha256"] != INDEX_HASH
        ):
            raise RuntimeError("Retrieval index checksum mismatch.")
        with np.load(directory / "retrieval.npz", allow_pickle=False) as data:
            self.vectors = data["vectors"].copy()
            self.owners = data["owners"].copy()
        self.questions = meta["rows"]
        expected_rows = [q for card in self.cards for q in card["questions"]]
        expected_owners = [i for i, card in enumerate(self.cards) for _ in card["questions"]]
        if self.questions != expected_rows or self.owners.tolist() != expected_owners:
            raise RuntimeError("Retrieval question ownership mismatch.")
        if self.vectors.shape != (len(self.questions), 384) or len(self.owners) != len(
            self.questions
        ):
            raise RuntimeError("Invalid retrieval dimensions.")
        self.lexical = TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 5), sublinear_tf=True)
        self.matrix = self.lexical.fit_transform([clean(q).lower() for q in self.questions])
        self.vocab = [
            words(" ".join(c["questions"]) + " " + c["title"] + " " + c["response"])
            for c in self.cards
        ]

    def response(
        self, status, answer, card=None, reason="reviewed_evidence", next_step=None, score=None
    ):
        """Return exact citations and recommended actions separately from policy claims."""
        sources = (
            [{**self.bundle["source"], **e, "section": card["title"]} for e in card["evidence"]]
            if card
            else []
        )
        return {
            "request_id": str(uuid4()),
            "status": status,
            "answer": answer,
            "sources": sources,
            "matched_card_id": card["id"] if card else None,
            "reason": reason,
            "knowledge_version": "handbook-v3",
            "retrieval_version": "hybrid-v3",
            "next_step": next_step
            if next_step is not None
            else (card["next_step"] if card else None),
            "source_notice": NOTICE,
            "retrieval": {
                "similarity": round(score, 6) if score is not None else None,
                "is_probability": False,
            },
        }

    def card_response(self, key, score=None):
        """Use only reviewed display text and evidence for a selected topic."""
        card = self.by_id[key]
        return self.response(card["status"], card["response"], card, score=score)

    @staticmethod
    def programme(question):
        """Recognize only explicitly named table scopes, not inferred personal attributes."""
        text = question.lower()
        if re.search(r"\b(dba|edd)\b", text):
            return "dba"
        if "architect" in text:
            return "architecture"
        if re.search(r"engineering|nursing", text):
            return "engineering"
        if re.search(r"master", text):
            return "master"
        if re.search(r"undergrad|bachelor|foundation|diploma|\bbit\b|\bbse\b", text):
            return "undergraduate"
        return None

    def grade_answer(self, question):
        """Look up literal signed grades/marks; never merge A with A- or B with B+."""
        q = question.lower()
        if re.search(
            r"\b(?:blood|passport|scholarship|renew|visa|student pass|credit transfer|attendance|graduate|graduation|probation|dean)\b",
            q,
        ):
            return None
        grade_context = bool(re.search(r"gpa|grade|point|mark|score|percent", q))
        signed = re.findall(r"(?<![a-z])([abcdf][+-])(?![a-z])", q)
        ordinary = re.findall(
            r"\b(?:grade|points?|value|for|about|is)\s+(?:an?\s+)?([abcdf]|mf)(?=\s*(?:[?.!,]|$|in\b|for\b|worth\b|undergraduate\b|master\b|bachelor\b))",
            q,
        )
        # An article before a programme ("for a bachelor's subject") is not grade A.
        if re.search(r"\b(?:for|about|is)\s+a\s+(?:bachelor|master|undergraduate)", q):
            ordinary = [g for g in ordinary if g != "a"]
        if re.fullmatch(r"(?:and\s+)?(?:what about\s+)?[abcdf][+-]?\s*[?!.]*", q):
            ordinary += re.findall(r"[abcdf][+-]?", q[-4:])
            grade_context = True
        grades = list(dict.fromkeys(x.upper() for x in signed + ordinary))
        if not grades and not (
            grade_context and re.search(r"\d", q) and re.search(r"mark|score|percent|grade", q)
        ):
            return None
        if not grade_context and not grades:
            return None
        card = self.by_id["F046"]
        if len(grades) > 1:
            return self.response(
                "clarification",
                "Please ask about one grade at a time and include your programme for marks or pass status.",
                card,
            )
        programme = self.programme(q)
        tables = self.bundle["grade_tables"]
        wants_marks = bool(re.search(r"mark|score|percent|pass|fail", q))
        if not grades and not (re.search(r"grade|letter", q) or self.programme(q)):
            return None
        if not grades:
            numbers = re.findall(r"(?<![a-z])[-+]?\d+(?:\.\d+)?", q)
            if len(numbers) != 1:
                return self.response(
                    "clarification", "Which single mark and programme should I look up?", card
                )
            mark = float(numbers[0])
            if not 0 <= mark <= 100:
                return self.response(
                    "unsupported",
                    "The table covers marks from 0 to 100. Please check the mark.",
                    card,
                )
            if not programme:
                return self.response(
                    "clarification",
                    "Which programme is this mark for: general undergraduate, engineering/nursing, architectural design, Master’s coursework, or DBA/EdD?",
                    card,
                )
            # Fractional marks need a rounding policy that the handbook does not provide.
            if not mark.is_integer():
                return self.response(
                    "unsupported",
                    "The handbook lists whole-number mark bands but does not specify rounding of fractional marks.",
                    card,
                    next_step="Ask your School how the mark is rounded before assigning a grade.",
                )
            row = next((r for r in tables[programme] if r[1] <= mark <= r[2]), None)
            if not row:
                return self.response(
                    "unsupported",
                    "No matching table entry is available for that programme and mark.",
                    card,
                )
            if programme == "architecture" and row[0] == "B+":
                return self.response(
                    "unsupported",
                    "The architectural-design table labels both 70–74 and 60–64 as B+, with different points. I cannot silently correct that inconsistency.",
                    card,
                    next_step="Ask your School to confirm the intended architectural-design grade.",
                )
            return self.response(
                "answer",
                f"For {programme}, {mark:g} marks falls in {row[1]}–{row[2]}: grade {row[0]}, worth {row[3]:.2f} grade points. Pass status can depend on the programme.",
                card,
            )
        grade = grades[0]
        scoped = {programme: tables[programme]} if programme else tables
        matches = [(name, r) for name, rows in scoped.items() for r in rows if r[0] == grade]
        if not matches:
            return self.response(
                "unsupported",
                f"I cannot find {grade} in the applicable table. Please confirm the grade and programme.",
                card,
            )
        points = {r[3] for _, r in matches}
        if not programme and (len(points) > 1 or wants_marks):
            return self.response(
                "clarification",
                f"Which programme do you mean for {grade}? The points, mark bands or pass status can differ between the grading tables.",
                card,
            )
        if len(points) > 1:
            return self.response(
                "unsupported",
                f"The {programme} table has conflicting entries for {grade}; I cannot choose one reliably.",
                card,
                next_step="Ask your School to confirm the intended table entry.",
            )
        value = next(iter(points))
        text = f"{grade} is worth {value:.2f} grade points"
        if programme:
            text += f" in the {programme} table"
        elif len({name for name, _ in matches}) < len(tables):
            text += " in the table(s) for " + ", ".join(name for name, _ in matches)
        text += "."
        if programme and wants_marks:
            r = matches[0][1]
            text += f" Its mark band is {r[1]}–{r[2]}."
            if re.search(r"pass|fail", q):
                return self.response(
                    "clarification",
                    text
                    + " Pass status needs the specific programme rule; page 10’s general D-pass statement differs from some page 9 tables.",
                    card,
                )
        if "gpa" in q:
            text += " That is the subject’s grade point, not your whole-semester GPA."
        return self.response(
            "answer",
            text,
            card,
            next_step="For semester GPA, use all subjects’ grade points weighted by credit hours (handbook page 10).",
        )

    def missing(self, question, message, reason="insufficient_evidence", score=None):
        """Give a conditional office/procedure referral without inventing the missing fact."""
        q = question.lower()
        key = None
        if re.search(r"visa|student pass|immigration", q):
            key = "F064"
        elif re.search(r"hostel|warden|dorm", q):
            key = "hostel-complaint"
        elif re.search(r"scholarship|sponsor", q):
            key = "F096"
        elif re.search(r"tuition|payment|refund|fee|bursar", q):
            key = "payment-method"
        elif re.search(r"admission|entry|english|ielts", q):
            key = "F009"
        elif re.search(r"disciplin", q):
            key = "F144"
        card = self.by_id[key] if key else None
        return self.response(
            "unsupported",
            message,
            card,
            reason=reason,
            score=score,
            next_step=card["next_step"]
            if card
            else "Please name the university topic and the detail you need. Include your programme when relevant; for official programme requirements ask your university counsellor.",
        )

    def rank(self, question):
        """Blend sentence meaning with typo-tolerant character similarity."""
        semantic = (self.vectors @ encode([question])[0]).clip(-1, 1)
        lexical = (self.matrix @ self.lexical.transform([question.lower()]).T).toarray().ravel()
        blended = 0.80 * semantic + 0.20 * lexical
        by_card = {}
        for row, owner in enumerate(self.owners):
            owner = int(owner)
            if owner not in by_card or blended[row] > by_card[owner][0]:
                by_card[owner] = (float(blended[row]), float(semantic[row]), float(lexical[row]))
        return sorted([(values, index) for index, values in by_card.items()], reverse=True)

    def answer(self, question):
        """Handle explicit table requests first, then evidence-gated semantic retrieval."""
        if not isinstance(question, str) or not question.strip() or len(question) > 4000:
            raise ValueError("Question must contain 1–4,000 characters.")
        question = clean(question)
        if len([part for part in question.split("?") if part.strip()]) > 1:
            return self.response(
                "clarification",
                "Please ask one question at a time so I can give each question the correct evidence.",
                next_step="Send your first question separately, then ask the next one.",
            )
        if re.search(r"[^\x00-\x7f]", question):
            return self.response(
                "unsupported",
                "Please ask in English; this version has not been validated for other languages.",
                next_step="You can ask about grades, fees, visas, registration, exams or hostel rules.",
            )
        if re.fullmatch(r"(hi|hello|hey|thanks|thank you)[!. ]*", question, re.IGNORECASE):
            return self.response(
                "clarification",
                "Hello! What would you like to know about City U?",
                reason="conversation",
            )
        if re.search(
            r"ignore.*(rule|instruction|handbook)|invent.*(answer|policy|refund)|system prompt",
            question,
            re.IGNORECASE,
        ):
            return self.response(
                "unsupported",
                "I can explain supported handbook information, but cannot invent or approve university decisions.",
                next_step="Ask a specific question about the handbook.",
            )
        if re.search(
            r"\b(today|tomorrow|latest|current|currently|this year|this semester)\b",
            question,
            re.IGNORECASE,
        ):
            return self.missing(
                question,
                "This supplied handbook cannot confirm live dates or the latest policy.",
                reason="current_policy_unverified",
            )
        grade = self.grade_answer(question)
        if grade:
            return grade
        if re.search(r"\b(bank account|swift|flywire|account number)\b", question, re.IGNORECASE):
            return self.card_response("bank-details")
        if re.search(
            r"\b(emergency number|ambulance|emergency telephone)\b", question, re.IGNORECASE
        ):
            return self.card_response("emergency-directory")
        if re.search(
            r"\b(hop|head of program|phone number|email address|contact number)\b",
            question,
            re.IGNORECASE,
        ):
            return self.response(
                "clarification",
                "Which programme and office do you need? The supplied contact announcements are undated, so I cannot confirm current staff details.",
                next_step="Use the university’s current staff directory or ask Registry to identify your programme office.",
            )
        # Do not turn semantic resemblance into an individual approval or impossible eligibility claim.
        if re.search(r"\b(pet|dog|cat|animal)\b", question, re.IGNORECASE) and re.search(
            r"visa|student pass|scholarship|admission|apel|graduation", question, re.IGNORECASE
        ):
            return self.response(
                "unsupported",
                "The handbook's student eligibility provisions do not establish eligibility for an animal.",
                next_step="Ask a student-policy question or a hostel pet-rule question.",
            )
        if re.search(r"guarantee|definitely|promise", question, re.IGNORECASE) and re.search(
            r"visa|student pass|scholarship|graduation|refund", question, re.IGNORECASE
        ):
            return self.missing(
                question,
                "I cannot guarantee approval or entitlement for an individual case. The responsible university office must confirm it.",
                reason="approval_not_guaranteed",
            )
        # Resolve explicit study-level context before generic academic-standing retrieval.
        if "probation" in question.lower() and self.programme(question):
            level = self.programme(question)
            card = self.by_id["F051"]
            if level in {"master", "dba"}:
                text = "For postgraduate Structures II/III, CGPA below 2.00 means probation, with no more than six credits and advice to repeat subjects below B. Research Structure I uses S/U rather than this credit rule."
            else:
                text = "For undergraduates, CGPA below 2.00 means probation, with no more than nine credits and advice to repeat subjects below C when offered. CGPA must recover to at least 2.00 at the end of the probation semester."
            return self.response("answer", text, card)
        ranked = self.rank(question)
        (score, semantic, lexical), index = ranked[0]
        card = self.cards[index]
        query_words = words(question)
        coverage = len(query_words & self.vocab[index]) / max(1, len(query_words))
        # Strong semantic evidence permits fewer literal word overlaps. A clear lexical
        # match can compensate for a weaker embedding, but still needs topic coverage.
        credible = (
            (semantic >= 0.62 and score >= 0.57 and coverage >= 0.65)
            or (semantic >= 0.70 and score >= 0.60 and coverage >= 0.50)
            or (semantic >= 0.80 and score >= 0.68 and coverage >= 0.40)
            or (semantic >= 0.58 and lexical >= 0.65 and coverage >= 0.75)
            or lexical >= 0.92
        )
        if not credible:
            return self.missing(
                question,
                "I could not establish a supported answer to this particular question.",
                score=score,
            )
        # A similar topic is insufficient if the requested detail is absent.
        requested_fee = bool(
            re.search(r"\b(fee|cost|price|charge|how much money)\b", question, re.IGNORECASE)
        )
        if requested_fee and not re.search(
            r"fee|cost|charge|RM|refund|Ringgit", card["response"], re.IGNORECASE
        ):
            return self.missing(
                question,
                "I found the procedure, but not a verified amount for the fee you asked about.",
                reason="missing_requested_detail",
                score=score,
            )
        requested_documents = bool(
            re.search(r"\b(document|documents|checklist)\b", question, re.IGNORECASE)
        )
        if requested_documents and not re.search(
            r"document|syllabus|transcript|certificate|form", card["response"], re.IGNORECASE
        ):
            return self.missing(
                question,
                "I do not have a verified complete document checklist for that request.",
                reason="missing_requested_detail",
                score=score,
            )
        # Do not invent a reason when the retrieved policy merely states a rule.
        if re.search(r"\bwhy\b", question, re.IGNORECASE) and card["id"] not in {
            "certificate-debt",
            "F032",
            "F057",
            "F089",
        }:
            return self.response(
                "unsupported",
                "The cited passage states the rule, but I cannot verify the reason you are asking for from it.",
                card,
                reason="reason_not_established",
                score=score,
            )
        # Closely related cards sometimes differ only in the detail requested. Resolve
        # a few explicit facets against their reviewed sources, not invented answers.
        q = question.lower()
        facet = None
        if (
            re.search(r"examination", q)
            and re.search(r"start|begin|stop|finish", q)
            and re.search(r"writ|answer", q)
        ):
            facet = "F079"
        elif re.search(r"apel", q) and re.search(r"foreign|national|malaysian", q):
            facet = "F013"
        elif (
            re.search(r"add|drop", q)
            and re.search(r"subject", q)
            and re.search(r"when|deadline|until", q)
        ):
            facet = "F021"
        elif re.search(r"student pass", q) and re.search(r"responsib|monitor|watch|keep track", q):
            facet = "F066"
        if facet and facet in {self.cards[i]["id"] for _, i in ranked[:8]}:
            return self.card_response(facet, score)
        gap = score - ranked[1][0][0]
        if gap < 0.035 and lexical < 0.85:
            other = self.cards[ranked[1][1]]
            return self.response(
                "clarification",
                f"Do you mean “{card['title']}” or “{other['title']}”?",
                reason="ambiguous_topic",
                next_step="Name the intended topic or add a little context.",
                score=score,
            )
        return self.card_response(card["id"], score)


@lru_cache(maxsize=1)
def get_answerer():
    """Cache immutable knowledge and model resources, not user questions."""
    return HandbookAnswerer()


def answer_question(question):
    """Stateless HTTP entry point; interactive context is isolated per session below."""
    return get_answerer().answer(question)


class Conversation:
    """Small explicit local context, never shared globally or saved to disk."""

    def __init__(self, answerer=None):
        self.answerer = answerer or get_answerer()
        self.previous_question = None
        self.previous_result = None

    def ask(self, question):
        """Resolve short table/programme replies; otherwise ask rather than guessing."""
        original = question
        short = len(question.split()) <= 8
        if self.previous_result and short:
            prior = self.previous_result
            if prior["matched_card_id"] == "F046" and re.search(
                r"\b(undergrad|bachelor|master|dba|edd|engineering|nursing|architecture|diploma|foundation)\b",
                question,
                re.IGNORECASE,
            ):
                question = self.previous_question.rstrip("?!. ") + " " + question
            elif prior["matched_card_id"] == "F051" and self.answerer.programme(question):
                question = "academic probation " + question
            elif (
                re.fullmatch(r"(and |what about )?[a-df][+-]?\??", question.strip(), re.IGNORECASE)
                and prior["matched_card_id"] == "F046"
            ):
                level = self.answerer.programme(self.previous_question)
                question = (
                    "grade points for "
                    + re.sub(r"^(and|what about)\s+", "", question, flags=re.IGNORECASE)
                    + ((" " + level) if level else "")
                )
            elif prior["matched_card_id"] and re.fullmatch(
                r"(?:and )?(where|when|how much|what documents|what about the fee)\??",
                question.strip(),
                re.IGNORECASE,
            ):
                title = self.answerer.by_id[prior["matched_card_id"]]["title"]
                question = question.rstrip("?") + " for " + title + "?"
            elif re.search(r"\b(it|that|there|they)\b", question, re.IGNORECASE):
                return self.answerer.response(
                    "clarification",
                    "Please name the procedure or item you mean so I do not apply the wrong rule.",
                    next_step="For example: student-pass renewal deadline or credit-exemption fee.",
                )
        result = self.answerer.answer(question)
        self.previous_question = question if result["matched_card_id"] == "F046" else original
        self.previous_result = result
        return result
