"""Explainable text preparation shared by training and saved-model inference.

No vocabulary or statistics are learned here. TF-IDF learns those inside each
training fold. English rules are intentionally conservative: retain negation,
numbers, grade signs, and stopwords because they can change a student's intent.
"""

import html
import re
import unicodedata
from functools import lru_cache
from pathlib import Path

import nltk
from nltk.stem import PorterStemmer, WordNetLemmatizer

# Restrict noise removal to recognizable markup/addresses, not all punctuation.
HTML_TAG = re.compile(r"</?[A-Za-z][^>]*>")
URL = re.compile(r"\b(?:https?://|www\.)[^\s<>]+", re.IGNORECASE)
EMAIL = re.compile(r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b", re.IGNORECASE)
# This is a limited privacy safeguard, not a general personal-data detector.
PHONE = re.compile(r"(?<!\w)(?:\+?60[ -]?1\d|01\d)[ -]?\d{3,4}[ -]?\d{4}(?!\w)")
TOKEN = re.compile(
    r"(?:>=|<=|!=|>|<|=)|\d+(?:\.\d+)?%?|[a-z][a-z0-9]*(?:[-_][a-z0-9]+)*(?:[+-](?![a-z0-9]))?"
)
ABBREVIATIONS = {
    "pls": "please",
    "plz": "please",
    "u": "you",
    "ur": "your",
    "r": "are",
    "b4": "before",
    "thx": "thanks",
    "tq": "thank you",
}


def configure_nltk(root: Path) -> None:
    """Use the project's downloaded resources; never download during prediction."""
    resource_dir = str(root / ".nltk_data")
    if resource_dir not in nltk.data.path:
        nltk.data.path.insert(0, resource_dir)
    try:
        # Exercise both resources now so missing files fail with a useful message.
        nltk.pos_tag(["students"])
        WordNetLemmatizer().lemmatize("students")
    except LookupError as error:
        raise RuntimeError("Missing local NLTK resources; follow docs/environment.md.") from error


def mask_pii(text: str) -> str:
    """Mask recognized emails and Malaysian mobile numbers without saving originals."""
    return PHONE.sub(" phonecontact ", EMAIL.sub(" emailcontact ", text))


def normalize_text(text: str) -> str:
    """Normalize noise and common English chat forms while preserving policy clues."""
    if not isinstance(text, str):
        raise TypeError("Question must be a string.")
    # Unicode normalization makes full-width letters and curly quotes predictable.
    text = html.unescape(unicodedata.normalize("NFKC", text)).replace("’", "'")
    text = text.replace("≥", ">=").replace("≤", "<=").replace("≠", "!=")
    text = mask_pii(URL.sub(" ", HTML_TAG.sub(" ", text))).lower()
    # Expand irregular negatives before the general n't rule (won't -> will not).
    for short, long in {"won't": "will not", "can't": "can not", "shan't": "shall not"}.items():
        text = re.sub(r"\b" + re.escape(short) + r"\b", long, text)
    text = re.sub(r"\bcannot\b", "can not", text)
    text = re.sub(r"n['’]t\b", " not", text)
    for suffix, expansion in {"'re": " are", "'ve": " have", "'ll": " will", "'m": " am"}.items():
        text = re.sub(re.escape(suffix) + r"\b", expansion, text)
    # 's and 'd are ambiguous (possessive/is/has, had/would), so do not guess.
    text = re.sub(
        r"\b(?:" + "|".join(ABBREVIATIONS) + r")\b",
        lambda match: ABBREVIATIONS[match.group()],
        text,
    )
    return re.sub(r"\s+", " ", text).strip()


def word_tokens(text: str) -> list[str]:
    """Keep readable word tokens, numbers, comparison operators, and grades such as B+."""
    return TOKEN.findall(normalize_text(text))


@lru_cache(maxsize=8192)
def _lemma_tokens(text: str) -> tuple[str, ...]:
    """Cache deterministic linguistic work, not fitted data or model predictions."""
    tokens = word_tokens(text)
    if not tokens:
        return ()
    lemmatizer = WordNetLemmatizer()
    output = []
    for token, tag in nltk.pos_tag(tokens):
        # Leave numbers, course codes, operators, and grade signs exactly intact.
        if token.isalpha():
            part_of_speech = {"J": "a", "V": "v", "N": "n", "R": "r"}.get(tag[:1], "n")
            token = lemmatizer.lemmatize(token, part_of_speech)
        output.append(token)
    return tuple(output)


def lemma_tokens(text: str) -> list[str]:
    """Return a fresh token list for the Scikit-learn vectorizer."""
    return list(_lemma_tokens(text))


def normalization_comparison(text: str) -> dict:
    """Supply the assignment's sample-based stemming/lemmatization comparison."""
    words = word_tokens(text)
    stemmer = PorterStemmer()
    return {
        "raw": mask_pii(text),
        "normalized": normalize_text(text),
        "words": words,
        "stems": [stemmer.stem(word) if word.isalpha() else word for word in words],
        "lemmas": lemma_tokens(text),
    }
