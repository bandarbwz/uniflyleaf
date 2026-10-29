# NLP Implementation and Review Guide

This phase implements classification, not handbook question answering. All source
references and frozen v3 data remain unchanged. The user approved this phase on
28 October 2026: preprocessing, TF-IDF, two-model training, evaluation, saved
artifacts, tests, explanatory comments, and documentation.

## Read the code in this order

1. `ml/src/university_nlp/preprocessing.py`: regex cleaning, contractions, chat
   abbreviations, privacy masking, word tokenization, and lemmatization.
2. `data.py`: frozen-file checks and whole-group validation-fold allocation.
3. `modeling.py`: the shared TF-IDF/classifier pipeline.
4. `train.py`: training-only tuning, model choice, probability calibration, and saving.
5. `evidence.py` and `evaluate.py`: EDA, final metrics, figures, errors, and ethics checks.
6. `predict.py`: load the saved model and classify one question locally.
7. `ml/tests/`: meaningful behavior, leakage, calibration, and serialization tests.

Functions have docstrings and comments explaining intent, especially where a
seemingly convenient shortcut would leak data or remove meaningful information.

## Preprocessing choices

Normalize Unicode and whitespace, remove recognizable HTML tags and URLs, mask
recognizable emails and Malaysian mobile numbers, and lowercase text. Expand
unambiguous contractions and a short documented abbreviation list. Ambiguous
`'s` and `'d` are not expanded into guessed meanings. This is not a translation
system or a complete typo corrector.

Use readable word tokens for this small classical English corpus. Subword
tokenization would introduce additional vocabulary/training choices without a
requirement or established benefit here. Preserve negation, decimals, percentages,
course codes, comparison operators, and grade signs. Retain stopwords: words
such as "not", "before", "after", "from", and "to" can change intent or scope.

Choose POS-aware WordNet lemmatization because it generally retains recognizable
words while combining inflections. Stemming is compared on samples, not claimed
to have inferior measured model accuracy. Both approaches can mishandle names,
short context, and local language. Sample comparison evidence is saved with EDA.
The tokenizer is English-oriented; regional code-switching is only diagnostically
tested, not supported as a general multilingual capability.

## Leakage controls and experimental protocol

Only question text enters TF-IDF. Labels are targets; IDs, source sections,
answerability fields, and group IDs are never predictive features. The frozen
843/214 train/test split stays unchanged. Train uses only the training question
file. Validation uses two whole-group folds, required because some classes have
only two training groups.

Allocate folds by deterministic mixed-integer optimization of training label
counts and group metadata. Minimize normalized absolute deviations from half of
each class and half of all rows, while enforcing every label on both sides.
Save row IDs and group assignments before model fitting. Allocation does not use
question text or model scores. The saved assignment is the reproduction source
if a future solver version chooses an equally optimal allocation.

Fit TF-IDF within every fold. Compare `(1, 1)` and `(1, 2)` n-grams and C values
0.1, 1, 10 for Logistic Regression and LinearSVC. Select by mean grouped CV macro
F1. Exact configuration ties use lower fold standard deviation, lower C, then
unigrams. Model ties use lower fold standard deviation, then Logistic Regression.
All other settings are fixed in source, with exact source hashes saved.

Use full-pipeline, training-only sigmoid calibration if SVC wins. The vectorizer
is refitted inside calibration folds, not globally before calibration. With
`ensemble=False`, out-of-fold predictions fit the calibrator, then the estimator
is refitted on all training rows. Hyperparameter selection and calibration reuse
the two folds: this is not an independent nested calibration assessment. No
calibration quality claim is based on those reused folds. Evaluate the actual
calibrated champion separately from the raw SVC on the untouched holdout.

The project benchmarks are macro F1 >= 0.80 and local warm p95 inference <100 ms.
They are provisional project goals, not lecturer-mandated pass marks or cloud
performance guarantees. Record misses honestly. No additional tuning is allowed
in response to final test results without disclosing reuse and obtaining a fresh
independent evaluation set.

## Run commands

From the project root in VS Code's terminal:

```bash
source .venv/bin/activate
export PYTHONPATH="$PWD/ml/src"
export NLTK_DATA="$PWD/.nltk_data"
python -m pytest -q
ruff check ml
python -m university_nlp.train
python -m university_nlp.evaluate
python -m university_nlp.predict "How do I renew my student pass?"
```

Training and evaluation each refuse to overwrite an existing run. Do not rerun
the final test to choose a better model. A justified fresh experiment needs a new
run ID, documented reason, and the standing project approval. Reproduction can
use a separate clean checkout; preserve the original run and its holdout history.

The existing Python environment and local NLTK downloads are sufficient. There
are no model API charges, network downloads during inference, or new services.
Model binaries are local, ignored by Git, and must only be loaded from trusted
sources. Their hashes are recorded; a hash is not a defense against malicious
pickle contents. Source/metadata are shareable in the private repository, but
upload/publishing is outside this phase's execution scope.

## Interpreting results and answering boundaries

Macro metrics give every category equal weight. Weighted metrics give categories
weight proportional to test support. Accuracy is the fraction of correct labels.
Report both required models plus the actual saved probability-producing champion.
SVC margins are never called probabilities. Classification probabilities do not
measure handbook-answer correctness.

This closed-set model assigns an in-domain category even to unrelated input.
There is no validated rejection threshold yet. The local prediction response
explicitly says `classification_only`, with `answer: null` and no citations.
It must not be exposed as a completed student-advice system.

The later answer component must use reviewed handbook passages, pages, scope,
and answerability metadata. Missing details, conflicts, and missing programme
context require clarification or unsupported responses. A category is never
sufficient evidence for a policy answer. Handbook answer quality, current-policy
validity, authentication, hosting feasibility, backend endpoints, and all
frontend work remain separate gates.

## Ethics and limits

The 18 paired standard/informal prompts are small authored diagnostics fixed
before training. They are not independent real student conversations or a basis
for demographic fairness claims. Inspect three unrelated questions to expose
closed-set behavior. Compare two fictional contact-bearing questions to their
clean versions. Email/mobile masking does not remove every identifier, name,
passport number, or sensitive detail. Avoid raw operational logs in the future API.

The generated handbook corpus, limited independent groups, broad source templates,
and two-fold CV limit generalization. Keep classification, probability calibration,
out-of-domain handling, and factual answer quality as separate measurements.
