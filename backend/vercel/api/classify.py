"""Vercel entrypoint; all application logic remains in the backend package."""

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
os.environ["NLP_PROJECT_ROOT"] = str(ROOT)
sys.path.insert(0, str(ROOT / "ml/src"))
sys.path.insert(0, str(ROOT / "backend/src"))

from university_api.transport import ClassificationHandler


class handler(ClassificationHandler):
    """Expose the backend HTTP handler through Vercel\'s named class entrypoint."""
