"""Versioned normalization improvements; never change v1's saved-model behavior."""

from functools import lru_cache

import nltk
from nltk.corpus import wordnet

from university_nlp.preprocessing import word_tokens


@lru_cache(maxsize=8192)
def _safe_lemmas(text: str) -> tuple[str, ...]:
    """Use WordNet's first valid base form instead of its shortest possible lemma.

    WordNetLemmatizer chooses the shortest lemma, causing the noun 'pass' to become
    'pas'. Public wordnet.morphy prefers the supplied form if it is already valid.
    This is a general morphological correction, not a question-to-category rule.
    """
    tokens = word_tokens(text)
    result = []
    for token, tag in nltk.pos_tag(tokens) if tokens else []:
        # Keep thresholds, course identifiers, grade signs, and negation intact.
        if token.isalpha() and token not in {"not", "no", "never", "without"}:
            pos = {"J": "a", "V": "v", "N": "n", "R": "r"}.get(tag[:1], "n")
            token = wordnet.morphy(token, pos) or token
        result.append(token)
    return tuple(result)


def safe_lemma_tokens(text: str) -> list[str]:
    """Expose a fresh list for vectorizers and readable inference diagnostics."""
    return list(_safe_lemmas(text))


def surface_text(text: str) -> str:
    """Normalize noise while retaining inflections for character n-gram features."""
    return " ".join(word_tokens(text))
