"""Regression checks for known development inputs, safeguards and local chat."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from university_api.answering_v2 import HandbookAnswerer

ROOT = Path(__file__).resolve().parents[2]


def test_observed_v1_cases_are_explicit_v2_development():
    """This is development coverage, not an independent quality measurement."""
    model = HandbookAnswerer()
    cases = json.loads((ROOT / "outputs/answering/handbook-v1/evaluation.json").read_text())
    for case in cases["results"]:
        actual = model.answer(case["question"])
        assert (actual["status"], actual["matched_card_id"]) == (
            case["expected_status"],
            case["expected_card"],
        )


@pytest.mark.parametrize(
    "question",
    [
        "What is the visa renewal cost?",
        "Can my pet apply for APEL?",
        "Can I get a library refund?",
        "What is the hostel electricity refund?",
        "What is the scholarship replacement fee?",
    ],
)
def test_related_words_do_not_authorize_unreviewed_answers(question):
    assert HandbookAnswerer().answer(question)["status"] == "unsupported"


def test_terminal_chat_runs_and_exits_without_persistence():
    env = {**os.environ, "PYTHONPATH": str(ROOT / "backend/src")}
    result = subprocess.run(
        [sys.executable, "-B", "-m", "university_api.chat"],
        input="What is the minimum class attendance?\n/exit\n",
        text=True,
        capture_output=True,
        timeout=20,
        env=env,
        check=True,
    )
    assert "85%" in result.stdout
    assert "PDF page 16" in result.stdout
    assert "You:" in result.stdout
