# Optional semantic experiment v3

Approved by the user on 29 October 2026 following the MiniLM proposal. This adds
semantic features; it does not replace the mandatory TF-IDF/classical assignment.
All references, data, splits and v1/v2 source/model/evaluation evidence stay unchanged.

## Frozen protocol

- Use the original 843 training questions and the original two whole-group folds.
- Load `sentence-transformers/all-MiniLM-L6-v2` at the exact commit recorded in
  `configs/minilm-v3.json`. Verify all local files. Never upload questions or download
  model code during inference. Freeze all encoder parameters.
- Produce 384-dimensional unit-length sentence vectors on CPU. Preserve sentence
  order, negation, numbers and grade signs. Do not stem/lemmatize semantic input.
  Reject questions over 4,000 characters or 256 wordpieces, without silent truncation.
- Compare semantic-only features and semantic features combined with the reviewed
  v2 word/character TF-IDF branch at lexical weights 0.5, 1 and 2. Fit every lexical
  vocabulary and IDF within the corresponding training fold. Normalize the join.
- Compare Logistic Regression, LinearSVC and RBF SVC (`gamma=scale`). Use C values
  0.1, 1, 10 and 100, with unweighted and balanced class weights: 96 configurations,
  192 fold fits. No adaptive extension after observing scores.
- Select by mean grouped CV macro F1, then accuracy, lower fold standard deviation,
  lower C and earlier fixed candidate index. The raw selected classifier is the
  champion. Save a separate sigmoid-calibrated companion using the original grouped
  folds and `ensemble=False`. Calibration must not change champion selection.
- Preserve the protocol and all candidate scores. Save one best model per classifier
  family, out-of-fold predictions, source/dependency hashes and the champion.
- Evaluate the frozen models once on the previously observed 214-question holdout.
  Label this comparison **exploratory**. It cannot independently confirm generalization
  above 90%, even if the numeric target is reached. Do not use its errors to tune v3.

## Outputs and limits

New code lives in `ml/src/university_nlp/*_v3.py`; checks live in `ml/tests/test_v3.py`.
Configuration, evidence, figures and reports use distinct v3 paths. The separate
`.venv-semantic` and `requirements-semantic.txt` preserve the original environment.
The encoder lives under ignored `.cache/models/`; joblib artifacts also remain local.

SVM decision margins are not probabilities. Classification-only output keeps
`answer: null`; this experiment does not implement handbook retrieval, current-policy
verification, reliable out-of-domain rejection, an API, or Vercel deployment.
Inference timings must include actual encoding, with embedding caches cleared.
Model size excludes Python/Torch dependencies; free hosting feasibility remains open.

The source data is user-created with ChatGPT from the handbook, with lecturer approval
reported by the user. It is not a sample of real student conversations. Encoder
pretraining provenance and generated-question distribution limit real-world claims.

## Sources

- [MiniLM model card](https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2):
  pretrained encoder, 384 dimensions, Apache-2.0, 256-wordpiece default limit.
- [Sentence Transformers installation](https://www.sbert.net/docs/installation.html).
- Local assignment: `references/GROUP ASSIGNMENT - NLP.docx` (mandatory TF-IDF and
  two classical classifiers); see `docs/requirements.md` for traceability.
