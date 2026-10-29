"""Compare word, character, and combined TF-IDF features within fold pipelines."""

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import FeatureUnion, Pipeline
from sklearn.preprocessing import Normalizer
from sklearn.svm import LinearSVC

from university_nlp.preprocessing import word_tokens
from university_nlp.preprocessing_v2 import safe_lemma_tokens, surface_text


def representation_specs() -> list[dict]:
    """Nine fixed feature choices: four word, one character, and four combined."""
    specs = []
    for normalization in ["surface", "safe_lemma"]:
        for word_range in [(1, 1), (1, 2)]:
            specs.append(
                {
                    "kind": "word",
                    "normalization": normalization,
                    "word_range": list(word_range),
                    "char_weight": None,
                }
            )
    specs.append(
        {"kind": "char", "normalization": "surface", "word_range": None, "char_weight": None}
    )
    for normalization in ["surface", "safe_lemma"]:
        for weight in [0.5, 1.0]:
            specs.append(
                {
                    "kind": "hybrid",
                    "normalization": normalization,
                    "word_range": [1, 2],
                    "char_weight": weight,
                }
            )
    return specs


def make_pipeline_v2(name: str, specification: dict, C: float, class_weight, seed=42):
    """Keep every learned vocabulary/IDF inside the pipeline passed to validation."""
    if specification["normalization"] not in {"surface", "safe_lemma"}:
        raise ValueError("Unsupported normalization.")
    tokenizer = word_tokens if specification["normalization"] == "surface" else safe_lemma_tokens
    words = TfidfVectorizer(
        tokenizer=tokenizer,
        token_pattern=None,
        lowercase=False,
        ngram_range=tuple(specification["word_range"] or [1, 2]),
        stop_words=None,
        sublinear_tf=True,
        min_df=1,
        max_features=50000,
    )
    # Within-word character pieces can share evidence across spelling/inflection variants.
    characters = TfidfVectorizer(
        analyzer="char_wb",
        ngram_range=(3, 5),
        preprocessor=surface_text,
        lowercase=False,
        min_df=1,
        sublinear_tf=True,
        max_features=50000,
    )
    kind = specification["kind"]
    if kind == "word":
        features = words
    elif kind == "char":
        features = characters
    elif kind == "hybrid":
        # Normalize the joined vector so the regularization scale remains comparable.
        features = Pipeline(
            [
                (
                    "union",
                    FeatureUnion(
                        [("words", words), ("characters", characters)],
                        transformer_weights={
                            "words": 1.0,
                            "characters": specification["char_weight"],
                        },
                    ),
                ),
                ("normalize", Normalizer()),
            ]
        )
    else:
        raise ValueError("Unsupported feature representation.")
    if name == "logistic_regression":
        model = LogisticRegression(
            C=C, class_weight=class_weight, max_iter=5000, random_state=seed, solver="lbfgs"
        )
    elif name == "linear_svc":
        model = LinearSVC(
            C=C, class_weight=class_weight, max_iter=20000, random_state=seed, dual="auto"
        )
    else:
        raise ValueError("Unsupported model.")
    return Pipeline([("features", features), ("classifier", model)])
