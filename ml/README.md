# NLP Pipeline

Implemented package: `src/university_nlp/`. Read the [implementation guide](../docs/nlp-implementation.md) for code order, comments, decisions, and commands. Read the [v1 result report](../docs/nlp-results-v1.md) for actual scores and limitations.

The package includes preprocessing, TF-IDF, grouped tuning of Logistic Regression and LinearSVC, training-only probability calibration, final evaluation, and local category prediction. It generates no handbook answer. `tests/` contains 16 behavior and evidence checks; saved-artifact tests may skip in clones without the local model binaries.

V2 adds versioned normalization, word/character feature comparison, class balancing, a 180-candidate training-only search, and exploratory legacy-holdout evaluation. The complete suite now has 31 tests. See [v2 protocol](../docs/nlp-v2-protocol.md) and [results](../docs/nlp-results-v2.md). V1 source is unchanged.

## Optional semantic experiment v3

The approved MiniLM v3 experiment is complete (96 configurations). The >90% target was not reached. Training-selected LinearSVC scored 78.97% accuracy / 78.15% macro F1 on the previously observed 214-row holdout; RBF SVM scored 81.31% / 81.15% but was not selected by training validation. These are exploratory figures, not fresh independent evaluation. Data, groups, references and v1/v2 evidence remain unchanged. The separate local semantic environment and encoder are ready; handbook answering and application/deployment work remain unfinished. See [results](../docs/nlp-results-v3.md) and [protocol](../docs/nlp-v3-protocol.md). Use the separate `.venv-semantic` environment.
