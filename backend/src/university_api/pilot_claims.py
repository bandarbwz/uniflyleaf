"""Statement-level review candidates from the currently admitted local corpus."""

import re
from decimal import Decimal
from uuid import UUID, uuid5

import numpy as np


LAYOUT_BREAK = re.compile(r"[\n•\uf020\uf0b7]+")
MONEY = re.compile(r"\b(RM|MYR)\s*(\d+(?:,\d{3})*(?:\.\d+)?)\b", re.I)


def distinct_passages(text):
    return [part.strip() for part in LAYOUT_BREAK.split(text) if part.strip()]


def amount_anchored_paraphrase(proposed, previous, similarity):
    if similarity is None or similarity < .60:
        return False
    def amounts(text):
        return {Decimal(number.replace(",", "")) for _, number in MONEY.findall(text)}
    values = amounts(proposed)
    if not values:
        return False
    generic = {"with", "students", "student", "shall", "should", "must", "more",
               "than", "from", "policy", "university", "amount", "paid", "payment"}
    def keywords(text):
        return set(re.findall(r"[a-z]{4,}", text.lower())) - generic
    proposed_terms = keywords(proposed)
    return any(values == amounts(part) and len(proposed_terms & keywords(part)) >= 2
               for part in distinct_passages(previous))


def statement_units(grouped, draft):
    """Keep source-page provenance and avoid splitting decimals or numbered list prefixes."""
    units = []
    for block in grouped:
        sentences = re.split(r"(?<!\d\.)(?<=[.!?。！？])\s+", block["text"])
        for text in sentences:
            text = text.strip()
            if not text:
                continue
            units.append({"id": str(uuid5(UUID(draft["id"]), f"{draft['revision']}:{len(units)}:{block['page']}:{text}")),
                          "page": block["page"], "text": text,
                          # A multi-line table or a compound statement needs a manual
                          # source revision, not automatic passage-wide supersession.
                          "statement": not block.get("fragmented") and len(distinct_passages(text)) == 1 and ";" not in text and len(text) <= 500})
    return units


def semantic_pairs(tenant, proposed, registered, *, bounded=False):
    """Embed freshly admitted text only. Return near neighbours, never a policy verdict."""
    if not proposed or not registered:
        return {}
    from university_api.onnx_retrieval import owner_source_vectors, publication_vectors

    def vectors(rows, *, published=False):
        entries = [(row["id"], row["text"]) for row in rows]
        return (publication_vectors(tenant, entries) if bounded
                else owner_source_vectors(tenant, entries, published=published))

    # Both lexical and semantic review still cover every relevant source.
    # Bound the dense working matrix without selecting a smaller corpus.
    left, right = vectors(proposed), vectors(registered, published=True)
    candidates = {}
    for start in range(0, len(left), 32):
        rows = left[start:start + 32] @ right.T
        for i, row in enumerate(rows, start):
            for j in np.flatnonzero(row >= .60):
                score = float(row[j])
                if score >= .77 or amount_anchored_paraphrase(proposed[i]["text"], registered[j]["text"], score):
                    candidates[i, int(j)] = score
                    if len(candidates) > 70:
                        # Each distinct semantic hit generates a review flag.
                        # The publisher already refuses more than 70 flags.
                        return candidates
    return candidates
