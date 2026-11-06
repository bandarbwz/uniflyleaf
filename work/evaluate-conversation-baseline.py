"""Capture a frozen conversation baseline with traces and explicit unscored reviews."""

import argparse
import hashlib
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / "evaluation/baselines/budget-v4-20261105"
FIXTURE = ROOT / "data/evaluation/conversation-comparison-v1.json"


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verify_baseline(root=ROOT, base=BASE):
    """Reject changed code/data instead of silently measuring a different baseline."""
    manifest = json.loads((base / "manifest.json").read_text())
    if digest(base / "source.zip") != manifest["archive_sha256"]:
        raise ValueError("Baseline archive checksum mismatch.")
    for name, expected in manifest["files"].items():
        path = root / name
        if not path.is_file() or digest(path) != expected:
            raise ValueError(f"Baseline changed: {name}. Restore the snapshot separately before rerunning.")
    return manifest


class ObservedResponse:
    """Read only token-usage counters; never capture authorization headers."""

    def __init__(self, response, event):
        self.response = response
        self.event = event

    def __enter__(self):
        self.stream = self.response.__enter__()
        return self

    def __exit__(self, *args):
        return self.response.__exit__(*args)

    def read(self, *args):
        data = self.stream.read(*args)
        try:
            usage = json.loads(data).get("usage", {})
            self.event["usage"] = {k: usage[k] for k in
                                   ("prompt_tokens", "completion_tokens", "total_tokens")
                                   if type(usage.get(k)) is int and usage[k] >= 0}
        except (ValueError, AttributeError, TypeError):
            pass
        return data


class TraceClient:
    """Instrument the unchanged provider adapter; offline results are placeholders."""

    def __init__(self, inner=None):
        self.inner = inner
        self.events = []
        if inner is not None:
            original = inner.opener
            owner = self

            class CountOpener:
                def open(self, request, **kwargs):
                    event = owner.events[-1]
                    event["network_requests"] += 1
                    return ObservedResponse(original.open(request, **kwargs), event)

            inner.opener = CountOpener()

    def complete(self, messages, **kwargs):
        event = {"messages": messages, "max_output_tokens": kwargs.get("max_tokens"),
                 "network_requests": 0, "usage": None,
                 "prompt_bytes": len(json.dumps(messages, ensure_ascii=False).encode())}
        self.events.append(event)
        started = time.monotonic()
        try:
            if self.inner is None:
                result = json.dumps({"status": "clarification", "claims": [],
                                     "message": "Offline context fixture; not an LLM response."})
            else:
                result = self.inner.complete(messages, **kwargs)
            event["completion"] = result
            return result
        finally:
            event["elapsed_seconds"] = round(time.monotonic() - started, 3)


def save(path, report):
    """Replace a checkpoint atomically so interrupted runs retain completed turns."""
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n")
    temporary.replace(path)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--limit", type=int, default=30, help="Number of conversations, 1–30")
    args = parser.parse_args()
    if not 1 <= args.limit <= 30:
        parser.error("limit must be 1–30")
    verify_baseline()
    fixture = json.loads(FIXTURE.read_text())
    sys.path.insert(0, str(ROOT / "backend/src"))
    sys.path.insert(0, str(ROOT / "ml/src"))
    from university_api.groq_client import GroqClient, GroqError
    from university_api.rag_chat import RagConversation
    from university_api.rag_retrieval import PassageRetriever

    path = ROOT / (".local/conversation-baseline/live.json" if args.live else
                   "outputs/evaluation/baseline-v4/offline.json")
    path.parent.mkdir(parents=True, exist_ok=True)
    identity = {"baseline": digest(BASE / "manifest.json"), "fixture": digest(FIXTURE)}
    report = {"identity": identity, "mode": "live" if args.live else "offline_trace",
              "status": "in_progress", "accuracy": None, "rows": []}
    if path.exists():
        report = json.loads(path.read_text())
        if report["identity"] != identity:
            raise SystemExit("Saved results belong to another baseline/fixture. Preserve them first.")
    try:
        provider = GroqClient() if args.live else None
    except GroqError as error:
        raise SystemExit(str(error)) from None
    trace = TraceClient(provider)
    report["model"] = provider.model if provider else None
    retrieval = PassageRetriever()
    last_call = time.monotonic() if args.live and report["rows"] else None
    for case in fixture["cases"][:args.limit]:
        session = RagConversation(trace, retrieval)
        for index, question in enumerate(case["turns"]):
            existing = [r for r in report["rows"] if r["case"] == case["id"]
                        and r["turn"] == index and "result" in r]
            if existing:
                state = existing[-1]["state"]
                session.history = state["history"]
                session.pending_question = state["pending_question"]
                session.turns = state["turns"]
                continue
            if args.live and last_call is not None:
                while (wait := 65 - (time.monotonic() - last_call)) > 0:
                    print(f"Waiting {int(wait) + 1}s for the next request.", flush=True)
                    time.sleep(min(wait, 30))
            start = time.monotonic()
            event_start = len(trace.events)
            row = {"case": case["id"], "section": case["section"], "turn": index,
                   "question": question, "review_expectation": case["review_expectation"],
                   "review": {dimension: None for dimension in fixture["review_dimensions"]},
                   "review_notes": "", "human_review": "pending"}
            try:
                row["result"] = session.ask(question)
            except (GroqError, ValueError) as error:
                row["error"] = str(error)
            row["elapsed_seconds"] = round(time.monotonic() - start, 3)
            row["trace"] = trace.events[event_start:]
            row["state"] = {"history": session.history,
                            "pending_question": session.pending_question, "turns": session.turns}
            report["rows"].append(row)
            save(path, report)
            print(f"{case['id']} {index + 1}/{len(case['turns'])}: "
                  f"{row.get('result', {}).get('status', 'error')}", flush=True)
            if "error" in row:
                print("Stopped; progress saved. No automatic retry. " + row["error"])
                return 1
            if any(e["network_requests"] for e in row["trace"]):
                last_call = time.monotonic()
    report["status"] = "capture_complete_review_pending" if args.limit == 30 else "partial_capture"
    save(path, report)
    print(f"Saved {path}. Accuracy remains unscored until source review.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
