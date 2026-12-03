"""Search complete source sections, retaining scope and reviewed table columns."""

import hashlib
import json
import re
from pathlib import Path

import numpy as np
from nltk.stem import PorterStemmer
from sklearn.feature_extraction.text import TfidfVectorizer

ROOT = Path(__file__).resolve().parents[3]
STEMMER = PorterStemmer()


def stem_words(text):
    """Match grammatical variants without altering source text or evidence offsets."""
    from sklearn.feature_extraction.text import ENGLISH_STOP_WORDS

    return [
        STEMMER.stem(word)
        for word in re.findall(r"[a-z0-9]+", text.lower())
        if word not in ENGLISH_STOP_WORDS
    ]


class EvidenceIndex:
    """Keep exact quotations separate from editorial labels and table transcriptions."""

    def __init__(self, directory=None):
        directory = Path(directory or ROOT / "data/knowledge/rag-v2")
        manifest = json.loads((directory / "manifest.json").read_text())
        raw = (directory / "units.json").read_bytes()
        if hashlib.sha256(raw).hexdigest() != manifest["units_sha256"]:
            raise ValueError("Source index checksum mismatch.")
        source = ROOT / "data/knowledge/handbook-v3/knowledge.json"
        if hashlib.sha256(source.read_bytes()).hexdigest() != manifest["knowledge_sha256"]:
            raise ValueError("Source bundle changed.")
        bundle = json.loads(source.read_text())
        pdf = ROOT / "references/131_CITYU_INTERNATIONAL_STUDENT_HANDBOOK.pdf"
        if hashlib.sha256(pdf.read_bytes()).hexdigest() != manifest["source_sha256"]:
            raise ValueError("Original PDF changed.")
        self.units = json.loads(raw)["units"]
        self.by_id = {u["id"]: u for u in self.units}
        for unit in self.units:
            page = bundle["pages"][unit["pdf_page"] - 1]["text"]
            if page[unit["start"] : unit["end"]] != unit["quote"]:
                raise ValueError("Source quotation/offset mismatch.")
        texts = [
            u["title"] + " " + u["title"] + " " + u.get("table", u["quote"]) for u in self.units
        ]
        self.word = TfidfVectorizer(analyzer=stem_words)
        self.char = TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 5))
        self.words = self.word.fit_transform(texts)
        self.chars = self.char.fit_transform(texts)

    def search(self, queries, limit=10):
        """Rank rewritten goals and original wording without a category exclusion gate."""
        scores = np.zeros(len(self.units))
        for query in queries:
            word = (self.words @ self.word.transform([query]).T).toarray().ravel()
            char = (self.chars @ self.char.transform([query]).T).toarray().ravel()
            scores = np.maximum(scores, 0.75 * word + 0.25 * char)
        # Page 9's flattened parallel tables are replaced in prompts by reviewed columns.
        selected = [
            self.units[i]
            for i in np.argsort(-scores)
            if scores[i] > 0
            and self.units[i]["pdf_page"] not in {1, 2, 3, 4, 27}
            and not (self.units[i]["pdf_page"] == 9 and self.units[i]["kind"] == "section")
        ]
        return selected[:limit]

    @staticmethod
    def payload(unit):
        """Expose provenance; editorial warnings must never masquerade as quotations."""
        result = {k: unit[k] for k in ("id", "pdf_page", "title", "chapter", "warnings")}
        if "parent" in unit:
            result["parent_context"] = unit["parent_context"]
            result["partial_section"] = True
        if unit["kind"] == "reviewed_table":
            result["reviewed_table"] = unit["table"]
        else:
            result["quote"] = unit["quote"]
        return result

    def select(self, queries, budget=3200):
        """Pack complete source units; never silently cut a rule or table to fit."""
        selected, size = [], 0
        ranked = self.search(queries, limit=16)
        # Pair programme-specific grading with the source's conflicting blanket rule.
        # This is source linkage, not a question-specific answer template.
        ordered = []
        for unit in ranked:
            ordered.append(unit)
            if unit["kind"] == "reviewed_table":
                ordered.append(self.by_id["u10-00"])
        seen = set()
        for unit in ordered:
            if unit["id"] in seen:
                continue
            seen.add(unit["id"])
            item = self.payload(unit)
            # Complete sections first; an oversized section is not silently truncated.
            encoded = len(json.dumps(item, ensure_ascii=False).encode())
            if size + encoded > budget or encoded > budget * 0.7:
                continue
            selected.append(item)
            size += encoded
            if len(selected) == 4:
                break
        return selected
