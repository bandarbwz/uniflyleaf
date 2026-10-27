"""Check the prepared environment and local NLP resources without training."""
from pathlib import Path
import importlib
import importlib.metadata
import json
import os
import platform
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("MPLCONFIGDIR", str(ROOT / ".cache/matplotlib"))
os.environ.setdefault("NLTK_DATA", str(ROOT / ".nltk_data"))
modules = ["numpy", "pandas", "scipy", "sklearn", "matplotlib", "seaborn", "nltk", "joblib", "yaml", "pytest", "ipykernel", "docx", "pypdf"]
for name in modules:
    importlib.import_module(name)
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.svm import LinearSVC
import nltk
nltk.data.path.insert(0, str(ROOT / ".nltk_data"))
from nltk.stem import WordNetLemmatizer
assert WordNetLemmatizer().lemmatize("studies", pos="n") == "study"
assert nltk.word_tokenize("A short sentence.")
assert nltk.pos_tag(["students", "study"])
subprocess.run([sys.executable, "-m", "pip", "check"], check=True)
names = ["numpy", "pandas", "scipy", "scikit-learn", "matplotlib", "seaborn", "nltk", "joblib", "PyYAML", "pytest", "ruff", "ipykernel", "python-docx", "pypdf"]
result = {
    "status": "passed", "python": platform.python_version(),
    "platform": platform.system(), "architecture": platform.machine(),
    "packages": {name: importlib.metadata.version(name) for name in names},
    "nltk_resources": ["wordnet", "omw-1.4", "punkt_tab", "averaged_perceptron_tagger_eng"],
    "tokenization_pos_and_lemmatization_checks": "passed",
    "model_training_performed": False,
}
(ROOT / "docs/environment-status.json").write_text(json.dumps(result, indent=2) + "\n")
print(json.dumps(result, indent=2))
