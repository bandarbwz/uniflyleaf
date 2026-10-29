"""Load existing project resources for tests without any network downloads."""

import os
from pathlib import Path

import pytest
from university_nlp.preprocessing import configure_nltk


@pytest.fixture(scope="session", autouse=True)
def local_language_resources():
    """Use the prepared environment while allowing review in a temporary staging folder."""
    root = Path(os.environ.get("NLP_PROJECT_ROOT", Path(__file__).resolve().parents[2]))
    configure_nltk(root)
