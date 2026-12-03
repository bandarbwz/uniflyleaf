"""Bounded language normalization for policy facts, never similarity-as-entailment."""

import re
from collections import Counter

from university_api.evidence_v2 import STEMMER

# General grammatical equivalents, applied symmetrically to source and proposal.
FORMS = (
    (r"\b(?:shall be required to|are required to|is required to|have to|has to)\b", "must"),
    (
        r"\b(?:will be allowed to|are allowed to|is allowed to|are permitted to|is permitted to)\b",
        "may",
    ),
    (
        r"\b(?:is not permitted to|are not permitted to|are not allowed to|is not allowed to)\b",
        "must not",
    ),
    (r"\b(?:prior to|in advance of)\b", "before"),
    (r"\bcommencement of\b", "start of"),
    (r"\b(?:examinations?|exams?)\b", "exam"),
    (
        r"\b(?:got to|get to|reached|reaches|reach|arrived at|arrive at|arrived in|arrive in)\b",
        "arrive",
    ),
    (r"\b(?:pre[\s-]*paid)\b", "prepaid"),
    (r"\btuition fees?\b", "tuition"),
    (r"\b(?:at the discretion of)\b", "subject to decision by"),
    (r"\bmay be accepted as grounds for\b", "may justify"),
    (r"\b(?:in order to)\b", "to"),
    (r"\b(?:where|provided that)\b", "if"),
    (r"\b(?:legitimate|valid)\b", "valid"),
    (r"\b(?:paied)\b", "paid"),
)
NUMBERS = dict(
    zip(
        ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten"],
        range(11),
    )
)
STOP = {
    "a",
    "an",
    "the",
    "to",
    "of",
    "for",
    "by",
    "in",
    "on",
    "at",
    "as",
    "that",
    "which",
    "their",
    "your",
    "his",
    "her",
    "he",
    "she",
    "it",
    "its",
    "be",
    "been",
    "being",
    "is",
    "are",
    "was",
    "were",
    "would",
    "will",
    "shall",
    "students",
    "student",
    "you",
    "i",
    "we",
    "our",
    "my",
    "they",
    "them",
    "this",
    "these",
    "those",
    "any",
    "each",
}
GUARDS = re.compile(
    r"\b(?:not|no|without|unless|except|only|if|and|or|may|must|can|cannot|before|after|within|minimum|maximum|least|most|otherwise)\b|[<>]=?"
)


def normalized(text):
    text = text.casefold().replace("’", "'")
    text = re.sub(r"n['’]t\b", " not", text)
    for pattern, value in FORMS:
        text = re.sub(pattern, value, text)
    text = re.sub(r"\b(" + "|".join(NUMBERS) + r")\b", lambda m: str(NUMBERS[m[0]]), text)
    text = re.sub(r"\b(\d+) \(\1\)", r"\1", text)
    return text


def concepts(text):
    return Counter(
        STEMMER.stem(w) for w in re.findall(r"[^\W_]+", normalized(text)) if w not in STOP
    )


def verified_paraphrase(proposal, source):
    """Accept a lossless proposition with stable actors, guards and quantities.

    Multiple amounts and modal propositions remain on the original-wording path:
    bag-of-concepts equality must not swap fees, roles, or separate obligations.
    """
    p, s = normalized(proposal), normalized(source)
    if not p.strip() or set(concepts(p)) != set(concepts(s)):
        return False
    if Counter(GUARDS.findall(p)) != Counter(GUARDS.findall(s)):
        return False
    quantities = lambda t: re.findall(r"\d+(?:\.\d+)?", t)
    if quantities(p) != quantities(s) or len(set(quantities(s))) > 1:
        return False
    # Preserve the actor and object around the policy predicate. Moving a
    # condition is safe; reversing who owes whom is not.
    modal = r"\b(?:may|must|can|cannot)\b"
    if len(re.findall(modal, s)) != 1 or len(re.findall(modal, p)) != 1:
        return False

    def bound_guards(text):
        return sorted(
            (marker, tuple(sorted(concepts(body).items())))
            for marker, body in re.findall(
                r"\b(before|after|within|if|unless|except|without)\b([^,.;!?]*)", text
            )
        )

    if bound_guards(p) != bound_guards(s):
        return False

    def roles(t):
        match = re.search(modal, t)
        if not match:
            return None
        before, after = t[: match.start()], t[match.end() :]
        # A fronted if-clause is a guard, not the actor of the main rule.
        before = before.rsplit(",", 1)[-1]
        actors = re.findall(
            r"\b(?:student|students|you|university|library|staff|lecturer|dean)\b", before
        )
        actor = actors[-1] if actors else ""
        actor = "student" if actor in {"students", "you"} else actor
        targets = re.findall(r"\b(?:university|library|staff|lecturer|dean)\b", after)
        return actor, targets

    return roles(p) == roles(s)


def question_parts(question):
    """Find explicit requests without interpreting statements as university facts."""
    interrogative = r"(?:can|could|may|will|would|should|must|do|does|did|is|are|am|how|what|when|where|why|who|whether|i need)"
    chunks = re.split(
        r"[?؟]\s*|[,;]?\s+\b(?:and|or|also|but)\b\s+(?=" + interrogative + r"\b)",
        question,
        flags=re.IGNORECASE,
    )
    result = []
    for chunk in chunks:
        sentences = re.split(r"(?<=[.!])\s+", chunk.strip())
        requested = [
            s
            for s in sentences
            if re.search(
                r"^(?:"
                + interrogative
                + r")\b|\b(?:can|could|will|would|should|must) (?:i|we|you|students|the university)\b|\b(?:how much|how many|can sit|can pay)\b",
                s,
                re.IGNORECASE,
            )
        ]
        result.extend(requested)
    return list(dict.fromkeys(result or [question.strip()]))[:12]


def coverage_for(question, coverage, cited):
    """Retain paraphrased requests and surface missing rows instead of dropping them."""
    parts = question_parts(question)
    covered = set()
    rows = []
    for row in coverage:
        text = row["request"].strip()
        if not text:
            continue
        wanted = set(concepts(text))
        scores = [
            len(wanted & set(concepts(part))) / max(1, len(wanted | set(concepts(part))))
            for part in parts
        ]
        if scores and max(scores) >= 0.25:
            covered.add(scores.index(max(scores)))
        elif parts:
            # Semantic similarity binds a paraphrased information request to
            # the user's request only. It never verifies a policy or claim.
            from university_api.student_guidance import similarities

            related = similarities(text, parts)
            if max(related) >= 0.55:
                covered.add(int(related.argmax()))
        row = dict(row)
        support = [cited[key] for key in row["evidence"] if key in cited]
        if row["supported"] and support:
            # A charge or a registration procedure alone cannot establish a
            # permission. Verify the requested type of consequence separately.
            if row["kind"] == "permission" and not any(
                re.search(r"\b(?:may|can|must|allowed|permitted|required)\b", normalized(p))
                for p in support
            ):
                row["supported"] = False
            if row["kind"] == "consequence":
                ignored = set(
                    concepts(
                        "what how will would can could do does happen affect effect result consequence studies university student"
                    )
                )
                targets = set(concepts(text)) - ignored
                if targets and not targets.intersection(set(concepts(" ".join(support)))):
                    row["supported"] = False
        rows.append(row)
    for index, part in enumerate(parts):
        if index not in covered:
            rows.append({"request": part, "kind": "fact", "supported": False, "evidence": []})
    return rows


def gap_description(request, kind):
    """Describe the missing answer without echoing unedited student prose."""
    clean = request.strip().rstrip("?")
    informal = re.search(
        r"\b(?:agin|smthing|sem|wanna|effect|paied|monay|moany|uni|lah|ah)\b", clean, re.IGNORECASE
    )
    if (
        not informal
        and len(clean) <= 180
        and re.match(
            r"^(?:will|would|can|could|does|do|how|what|when|where|is|am|are)\b",
            clean,
            re.IGNORECASE,
        )
    ):
        return (
            "The cited handbook does not establish an answer to: “"
            + clean[:1].upper()
            + clean[1:]
            + "?”"
        )
    if kind == "guarantee":
        return "The requested guarantee is not established by the cited handbook."
    if kind == "eligibility":
        return "Your individual eligibility is not established by the cited handbook."
    if kind == "consequence":
        return "The requested effect on your studies is not established by the cited handbook."
    return "One requested detail is not established by the cited handbook."


def personal_facts(history, question):
    """Retain only explicit, relevant student scope, with the latest correction winning."""
    latest = {}
    patterns = {
        "student_scope": r"\bI(?: am|['’]m) (?:an? )?(?:international|foreign|local) student\b",
        "programme": r"\bI(?: am|['’]m) (?:an? )?(?:undergraduate|postgraduate|foundation|diploma|bachelor|master|doctoral|PhD) student\b",
    }
    for turn in [*(t["content"] for t in history[-8:] if t["role"] == "user"), question]:
        for name, pattern in patterns.items():
            for match in re.finditer(pattern, turn, re.IGNORECASE):
                latest[name] = match[0]
    return list(latest.values())
