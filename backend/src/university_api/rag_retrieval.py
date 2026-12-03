"""Retrieve actual handbook passages; candidates are evidence, not generated answers."""

import hashlib
import json
import re
from pathlib import Path

import numpy as np
from sklearn.feature_extraction.text import ENGLISH_STOP_WORDS, TfidfVectorizer

from university_api.answering_v3 import KNOWLEDGE_HASH
from university_api.semantic_v3 import encode
from university_api.university_requests import CITY_ID

ROOT = Path(__file__).resolve().parents[3]
DIRECTORY = ROOT / "data/knowledge/rag-v1"


class PassageRetriever:
    """Search source passages directly, without filtering by a classifier label."""

    def __init__(self, directory=DIRECTORY):
        original = (ROOT / "data/knowledge/handbook-v3/knowledge.json").read_bytes()
        if hashlib.sha256(original).hexdigest() != KNOWLEDGE_HASH:
            raise RuntimeError("Handbook bundle integrity check failed.")
        self.source = json.loads(original)
        manifest = json.loads((directory / "manifest.json").read_text())
        for filename, expected in manifest["files"].items():
            if filename not in {"passages.json", "vectors.npz"}:
                raise RuntimeError("Unexpected index file.")
            if hashlib.sha256((directory / filename).read_bytes()).hexdigest() != expected:
                raise RuntimeError("Passage index integrity check failed.")
        if (
            set(manifest["files"]) != {"passages.json", "vectors.npz"}
            or manifest["knowledge_sha256"] != KNOWLEDGE_HASH
        ):
            raise RuntimeError("Unexpected index provenance.")
        self.passages = json.loads((directory / "passages.json").read_text())
        for passage in self.passages:
            page = self.source["pages"][passage["pdf_page"] - 1]["text"]
            if (
                passage["university_id"] != CITY_ID
                or page[passage["start"] : passage["end"]] != passage["quote"]
            ):
                raise RuntimeError("Passage citation mismatch.")
        with np.load(directory / "vectors.npz", allow_pickle=False) as data:
            self.vectors = data["vectors"].copy()
        if self.vectors.shape != (len(self.passages), 384) or not np.isfinite(self.vectors).all():
            raise RuntimeError("Invalid passage vectors.")
        self.lexical = TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 5), sublinear_tf=True)
        self.matrix = self.lexical.fit_transform(p["quote"] for p in self.passages)
        # Exact topic terms complement embeddings when nearby fee policies look alike.
        self.word_search = TfidfVectorizer(
            ngram_range=(1, 2), stop_words="english", sublinear_tf=True
        )
        self.word_matrix = self.word_search.fit_transform(
            self.search_text(p["quote"]) for p in self.passages
        )

    @staticmethod
    def topic_terms(text):
        """Keep content words so a policy matching several requested topics is not lost."""
        conversational = {"need", "join", "want", "know", "tell", "please"}
        return (set(re.findall(r"\b\w+\b", PassageRetriever.search_text(text).lower()))
                - ENGLISH_STOP_WORDS - conversational)

    @staticmethod
    def search_text(text):
        """Normalize common exam abbreviations equally in queries and source text."""
        text = re.sub(r"\bexams?\b", "examination", text, flags=re.IGNORECASE)
        text = re.sub(r"\bfinals\b", "final examination", text, flags=re.IGNORECASE)
        return re.sub(r"\b(pay|paid|payment|payments|fee|fees|tuition)\b", "fee", text, flags=re.IGNORECASE)

    def search(self, question, university_id=CITY_ID, limit=5):
        """Return bounded candidates with exact page evidence; no confidence guarantee."""
        if university_id != CITY_ID:
            raise ValueError("This university is not active. Submit an addition request first.")
        if not isinstance(question, str) or not question.strip() or len(question) > 4000:
            raise ValueError("Question must contain 1–4,000 characters.")
        if type(limit) is not int or not 1 <= limit <= 8:
            raise ValueError("Limit must be between 1 and 8.")
        semantic = self.vectors @ encode([question])[0]
        lexical = (self.matrix @ self.lexical.transform([question]).T).toarray().ravel()
        word = (
            (self.word_matrix @ self.word_search.transform([self.search_text(question)]).T)
            .toarray()
            .ravel()
        )
        # Reward coverage across topics, rather than repeated matches to one topic.
        # This applies to every query; no answer, page or university policy is hardcoded.
        terms = self.topic_terms(question)
        coverage = np.array([
            len(terms & self.topic_terms(p["quote"])) / max(len(terms), 1)
            for p in self.passages
        ])
        scores = 0.55 * semantic + 0.30 * word + 0.15 * lexical + 0.35 * coverage
        rows = np.argsort(-scores)[:limit]
        return [
            {
                **self.passages[i],
                "score": float(scores[i]),
                "source": self.source["source"],
                "candidate_only": True,
            }
            for i in rows
        ]
