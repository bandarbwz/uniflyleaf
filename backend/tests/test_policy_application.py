"""Exercise the boundary between a cited policy, a measurement and a conclusion."""

from decimal import Decimal

import pytest
from university_api.policy_application import Threshold, assess_requests, compare_threshold

RULE = (
    "If students return the equipment within 2 hours after the workshop ends, "
    "they may reclaim their deposit."
)


@pytest.mark.parametrize(
    "fact,operator,satisfied",
    [
        ("I returned the equipment 120 minutes after the workshop ended.", "within", True),
        ("I returned the equipment 121 minutes after the workshop ended.", "within", False),
        ("I returned the equipment 120 minutes after the workshop ended.", "less than", False),
        ("I returned the equipment 120 minutes after the workshop ended.", "at least", True),
        ("I returned the equipment 120 minutes after the workshop ended.", "more than", False),
    ],
)
def test_normalizes_units_and_respects_operator_boundaries(fact, operator, satisfied):
    proof = compare_threshold(RULE.replace("within", operator), [fact])

    assert proof is not None
    assert proof.rule.limit.value == Decimal(2)
    assert proof.rule.limit.unit == "hour"
    assert proof.rule.operator == operator
    assert proof.rule.limit.direction == "after"
    assert proof.rule.limit.event[0] == "end"
    assert proof.fact.value in (120, 121) and proof.fact.unit == "minute"
    assert proof.satisfied is satisfied
    assert proof.rule.outcome == "may reclaim their deposit"


@pytest.mark.parametrize(
    "fact",
    [
        "I returned the equipment 120 minutes after the lecture ended.",
        "I returned the equipment 120 minutes before the workshop ended.",
        "I returned the equipment 120 minutes after the workshop began.",
        "I collected the equipment 120 minutes after the workshop ended.",
        "I didn't return my equipment 120 minutes after the workshop ended.",
        "I returned the equipment about 120 minutes after the workshop ended.",
        "I returned the equipment 120 minutes after the workshop ended?",
    ],
)
def test_comparison_requires_same_action_reference_event_and_direction(fact):
    assert compare_threshold(RULE, [fact]) is None


def test_compound_conflicting_or_ambiguous_threshold_is_not_proven():
    statement = "I returned the equipment 1 hour after the workshop ended."
    different = "I returned the equipment 3 hours after the workshop ended."
    assert compare_threshold(RULE, [statement, different]) is None
    assert Threshold.read(RULE.replace("2 hours", "three (2) hours")) is None
    assert Threshold.read(RULE.replace("2 hours", "2 or 3 hours")) is None
    assert (
        Threshold.read(RULE.replace("their deposit.", "their deposit if they have a receipt."))
        is None
    )


def test_a_proven_rule_and_an_unverified_personal_outcome_are_separate():
    question = "Can I apply and can you guarantee my particular claim will be paid?"
    keys = {"rule:1": RULE}
    rows = [
        {"request": "Can I apply", "kind": "permission", "evidence": ["rule:1"], "supported": True},
        {
            "request": "can you guarantee my particular claim will be paid?",
            "kind": "guarantee",
            "evidence": ["rule:1"],
            "supported": True,
        },
    ]

    decisions = assess_requests(question, rows, keys, set(), set(keys))

    assert [(d.request, d.status) for d in decisions] == [
        ("Can I apply", "proved"),
        ("can you guarantee my particular claim will be paid?", "individual_outcome"),
    ]


def test_separate_policy_exception_blocks_unconditional_comparison():
    from university_api.grounded_chat import verified_comparisons

    fact = "I returned the equipment 1 hour after the workshop ended."
    request = "Can I reclaim my deposit?"
    lookup = {
        "rule:1": ({"id": "rule"}, RULE),
        "rule:2": ({"id": "rule"}, "However, students with unpaid fines may not reclaim deposits."),
    }
    coverage = [{"request": request, "kind": "eligibility", "evidence": ["rule:1"]}]

    assert compare_threshold(RULE, [fact]).satisfied
    assert verified_comparisons(f"{fact} {request}", coverage, ["rule:1"], lookup) == ({}, {})
