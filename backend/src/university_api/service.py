"""Local-only inference adapter for the frozen v3 artifact; never trains models."""

import hashlib
import json
import os
import resource
import sys
import threading
import time
from pathlib import Path

ROOT = Path(os.environ.get("NLP_PROJECT_ROOT", Path(__file__).resolve().parents[3]))
LOCK = threading.Lock()
MODEL = None
METADATA = None


def verify_bundle(root: Path) -> None:
    """Check only the minimal deployment allowlist before loading trusted pickle data."""
    manifest = json.loads((root / "deployment-manifest.json").read_text())
    for relative, expected in manifest["files"].items():
        actual = hashlib.sha256((root / relative).read_bytes()).hexdigest()
        if actual != expected:
            raise RuntimeError(f"Deployment integrity check failed: {relative}")


def classify(question: str) -> dict:
    """Reuse one loaded model and serialize inference to bound per-instance memory."""
    global MODEL, METADATA
    start = time.perf_counter()
    with LOCK:
        cold = MODEL is None
        if cold:
            verify_bundle(ROOT)
            os.environ["NLP_PROJECT_ROOT"] = str(ROOT)
            os.environ["HF_HUB_OFFLINE"] = "1"
            os.environ["TOKENIZERS_PARALLELISM"] = "false"
            import joblib
            from university_nlp.preprocessing import configure_nltk

            configure_nltk(ROOT)
            METADATA = json.loads((ROOT / "artifacts/nlp-v3/metadata.json").read_text())
            MODEL = joblib.load(ROOT / "artifacts/nlp-v3/champion.joblib")
        from university_nlp.modeling_v3 import encoded_batch
        from university_nlp.predict_v3 import classify_v3
        from university_nlp.preprocessing_v2 import _safe_lemmas

        # Do not retain user questions in the experiment's text/embedding caches.
        try:
            result = classify_v3(MODEL, METADATA, question)
        finally:
            encoded_batch.cache_clear()
            _safe_lemmas.cache_clear()
        rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        result["runtime"] = {
            "model_initialization_request": cold,
            "handler_ms": round((time.perf_counter() - start) * 1000, 3),
            "process_peak_rss_mib": round(rss / (1024**2 if sys.platform == "darwin" else 1024), 2),
            "scope": "Process peak RSS and adapter time; not platform allocation or full cold start.",
        }
        return result
