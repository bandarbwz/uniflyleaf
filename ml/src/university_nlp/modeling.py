"""Build identical feature pipelines for both required classical classifiers."""

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import Pipeline
from sklearn.svm import LinearSVC

from university_nlp.preprocessing import lemma_tokens


def make_pipeline(model: str, seed: int = 42) -> Pipeline:
    """Keep fitted vocabulary inside the pipeline so cross-validation cannot leak."""
    classifiers = {
        "logistic_regression": LogisticRegression(max_iter=5000, random_state=seed, solver="lbfgs"),
        "linear_svc": LinearSVC(max_iter=10000, random_state=seed, dual="auto"),
    }
    if model not in classifiers:
        raise ValueError(f"Unknown classifier: {model}")
    # The tokenizer already normalizes case; stopwords are deliberately retained.
    features = TfidfVectorizer(
        tokenizer=lemma_tokens,
        token_pattern=None,
        lowercase=False,
        stop_words=None,
        min_df=1,
        max_df=1.0,
        sublinear_tf=True,
        norm="l2",
    )
    return Pipeline([("tfidf", features), ("classifier", classifiers[model])])
