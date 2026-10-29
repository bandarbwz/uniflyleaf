# Trained Model Artifacts

`nlp-v1/` contains the frozen experiment protocol, validation-fold assignment, and metadata with input/code/model hashes. Three local trusted binaries are present: `logistic_regression.joblib`, `linear_svc.joblib`, and `champion.joblib` (calibrated SVC). They remain ignored by Git.

Use the full saved pipeline for inference; do not separately refit its vectorizer. Load only trusted local joblib files. These classifiers produce categories, not handbook answers. See [results](../docs/nlp-results-v1.md) and [implementation](../docs/nlp-implementation.md).

`nlp-v2/` contains its separate frozen protocol, all 180 CV results, selection, training OOF predictions, metadata, preservation hashes, and three local ignored models. Its calibrated champion is not release-ready and has no fresh independent evaluation. See [v2 results](../docs/nlp-results-v2.md).

## Optional semantic experiment v3

The approved MiniLM v3 experiment is complete (96 configurations). The >90% target was not reached. Training-selected LinearSVC scored 78.97% accuracy / 78.15% macro F1 on the previously observed 214-row holdout; RBF SVM scored 81.31% / 81.15% but was not selected by training validation. These are exploratory figures, not fresh independent evaluation. Data, groups, references and v1/v2 evidence remain unchanged. The separate local semantic environment and encoder are ready; handbook answering and application/deployment work remain unfinished. See [results](../docs/nlp-results-v3.md) and [protocol](../docs/nlp-v3-protocol.md). Use the separate `.venv-semantic` environment.
