# NLP v2 Improvement Protocol

Authorized on 28 October 2026 after review of v1. Target: accuracy **and** macro
F1 strictly greater than 0.90. A target is not a promised result. No source data,
labels, groups, split assignments, or v1 artifacts may be changed.

## Scope and code

New versioned modules are `preprocessing_v2.py`, `modeling_v2.py`, `train_v2.py`,
`evaluate_v2.py`, and `predict_v2.py` under `ml/src/university_nlp/`. They preserve
the exact v1 modules so existing saved pipelines still reproduce their behavior.
English docstrings/comments explain the processing and leakage controls.

V2 compares surface word tokens with POS-aware `wordnet.morphy` normalization.
Unlike shortest-lemma selection, `morphy` retains an already-valid noun such as
"pass". Retain negation, numbers, grades, and all stopwords. Existing conservative
noise/PII cleaning is reused. This is a general linguistic correction; no
question-to-label rules are added after seeing v1 errors.

## Fixed search budget

The 843-row training partition and exact two group-fold assignments from v1 are
reused. No search for easier splits is allowed. Every TF-IDF vocabulary and IDF
is fitted inside its training fold, including both branches of combined features.

Nine feature specifications are compared:

- Word unigrams or unigrams+bigrams, each with surface or safe-lemma tokens: four.
- Character `char_wb` n-grams of lengths 3–5 on normalized surface text: one.
- Combined word unigrams+bigrams and surface character features, with either
  word normalization and character weight 0.5 or 1.0: four.

Each branch has L2 normalization, sublinear TF, min_df=1, and at most 50,000
features. Combined branches are normalized again to keep regularization scales
comparable. Character pieces supplement classical TF-IDF rather than replacing
the assignment's required word unigram/bigram comparison.

Compare Logistic Regression and LinearSVC with C in 0.1, 1, 10, 30, 100 and
class_weight in None or balanced. This is 180 candidates and 360 grouped fits.
Class balancing is computed by the classifier inside each fit. One CPU thread
and serial candidates bound resource use; no new packages or paid services.

Select by mean grouped CV macro F1, then accuracy, lower F1 standard deviation,
lower C, and earlier fixed candidate index. Freeze protocol and candidate list
before fitting, and save all scores, not just the winner. An expanded search can
overfit the reused validation folds; reported CV selection scores are not an
independent final evaluation.

Refit the best of each model family. If SVC wins, use the same fixed sigmoid
calibration method with the entire pipeline inside training-only group folds.
Keep raw and calibrated objects and results distinct. No calibration or champion
choice is made using the legacy test results.

## Evaluation honesty

The original 214 test questions were observed during v1 and informed this
improvement request. V2 can make one post-freeze comparison on that set, but it
must be labeled **exploratory, previously observed holdout**. It is not a fresh
test, even though those rows are not fitted by the models. No repeated tweaking
until the old test reaches 90%, moving related questions across groups, or
reporting training accuracy as test accuracy is allowed.

A genuinely new, independently labeled evaluation set remains necessary to
confirm a >90% claim. It should cover all 18 categories and realistic boundaries,
with its contents withheld from model development until the configuration is
frozen. No new data is silently invented or merged into this approved experiment.
The v1 informal-language examples are also already observed and remain diagnostics.

## Commands

```bash
source .venv/bin/activate
export PYTHONPATH="$PWD/ml/src"
python -m pytest -q
python -m university_nlp.train_v2
python -m university_nlp.evaluate_v2
python -m university_nlp.predict_v2 "How do I renew my student pass?"
```

Training and comparison refuse to overwrite existing runs. Read saved outputs
instead of rerunning completed experiments. Model binaries remain local and
ignored by Git. Loading untrusted joblib files is unsafe. Classification output
still has no handbook answer or verified out-of-domain rejection; these are
separate backend quality gates.
