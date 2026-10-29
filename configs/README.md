# Configuration

- `experiment-v1.json`: protocol frozen before the first model fit; six configurations per model, two grouped folds, selection and calibration policy, and project benchmarks.
- `challenge-v1.json`: authored informal-language, unrelated-input, and fictional contact diagnostics frozen before training.

Do not edit a frozen run's configuration to explain a different result. Any approved future experiment must use a new version and document the final-test reuse limitation.

`experiment-v2.json` records the completed 180-candidate improvement protocol and the strict >90% target. It fixes original group folds and marks old-holdout comparisons as exploratory. The target was not reached.

## Optional semantic experiment v3

The approved MiniLM v3 experiment is complete (96 configurations). The >90% target was not reached. Training-selected LinearSVC scored 78.97% accuracy / 78.15% macro F1 on the previously observed 214-row holdout; RBF SVM scored 81.31% / 81.15% but was not selected by training validation. These are exploratory figures, not fresh independent evaluation. Data, groups, references and v1/v2 evidence remain unchanged. The separate local semantic environment and encoder are ready; handbook answering and application/deployment work remain unfinished. See [results](../docs/nlp-results-v3.md) and [protocol](../docs/nlp-v3-protocol.md). Use the separate `.venv-semantic` environment.
