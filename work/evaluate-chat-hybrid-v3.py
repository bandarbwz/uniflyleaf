"""Capture fixed synthetic conversations for manual source review, never score by status."""

import argparse
import hashlib
import json
import re
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "backend/src"), str(ROOT / "ml/src")]
from university_api.groq_client import GroqError
from university_api.groq_v3 import GroqV3
from university_api.grounded_chat import GroundedChat
from university_api.hybrid_retrieval import HybridRetriever


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true", required=True)
    parser.add_argument("--limit", type=int, default=3, choices=range(1, 31), metavar="1..30")
    parser.add_argument(
        "--smoke",
        action="store_true",
        help="Check GPA ambiguity and viewing, add/drop, visa and library conversations.",
    )
    parser.add_argument(
        "--sections", action="store_true", help="Run the eight-section handbook review."
    )
    parser.add_argument(
        "--acceptance", action="store_true", help="Run the November eight-section acceptance suite."
    )
    args = parser.parse_args()
    fixture = ROOT / "data/evaluation/conversation-comparison-v1.json"
    frozen = json.loads((ROOT / "evaluation/comparison-v1-manifest.json").read_text())
    if digest(fixture) != frozen["fixture_sha256"]:
        raise ValueError("Frozen fixture changed.")
    if args.acceptance:
        fixture = ROOT / "data/evaluation/handbook-acceptance-nov8.json"
    paths = [
        "backend/src/university_api/" + n + ".py"
        for n in ("hybrid_retrieval", "groq_v3", "handbook_chat_v3", "grounded_chat")
    ] + [
        "configs/reranker-v1.json",
        "configs/tokenizer-v3.json",
        "data/knowledge/rag-v3/manifest.json",
        "data/knowledge/reviewed-tables/manifest.json",
    ]
    client = GroqV3()
    version = hashlib.sha256(
        ("".join(digest(ROOT / p) for p in paths) + client.model).encode()
    ).hexdigest()
    dest = (
        ROOT
        / ".local/hybrid-v3"
        / version[:16]
        / (
            "acceptance-" + digest(fixture)[:10] + ".json"
            if args.acceptance
            else "sections.json"
            if args.sections
            else "live.json"
        )
    )
    dest.parent.mkdir(parents=True, exist_ok=True)
    capture = (
        json.loads(dest.read_text())
        if dest.exists()
        else {
            "version": version,
            "fixture": digest(fixture),
            "model": client.model,
            "rows": [],
            "quality": "unscored",
        }
    )
    # A rejected model decision is itself a test outcome. Keep its original trace.
    rejected = {}
    if args.sections or args.acceptance:
        for path in sorted(dest.parent.glob("failure-*.json")):
            failure = json.loads(path.read_text())
            scoped = failure.get("fixture") == digest(fixture)
            legacy_section = args.sections and "fixture" not in failure
            recorded_rejection = (
                failure["error"] == "Unverified passage selection." and failure["provider_calls"]
            )
            bad_request = args.acceptance and failure["error"].startswith(
                "Groq request failed (HTTP 400)."
            )
            if (scoped or legacy_section) and (recorded_rejection or bad_request):
                rejected[(failure["case"], failure["turn"])] = failure
    retriever = HybridRetriever()
    cases = json.loads(fixture.read_text())["cases"]
    if args.sections:
        names = {
            "credit_weighting",
            "add_drop",
            "missed_exam",
            "visa",
            "library",
            "appeal",
            "hostel_exit",
            "declaration",
        }
        cases = [case for case in cases if case["id"] in names]
        assert len(cases) == len(names)
    elif args.smoke:
        cases = [
            c
            for c in cases
            if c["id"] in {"gpa_ambiguity", "gpa_location", "add_drop", "visa", "library"}
        ]
    elif not args.acceptance:
        cases = cases[: args.limit]
    for case in cases:
        chat = GroundedChat(client, retriever)
        for turn, q in enumerate(case["turns"], 1):
            old = next(
                (x for x in capture["rows"] if (x["case"], x["turn"]) == (case["id"], turn)), None
            )
            if old:
                chat.history = old["history"]
                chat.last_query = old["last_query"]
                continue
            start = time.monotonic()
            failure = rejected.get((case["id"], turn))
            while not failure:
                try:
                    answer = chat.ask(q)
                    break
                except GroqError as error:
                    # Only wait for requests that were never sent. Do not retry a provider response.
                    wait = re.fullmatch(r"Please wait (\d+) seconds; no request sent\.", str(error))
                    if not wait or int(wait[1]) > 65:
                        # Store the rejected synthetic turn privately; never count it as completed.
                        failure = dest.with_name(f"failure-{time.time_ns()}.json")
                        failure.write_text(
                            json.dumps(
                                {
                                    "case": case["id"],
                                    "turn": turn,
                                    "error": str(error),
                                    "fixture": digest(fixture),
                                    "provider_calls": chat.last_trace,
                                    "seconds": round(time.monotonic() - start, 2),
                                },
                                ensure_ascii=False,
                                indent=2,
                            )
                        )
                        if (args.sections and str(error) == "Unverified passage selection.") or (
                            args.acceptance
                            and (
                                chat.last_trace
                                or str(error).startswith("Groq request failed (HTTP 400).")
                            )
                            and not wait
                        ):
                            failure = json.loads(failure.read_text())
                            break
                        print(
                            f"Stopped at {case['id']} turn {turn}: {error}. Earlier completed turns: {dest}"
                        )
                        return 1
                    print(f"Local quota: waiting {wait[1]}s before sending.", flush=True)
                    time.sleep(int(wait[1]))
            if failure:
                answer = {
                    "status": "unavailable",
                    "text": "No verified answer was displayed.",
                    "sources": [],
                }
                chat.last_trace = failure["provider_calls"]
                chat.history = (
                    chat.history
                    + [
                        {"role": "user", "content": q},
                        {"role": "assistant", "content": answer["text"]},
                    ]
                )[-8:]
                chat.last_query = q
                chat.pending = None
            row = {
                "case": case["id"],
                "turn": turn,
                "question": q,
                "result": answer,
                "history": chat.history,
                "last_query": chat.last_query,
                "seconds": failure["seconds"] if failure else round(time.monotonic() - start, 2),
                "provider_calls": chat.last_trace,
            }
            chat.last_trace = []
            capture["rows"].append(row)
            temp = dest.with_suffix(".tmp")
            temp.write_text(json.dumps(capture, ensure_ascii=False, indent=2))
            temp.replace(dest)
            print(
                f"{case['id']} {turn}: {answer['status']} ({row['seconds']}s)\n{answer['text']}",
                flush=True,
            )
    print(f"Capture saved: {dest}. Source review pending.")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except GroqError as error:
        print(error)
        raise SystemExit(1) from None
