"""Evaluate a scoped handbook condition and keep its evidence attached."""

import operator
import re
from dataclasses import dataclass
from decimal import Decimal

from university_api.evidence_v2 import STEMMER
from university_api.policy_language import normalized

# Only fixed-length units are convertible. Calendar months and semesters are
# intentionally absent because their duration depends on the reference date.
SECONDS = {"second": 1, "minute": 60, "hour": 3600, "day": 86400, "week": 604800}
OPERATORS = {
    "within": operator.le,
    "at most": operator.le,
    "no more than": operator.le,
    "less than": operator.lt,
    "at least": operator.ge,
    "no less than": operator.ge,
    "more than": operator.gt,
}
NUMBER = r"[0-9]{1,8}(?:\.[0-9]{1,6})?"
NUMBER_WORD = r"(?:zero|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|fourteen|fifteen|sixteen|seventeen|eighteen|nineteen|twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety)(?:[ -](?:one|two|three|four|five|six|seven|eight|nine))?"
DURATION = rf"(?P<value>{NUMBER}|{NUMBER_WORD}(?: \([0-9]+\))?) (?P<unit>seconds?|minutes?|hours?|days?|weeks?)"
BOUND = (
    rf"(?P<action>[^,.;?!]+?) (?P<operator>{'|'.join(OPERATORS)})(?: (?:the )?first)? "
    rf"{DURATION} (?P<direction>before|after) (?P<event>[^,.;?!]+?)"
)
OUTCOME = (
    r"(?P<outcome>(?:will (?:not )?be allowed to|may(?: not)?|can(?:not)?|must(?: not)?) [^,;!?]+)"
)
RULE_FORMS = (
    re.compile(rf"^Students? who {BOUND} {OUTCOME}\.?$", re.IGNORECASE),
    re.compile(
        rf"^If (?:students?|you) {BOUND}, (?:students?|they|you) {OUTCOME}\.?$", re.IGNORECASE
    ),
)
OBSERVATION = re.compile(
    rf"^I (?P<action>[^,.;?!]+?) {DURATION} (?P<direction>before|after) (?P<event>[^,.;?!]+)\.?$",
    re.IGNORECASE,
)
ONES = [
    "zero",
    "one",
    "two",
    "three",
    "four",
    "five",
    "six",
    "seven",
    "eight",
    "nine",
    "ten",
    "eleven",
    "twelve",
    "thirteen",
    "fourteen",
    "fifteen",
    "sixteen",
    "seventeen",
    "eighteen",
    "nineteen",
]
TENS = ["twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety"]
AMBIGUITY = re.compile(
    r"\b(?:never|not|without|unless|except|provided|subject to|only if|if|or|and|about|around|approximately|at least|at most|less than|more than|no more than|nearly|almost)\b",
    re.IGNORECASE,
)


def _quantity(text):
    if re.fullmatch(NUMBER, text):
        return Decimal(text)
    words, separator, digits = text.strip(")").partition(" (")
    parts = words.lower().replace("-", " ").split()
    if parts[0] in TENS and (len(parts) == 1 or len(parts) == 2 and parts[1] in ONES[1:10]):
        spelled = (TENS.index(parts[0]) + 2) * 10 + (ONES.index(parts[1]) if len(parts) == 2 else 0)
    elif len(parts) == 1 and parts[0] in ONES:
        spelled = ONES.index(parts[0])
    else:
        return None
    return Decimal(spelled) if not separator else Decimal(digits) if spelled == int(digits) else None


def _words(text):
    return " ".join(STEMMER.stem(word) for word in re.findall(r"[^\W_]+", text.casefold()))


def _event(text):
    # Compare the named event and its boundary, e.g. a session's start versus
    # its end. Do not use topical similarity to equate different events.
    match = re.fullmatch(
        r"(?:the )?(?:(?P<leading>start|beginning|commencement|end|completion) of (?:the )?)?"
        r"(?P<name>[a-z][a-z' -]*?)(?: (?:(?:has|had) )?(?P<trailing>began|begins|started|starts|commenced|commences|ended|ends|completed|completes|finished|finishes))?",
        normalized(text.strip()),
    )
    if not match or AMBIGUITY.search(text):
        return None
    edge = match["leading"] or match["trailing"]
    if not edge:
        return None
    boundary = (
        "end"
        if edge
        in {"end", "completion", "ended", "ends", "completed", "completes", "finished", "finishes"}
        else "start"
    )
    name = _words(re.sub(r"\bexaminations?\b", "exam", match["name"]))
    return boundary, name


def _action(text):
    text = normalized(text)
    if AMBIGUITY.search(text) or "'" in text or "’" in text:
        return None
    verb, _, target = _words(
        re.sub(r"\bexaminations?\b", "exam", text, flags=re.IGNORECASE)
    ).partition(" ")
    if verb in {"arriv", "reach"}:
        verb = "arriv"
        target = re.sub(r"^(?:at |in )?(?:the )?", "", target)
    return verb, target


@dataclass(frozen=True)
class Duration:
    action: tuple[str, str]
    value: Decimal
    unit: str
    direction: str
    event: tuple[str, str]

    @property
    def seconds(self):
        return self.value * SECONDS[self.unit]

    @property
    def quantity(self):
        return f"{self.value:f} {self.unit}{'' if self.value == 1 else 's'}"

    @classmethod
    def read(cls, match):
        action = _action(match["action"])
        value = _quantity(match["value"])
        event = _event(match["event"])
        if action is None or value is None or event is None:
            return None
        return cls(
            action, value, match["unit"].lower().rstrip("s"), match["direction"].lower(), event
        )

    def same_scope(self, other):
        if self.direction != other.direction or self.event != other.event:
            return False
        verb, target = self.action
        other_verb, other_target = other.action
        if verb != other_verb:
            return False
        if target == other_target:
            return True
        # An arrival with no named place in the rule can refer to a place
        # explicitly tied to its named event (e.g. arriving at the exam hall).
        event_name = self.event[1]
        return (
            verb == "arriv"
            and not target
            and (
                other_target == event_name
                or other_target
                in {f"{event_name} {place}" for place in ("hall", "room", "venu", "site")}
            )
        )


@dataclass(frozen=True)
class Threshold:
    limit: Duration
    operator: str
    outcome: str

    @classmethod
    def read(cls, passage):
        for form in RULE_FORMS:
            match = form.fullmatch(passage)
            if match:
                outcome = match["outcome"].rstrip(".")
                # Negation in the leading modal is a consequence, not another condition.
                scoped_outcome = re.sub(
                    r"^(will|may|must) not ", r"\1 ", outcome, flags=re.IGNORECASE
                )
                limit = Duration.read(match)
                if limit and not AMBIGUITY.search(scoped_outcome):
                    return cls(limit, match["operator"].lower(), outcome)
        return None


@dataclass(frozen=True)
class ThresholdDecision:
    rule: Threshold
    fact: Duration
    satisfied: bool

    def answer(self, page):
        citation = f"[PDF p. {page}]"
        if self.satisfied:
            outcome = re.sub(r"\btheir\b", "your", self.rule.outcome, flags=re.IGNORECASE)
            return (
                f"Your reported time of {self.fact.quantity} meets the rule's "
                f"“{self.rule.operator} {self.rule.limit.quantity}” condition. "
                f"You {outcome}. {citation}"
            )
        return (
            f"Your reported time of {self.fact.quantity} does not meet the rule's "
            f"“{self.rule.operator} {self.rule.limit.quantity}” condition. {citation}"
        )


def compare_threshold(passage, reported_sentences):
    """Prove one comparison from a single express rule and stated measurement."""
    rule = Threshold.read(passage)
    if rule is None:
        return None
    observations = []
    for sentence in reported_sentences:
        text = normalized(sentence)
        if not text.endswith("?"):
            observations.append(text)
        # A declarative measurement embedded before a conversational question.
        # Keep conditions/negation; do not turn a hypothetical into an observation.
        match = re.search(r"\bi ([^,?]+)", text)
        if match and "," in text and not AMBIGUITY.search(text[:match.start()]):
            prefix = text[:match.start()]
            tail = text[match.end():]
            # Never discard a trailing condition, contradiction or correction.
            if not re.match(r",\s*(?:can|could|will|would|do|does|is|are|am|how|what|when|where|why)\b", tail):
                continue
            if prefix.strip(" ,") and rule.limit.event[1] not in _words(prefix):
                continue
            statement = "I " + re.sub(r"\s+(?:lah|ah|lor)$", "", match[1]).strip()
            if re.search(r"\bit (?:started|began|commenced|ended|finished)\b", statement):
                name = rule.limit.event[1]
                if name in _words(prefix):
                    statement = re.sub(r"\bit (?=(?:started|began|commenced|ended|finished)\b)", "the " + name + " ", statement)
                else:
                    continue
            observations.append(statement)
    facts = {
        fact
        for sentence in observations
        if (match := OBSERVATION.fullmatch(sentence))
        and (fact := Duration.read(match))
        and rule.limit.same_scope(fact)
    }
    if len(facts) != 1:
        return None
    fact = facts.pop()
    return ThresholdDecision(rule, fact, OPERATORS[rule.operator](fact.seconds, rule.limit.seconds))


EXCLUSION = re.compile(
    r"\b(?:exclud\w*|except|ineligible|cannot|may not|must not|prohibit\w*|not (?:apply|eligible|permitted|allowed|available|entitled))\b",
    re.IGNORECASE,
)


def policy_application(application, passages, user_sentences):
    """Check literal support for a proposed non-numeric case classification."""
    status = application["status"]
    circumstances = [phrase.strip() for phrase in application["circumstances"]]
    conditions = [phrase.strip() for phrase in application["conditions"]]
    if status == "general":
        return "not_established" if circumstances else status
    if (
        status == "not_established"
        or not conditions
        or any(
            not any(condition.casefold() in passage.casefold() for passage in passages)
            for condition in conditions
        )
    ):
        return "not_established"
    if status == "conditional":
        return status
    if not circumstances or any(phrase not in user_sentences for phrase in circumstances):
        return "conditional"

    normalized_facts = [
        _words(normalized(fact)) for fact in circumstances
    ]
    anchors = {_words(normalized(condition)) for condition in conditions}
    if not all(
        anchor
        and any(
            (match := re.search(r"\b" + re.escape(anchor) + r"\b", fact))
            and not re.search(r"\b(?:not|never|without|no|if)\b", fact[: match.start()])
            for fact in normalized_facts
        )
        for anchor in anchors
    ):
        return "not_established"

    for passage in passages:
        for clause in re.findall(
            r"\b(?:if|provided that|subject to)\s+([^,.;]+)", passage, re.IGNORECASE
        ):
            if any(
                not any(
                    (" " + _words(option)).endswith(" " + anchor)
                    for option in re.split(r"\bor\b", requirement, flags=re.IGNORECASE)
                    for anchor in anchors
                )
                for requirement in re.split(r"\band\b", clause, flags=re.IGNORECASE)
            ):
                return "conditional" if status == "applies" else "not_established"
    if status == "excluded" and not any(EXCLUSION.search(passage) for passage in passages):
        return "not_established"
    return status


PROMISE = re.compile(r"\b(?:guarantee(?:d)?|promise(?:d)?|certain(?:ty)?)\b", re.IGNORECASE)
PERSONAL = re.compile(r"\b(?:I|my|me|mine)\b", re.IGNORECASE)


@dataclass(frozen=True)
class RequestDecision:
    request: str
    status: str
    sources: tuple[str, ...] = ()


def assess_requests(question, coverage, cited, user_sentences, proved):
    """Decide each requested outcome against the sources that actually survive."""
    decisions = []
    seen_guarantees = set()
    for row in coverage:
        request = row["request"].strip()
        if not request:
            continue
        keys = tuple(key for key in row["evidence"] if key in cited)
        all_cited = bool(keys) and len(keys) == len(row["evidence"])
        support = [cited[key] for key in keys]
        application = row.get("application")
        kind = row["kind"]
        if kind == "guarantee":
            seen_guarantees.add(request)
            explicit = any(PROMISE.search(passage) for passage in support)
            confirmed = row["supported"] and all_cited and explicit and not PERSONAL.search(request)
            decisions.append(
                RequestDecision(request, "stated" if confirmed else "individual_outcome")
            )
            continue
        if (
            all_cited
            and proved.intersection(keys)
            and (
                row["supported"]
                or (application and application["status"] in {"conditional", "not_established"})
            )
        ):
            decisions.append(RequestDecision(request, "proved", keys))
            continue
        if (
            application
            and application["status"] in {"applies", "excluded"}
            and any(Threshold.read(passage) is not None for passage in support)
        ):
            decisions.append(RequestDecision(request, "not_established", keys))
            continue
        assessment = (
            policy_application(application, support, user_sentences)
            if application and all_cited
            else "not_established"
            if application and keys
            else "general"
        )
        if assessment in {"conditional", "not_established"}:
            decisions.append(RequestDecision(request, assessment, keys))
            continue
        confirmed = row["supported"] and all_cited
        if kind == "eligibility" and assessment not in {"applies", "excluded"}:
            explicit = any(
                re.search(r"\b(?:eligible|entitled)\b", part, re.IGNORECASE) for part in support
            )
            confirmed = confirmed and explicit and not PERSONAL.search(request)
        decisions.append(
            RequestDecision(
                request,
                ("proved" if assessment in {"applies", "excluded"} else "stated")
                if confirmed
                else "unanswered",
                keys,
            )
        )
    # Legacy or incomplete model output may omit a requested promise entirely.
    # Report that gap once without weakening independently answered parts.
    for sentence in re.split(r"(?<=[?.!])\s+", question):
        if (
            PROMISE.search(sentence)
            and not any(request in sentence for request in seen_guarantees)
            and not any(d.status == "unanswered" and d.request in sentence for d in decisions)
            and (PERSONAL.search(sentence) or not any(PROMISE.search(p) for p in cited.values()))
        ):
            decisions.append(RequestDecision(sentence.strip(), "individual_outcome"))
    return decisions
