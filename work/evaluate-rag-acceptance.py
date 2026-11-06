"""Capture a source-anchored acceptance suite; never auto-grade factual correctness."""

import argparse
import hashlib
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend/src"))
sys.path.insert(0, str(ROOT / "ml/src"))

from university_api.groq_client import GroqClient, GroqError
from university_api.rag_chat import RagConversation, message_size
from university_api.rag_retrieval import PassageRetriever


class CaptureClient:
    """Offline provider substitute captures supplied evidence, not answer quality."""

    def __init__(self):
        self.messages = None
        self.calls = 0

    def complete(self, messages, **kwargs):
        self.messages = messages
        self.calls += 1
        return json.dumps({"status": "clarification", "claims": [], "message": "Offline context fixture."})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true", help="Send predefined public questions to Groq")
    parser.add_argument("--limit", type=int, default=None, help="Number of cases; defaults to the complete fixture")
    args = parser.parse_args()
    raw = (ROOT / "data/evaluation/rag-acceptance-v1.json").read_bytes()
    fixture = json.loads(raw)
    if args.limit is None:
        args.limit = len(fixture["cases"])
    if not 1 <= args.limit <= len(fixture["cases"]):
        parser.error("limit must fit the available cases")
    runtime_hash = hashlib.sha256(b"".join(
        (ROOT / "backend/src/university_api" / name).read_bytes()
        for name in ("rag_chat.py", "groq_client.py", "rag_retrieval.py", "response_contract.py")
    )).hexdigest()
    destination = ROOT / (".local/rag-acceptance/live.json" if args.live else
                          "outputs/answering/rag-v1/acceptance-retrieval.json")
    destination.parent.mkdir(parents=True, exist_ok=True)
    report = {"fixture_sha256": hashlib.sha256(raw).hexdigest(),
              "mode": "live" if args.live else "offline_capture",
              "runtime_sha256": runtime_hash,
              "factual_accuracy": "not_scored; requires source review", "rows": []}
    if args.live and destination.exists():
        report = json.loads(destination.read_text())
        if (report["fixture_sha256"] != hashlib.sha256(raw).hexdigest()
                or report.get("runtime_sha256") != runtime_hash):
            raise SystemExit("Saved report uses a different fixture/runtime; preserve it before a new run.")
    try:
        client = GroqClient() if args.live else CaptureClient()
    except GroqError as error:
        raise SystemExit(str(error)) from None
    retrieval = PassageRetriever()
    if retrieval.source["source"]["sha256"] != fixture["source_sha256"]:
        raise SystemExit("Source version mismatch.")
    done = {(r["case"], r["turn"]) for r in report["rows"] if "result" in r}
    last_request = None
    for case in fixture["cases"][:args.limit]:
        session = RagConversation(client, retrieval)
        for turn, question in enumerate(case["turns"]):
            key = (case["id"], turn)
            if key in done:
                # Rebuild context for a partially completed conversation without another call.
                old = next(r for r in reversed(report["rows"]) if
                           (r["case"], r["turn"]) == key and "result" in r)
                session.history += [{"role": "user", "content": question},
                                    {"role": "assistant", "content": old["result"]["text"]}]
                if old["result"]["status"] == "clarification":
                    session.pending_question = question
                continue
            if args.live and last_request is not None:
                while (wait := 65 - (time.monotonic() - last_request)) > 0:
                    print(f"Pacing requests: waiting {int(wait) + 1}s.", flush=True)
                    time.sleep(min(wait, 30))
            row = {"case": case["id"], "section": case["section"], "turn": turn,
                   "question": question, "review_expectation": case["review_expectation"],
                   "human_review": "pending"}
            if not args.live:
                client.messages = None
            before_attempts = session.turns
            try:
                result = session.ask(question)
                row["result"] = result
                if not args.live:
                    messages = client.messages
                    evidence = json.loads(messages[1]["content"])["evidence"] if messages else []
                    row["prompt_bytes"] = message_size(messages) if messages else 0
                    row["anchor_coverage"] = [
                        {**anchor, "present": any(anchor["quote"].lower() in p["quote"].lower()
                                                  for p in evidence)}
                        for anchor in case["anchors"]] if messages and turn == len(case["turns"]) - 1 else []
                    row["evidence_ids"] = [p["id"] for p in evidence]
                print(f"{case['id']} turn {turn + 1}: {result['status']}", flush=True)
            except (GroqError, ValueError) as error:
                row["error"] = str(error)
                report["rows"].append(row)
                destination.write_text(json.dumps(report, indent=2) + "\n")
                print(f"Stopped safely: {error}. Progress saved; no automatic retry.")
                return 1
            report["rows"].append(row)
            destination.write_text(json.dumps(report, indent=2) + "\n")
            if args.live and session.turns > before_attempts:
                last_request = time.monotonic()
    print(f"Saved {destination}. Source review is still required.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
