# NLP v3 results: semantic features, target not reached

Completed and checked on 29 October 2026. The approved MiniLM experiment ran all
96 configurations with no data changes. **Neither accuracy nor macro F1 reached
90%.** The selected champion scored 78.97% accuracy and 78.15% macro F1 on the
previously observed holdout. RBF SVM had the highest exploratory scores, 81.31%
and 81.15%, but was not selected by training validation. No post-test switch was made.

## Implementation and assignment alignment

Added a frozen, local `all-MiniLM-L6-v2` sentence encoder at revision
`1110a243fdf4706b3f48f1d95db1a4f5529b4d41`. The model maps a question to 384
numbers describing its sentence meaning. Logistic Regression, LinearSVC and RBF
SVC then learn the category mapping. The encoder's weights are never trained on
our data. This is classification, not generative answering or handbook retrieval.

The optional lexical branch reuses v2 word/character TF-IDF. Its vocabulary and
IDF are fitted inside each training fold. Semantic preprocessing retains sentence
order, negation and numbers and avoids stemming. All 843 training questions fit
the 256-wordpiece limit; the maximum was 25. Longer runtime questions are rejected
explicitly rather than silently truncated. Recognized emails and Malaysian mobile
numbers are masked; this is a limited safeguard, not full personal-data detection.

The required assignment TF-IDF/classical work remains preserved in v1/v2. Semantic
features are an additional experiment. No new label rules, augmented questions,
test-driven corrections, reference edits or split/group changes were introduced.
Only question text is used as a feature. See the [frozen protocol](nlp-v3-protocol.md).

## Training-only model selection

Used the same two whole-group validation folds as v1/v2, with 843 total training
questions. Four lexical weights, four regularization values and two class-weight
options across three classifier families gave 96 configurations / 192 search fits.
The selection rule was fixed before fitting: mean macro F1, accuracy, lower F1
standard deviation, lower C and earlier fixed index. No convergence failure was accepted.

| Best model per family | Lexical weight | C | Class weight | Mean CV accuracy | Mean CV macro F1 |
| --- | ---: | ---: | --- | ---: | ---: |
| Logistic Regression | 1.0 | 0.1 | balanced | 74.61% | 71.72% |
| LinearSVC, selected | 0.5 | 0.1 | balanced | 74.85% | 71.92% |
| RBF SVC | 0.5 | 1.0 | balanced | 68.45% | 62.23% |

The selected LinearSVC's two fold macro F1 scores were 71.09% and 72.76%. Its
pooled out-of-fold accuracy was 74.85% and pooled macro F1 was 71.48%; pooled
metrics differ from the mean of fold metrics. These scores were used for selection
and are not independent evaluation. Repeated search on the same two folds can
overfit them. Mean selected CV macro F1 rose from v2's 67.36% to 71.92%, a 4.56
percentage-point gain, but this did not translate into a clear legacy-test gain.

Evidence: [all candidate scores](../artifacts/nlp-v3/cv-results.json),
[selection](../artifacts/nlp-v3/selection.json),
[OOF predictions](../artifacts/nlp-v3/training-oof.json), and
[input audit](../artifacts/nlp-v3/training-input-audit.json).

## Exploratory comparison on the previously observed holdout

The old 214-question holdout was already examined in v1/v2. It was not fitted or
used to select v3 configurations. However, the improvement project follows prior
observations of its performance, so these scores are exploratory. They cannot be
presented as fresh independent generalization estimates.

| Artifact | Correct / 214 | Accuracy | Macro precision | Macro recall | Macro F1 |
| --- | ---: | ---: | ---: | ---: | ---: |
| Logistic Regression | 163 | 76.17% | 76.33% | 77.67% | 74.95% |
| LinearSVC / saved champion | 169 | 78.97% | 79.66% | 80.34% | 78.15% |
| RBF SVC | 174 | 81.31% | 83.54% | 82.16% | 81.15% |
| Separate calibrated companion | 169 | 78.97% | 79.12% | 80.12% | 78.27% |

The champion made 45 errors. RBF's higher legacy score did not justify replacing
the preselected champion: doing that would use the holdout for selection.
The v2 raw LinearSVC had 79.91% accuracy / 78.94% macro F1, slightly better than
the v3 raw champion. The v2 calibrated champion had 78.50% / 77.64%. Comparisons
must identify raw versus calibrated artifacts because calibration can change labels.

![V3 exploratory comparison](../outputs/figures/nlp-v3/exploratory-comparison.png)

Evidence: [complete metrics](../outputs/metrics/nlp-v3/exploratory-metrics.json),
[all predictions](../outputs/metrics/nlp-v3/legacy-predictions.json),
[champion errors](../outputs/metrics/nlp-v3/legacy-champion-errors.json),
[confusion matrix](../outputs/figures/nlp-v3/exploratory-confusion-matrix.png), and
[independent arithmetic audit](../outputs/metrics/nlp-v3/independent-audit.json).

## Verification and practical limitations

- All 43 tests passed. Ruff checks and formatting checks passed. Saved-model reload
  preserved predictions. Independent arithmetic rebuilt all five confusion matrices
  and all per-class, macro and weighted metrics from saved predictions. It also
  checked the 96 candidates, selection rule, error list and original fold identity.
- SHA-256 checks confirmed unchanged source references, data, groups and v1/v2
  code/models/evaluation evidence. The optional environment passed `pip check`.
- Local offline prediction of "How do I renew my student pass?" returned
  `Visa / Student Pass`, with `answer: null`. Raw SVM margins are not exposed as
  probabilities. The calibrated companion is stored separately.
- The previously observed diagnostic set gave 18/18 correct standard prompts and
  17/18 informal variants. This small reused set is not representative accuracy.
  Unrelated prompts still receive categories: out-of-scope rejection remains missing.
- Warm CPU inference over 100 individual questions had median 5.94 ms and p95
  6.54 ms with embedding and lemma caches cleared each time. This excludes model
  loading, network, retrieval and the application; it is not Vercel latency.
- The encoder files occupy 91,617,680 bytes. The champion classifier artifact is
  2,215,159 bytes. Python/Torch dependencies add substantial storage/memory beyond
  these figures. Free Vercel hosting feasibility is not established by this experiment.
- The pinned sklearn version emits a future deprecation notice for explicit
  `SVC(probability=False)`. Calibration already uses `CalibratedClassifierCV`; the
  notice is not a convergence failure. Preserve this run and revisit API compatibility
  in any future approved dependency upgrade.

The generated English questions and sparse independent topic groups still limit
generalization claims. Better internal semantic scores do not prove 90% is possible
on this data. No answers, factual-answer accuracy, current-policy verification,
backend API, frontend, authentication or deployment were implemented in this phase.
No paid API was used and no questions were uploaded for model processing.

## Running the saved classifier

From the active project root:

```bash
PYTHONPATH=ml/src HF_HUB_OFFLINE=1 TOKENIZERS_PARALLELISM=false \
  .venv-semantic/bin/python -B -m university_nlp.predict_v3 \
  "How do I renew my student pass?"
.venv-semantic/bin/python -B -m pytest -q -p no:cacheprovider ml/tests
```

See [environment setup](environment.md) to restore the optional environment and
encoder. Training and evaluation commands deliberately refuse to overwrite an
existing run. Preserve existing evidence before any separately approved rerun.

Further quality work needs a new approved protocol; new independently reviewed
evaluation questions would be needed to confirm a generalization target. Expanding
training topic coverage may help, but was not authorized or performed in v3.
