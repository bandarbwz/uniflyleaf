"""Compare candidate v2 on the unchanged baseline scripts; never auto-score accuracy."""

import argparse
import hashlib
import importlib.util
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "backend/src"), str(ROOT / "ml/src")]
from university_api.conversation_v2 import ConversationV2, PacedClient
from university_api.evidence_v2 import EvidenceIndex
from university_api.groq_client import GroqClient, GroqError

spec = importlib.util.spec_from_file_location(
    "baseline_tools", ROOT / "work/evaluate-conversation-baseline.py"
)
base = importlib.util.module_from_spec(spec)
spec.loader.exec_module(base)


class OfflineClient:
    """Exercise all stages with placeholders; outputs are explicitly NOT quality evidence."""

    def complete(self, content, **kwargs):
        name = kwargs["json_schema"]["name"]
        if name == "interpret":
            question = json.loads(content[-1]["content"])["conversation"][-1]["content"]
            return json.dumps(
                {"goal": question[:400], "queries": [question[:200]], "facts": [], "unresolved": ""}
            )
        if name == "generate":
            return json.dumps(
                {
                    "status": "unsupported",
                    "claims": [],
                    "search_query": "",
                    "message": "Offline placeholder; not an LLM answer.",
                }
            )
        return json.dumps(
            {"approved": True, "checks": [], "message_safe": True, "addresses_goal": True}
        )


def identity():
    """Pin source, fixture and runtime; refuse accidental resume after code changes."""
    files = [
        "backend/src/university_api/conversation_v2.py",
        "backend/src/university_api/evidence_v2.py",
        "backend/src/university_api/groq_client.py",
        "backend/src/university_api/request_budget.py",
        "backend/src/university_api/rag_chat.py",
        "data/knowledge/rag-v2/manifest.json",
        "data/knowledge/rag-v2/units.json",
        "data/evaluation/conversation-comparison-v1.json",
        "work/evaluate-conversation-v2.py",
    ]
    return {name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest() for name in files}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--limit", type=int, default=30)
    args = parser.parse_args()
    if not 1 <= args.limit <= 30:
        parser.error("limit must be 1–30 conversations")
    fixture = json.loads(base.FIXTURE.read_text())
    frozen = json.loads((ROOT / "evaluation/comparison-v1-manifest.json").read_text())
    # The comparison fixture remains immutable; identity also protects candidate code.
    expected = frozen.get("fixture_sha256")
    if expected and base.digest(base.FIXTURE) != expected:
        raise SystemExit("Comparison fixture changed.")
    path = ROOT / (
        ".local/conversation-candidate-v2/live.json"
        if args.live
        else "outputs/evaluation/candidate-v2/offline.json"
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    report = {
        "identity": identity(),
        "mode": "live" if args.live else "offline_placeholder",
        "status": "in_progress",
        "accuracy": None,
        "human_review": "pending",
        "rows": [],
        "checkpoint": None,
    }
    if path.exists():
        saved = json.loads(path.read_text())
        if saved["identity"] != report["identity"]:
            raise SystemExit("Candidate changed. Preserve prior capture before starting a new one.")
        report = saved
    trace = None
    if args.live:
        provider = GroqClient()
        trace = base.TraceClient(provider)
        trace.model, trace.budget = provider.model, provider.budget
        client = PacedClient(trace)
        report["model"] = provider.model
    else:
        client = OfflineClient()
    index = EvidenceIndex()
    for case in fixture["cases"][: args.limit]:
        session = ConversationV2(client, index)
        for turn, question in enumerate(case["turns"]):
            previous = next(
                (r for r in report["rows"] if r["case"] == case["id"] and r["turn"] == turn), None
            )
            if previous:
                session.restore(previous["state"])
                continue
            checkpoint = report.get("checkpoint")
            if checkpoint and checkpoint["case"] == case["id"] and checkpoint["turn"] == turn:
                session.restore(checkpoint["state"])
            event_start = len(trace.events) if trace else 0

            # Save each completed stage, not only completed conversation turns.
            def checkpoint_stage(case=case, turn=turn, session=session, event_start=event_start):
                old = report.get("checkpoint") or {}
                report["checkpoint"] = {
                    "case": case["id"],
                    "turn": turn,
                    "state": session.export_state(),
                    "prior_trace": old.get("prior_trace", []),
                    "trace": trace.events[event_start:] if trace else session.last_trace,
                }
                base.save(path, report)

            session.checkpoint = checkpoint_stage
            if checkpoint and checkpoint["case"] == case["id"] and checkpoint["turn"] == turn:
                report["checkpoint"]["prior_trace"] = checkpoint.get(
                    "prior_trace", []
                ) + checkpoint.get("trace", [])
            try:
                completed = session.completed
                result = (
                    completed["result"]
                    if (
                        checkpoint
                        and checkpoint["case"] == case["id"]
                        and checkpoint["turn"] == turn
                        and completed
                        and completed["question"] == question
                        and session.pending is None
                    )
                    else session.ask(question)
                )
            except (GroqError, ValueError, KeyboardInterrupt) as error:
                checkpoint_stage()
                report["status"] = "paused_error"
                # Do not print provider bodies, environment variables or credentials.
                report["error"] = (
                    str(error) if isinstance(error, (GroqError, ValueError)) else "Interrupted"
                )
                base.save(path, report)
                print("Progress saved; no automatic retry. " + report["error"])
                return 1
            saved_trace = (report.get("checkpoint") or {}).get("prior_trace", [])
            report["rows"].append(
                {
                    "case": case["id"],
                    "turn": turn,
                    "question": question,
                    "result": result,
                    "state": session.export_state(),
                    "trace": saved_trace
                    + (trace.events[event_start:] if trace else session.last_trace),
                    "review_expectation": case["review_expectation"],
                    "human_review": "pending",
                }
            )
            report["checkpoint"] = None
            report.pop("error", None)
            base.save(path, report)
            session.last_trace = []
            print(f"{case['id']} {turn + 1}/{len(case['turns'])}: {result['status']}", flush=True)
    report["status"] = "capture_complete_review_pending" if args.limit == 30 else "partial_capture"
    base.save(path, report)
    print(f"Saved {path}. Accuracy remains unscored; offline output is never a quality result.")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except GroqError as error:
        raise SystemExit(str(error)) from None
