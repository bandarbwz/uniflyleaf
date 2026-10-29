# NLP Experiment v1 — Results and Review

Completed: 28 October 2026. Run: `nlp-v1`. This is a completed classification
experiment and a reproducible baseline, not a release-ready handbook assistant.
The user approved preprocessing, TF-IDF, both models, evaluation, comments,
tests, and documentation. No application, deployment, or answer generator was built.

## Data and protocol

The original references, corrected datasets, and frozen v3 holdout are unchanged:
843 training questions and 214 test questions, with 18 categories on each side.
The training set contains 111 whole groups; the test set contains 46. The 23
auxiliary questions remain excluded from fitting and scored evaluation.

The training-only allocator produced validation folds of 422 and 421 rows. All
classes appear in each fold, with no shared group. Class balance is approximate:
the indivisible Visa groups produce 9 versus 51 validation examples, and Change
Programme produces 37 versus 5. This makes two-fold scores variable. Group
integrity takes precedence over an artificially balanced row-wise split.

Both algorithms used the same preprocessing, group folds, two TF-IDF n-gram
settings, and C values 0.1, 1, 10. Twelve total configurations were tested, each
with two grouped fits. No final-test score entered selection. Convergence warnings
were treated as errors; the run completed without them.

## Training-only selection

| Model | Selected C | N-grams | Mean CV macro F1 | Fold 0 / Fold 1 |
| --- | ---: | --- | ---: | --- |
| Logistic Regression | 10 | Unigrams | 0.6205 | 0.5822 / 0.6588 |
| LinearSVC | 10 | Unigrams + bigrams | 0.6502 | 0.6243 / 0.6762 |

LinearSVC was selected before opening the final test questions. Its full pipeline
was then sigmoid-calibrated using training-only group folds, followed by a full
training-data refit. Calibration uses the same folds as tuning; it is not an
independent nested estimate. The actual calibrated object is saved as
`artifacts/nlp-v1/champion.joblib`. Full candidate results, source/config hashes,
package versions, and model hashes are in `artifacts/nlp-v1/metadata.json`.

## Final held-out results

| Model | Accuracy | Macro precision | Macro recall | Macro F1 | Weighted precision | Weighted recall | Weighted F1 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Logistic Regression | 0.7897 | 0.8103 | 0.7972 | 0.7862 | 0.8144 | 0.7897 | 0.7835 |
| LinearSVC, uncalibrated | 0.7757 | 0.7780 | 0.7850 | 0.7687 | 0.7839 | 0.7757 | 0.7661 |
| Saved champion, calibrated SVC | 0.7757 | 0.7959 | 0.7760 | 0.7638 | 0.8059 | 0.7757 | 0.7704 |

Logistic Regression performs better on this holdout despite losing in grouped
CV. Do not silently switch the champion based on the test: that would turn the
test into a model-selection set. Preserve this result and use training-only
development plus a new independent evaluation set for a justified future revision.

The saved champion correctly classified 166 of 214 questions and made 48 errors.
The macro F1 project target of 0.80 was **not met**. This is not an assignment
pass/fail determination; the handout's 0.80 figure is an illustrative benchmark.

Calibration changed 19 labels relative to raw SVC: six errors were fixed, six
previously correct labels became wrong, and seven changed from one wrong label
to another. Equal accuracy does not mean equal predictions. The calibrated
champion's log loss was 0.9140 and summed multiclass Brier score was 0.3321;
Logistic Regression's were 0.9847 and 0.3720. These compare different selected
models; they do not establish that calibration universally improves quality.

See [complete metrics](../outputs/metrics/nlp-v1/metrics.json),
[all predictions](../outputs/metrics/nlp-v1/test-predictions.json), and
[all 48 errors](../outputs/metrics/nlp-v1/champion-errors.json).

## Confusion matrix interpretation

![Champion confusion matrix](../outputs/figures/nlp-v1/champion-confusion-matrix.png)

The largest single confusion is Add / Drop Subjects -> Fees & Payment (5 rows),
followed by Withdrawal -> Examination (4 rows). Add / Drop Subjects -> Grading
and Examination -> Grading each occur three times. Shared words such as fees,
withdrawal, transcript, grade, and examination do not uniquely identify the
requested procedure.

Lowest recalls are Withdrawal 2/7 (28.57%), Add / Drop Subjects 5/15 (33.33%),
Grading 4/12 (33.33%), Credit Exemption 7/13 (53.85%), and Registration 7/12
(58.33%). Several other categories are perfect on this small holdout, which does
not establish reliable real-world coverage or correct policy answers.

## Five actual error cases

These are explanations inferred from the question wording, label guide, and
reviewed handbook context, not proven causal feature-attribution experiments.
No labels, rules, or models were changed after observing these cases.

| ID | Original question | True -> predicted category | Likely cause and source context |
| --- | --- | --- | --- |
| 206 | Until when can students withdraw from subjects? | Add / Drop Subjects -> Withdrawal | "Withdraw" is shared with leaving the university; the object "subjects" determines the intended scope. The held-out subject-withdrawal family was not duplicated into training. Handbook pp. 7, 11, 13 also have a timing difference, so a future answer must not invent a single settled deadline. |
| 303 | What happens financially if a student does not register for subjects and does not apply for deferment? | Fees & Payment -> Registration | The explicit financial intent competes with registration and deferment words. The financial handbook p. 34 discusses a penalty and a later registration consequence; its wording caveat remains in the review ledger. |
| 358 | What CGPA is required for the Dean's List award? | Grading -> Graduation | CGPA is common to award and graduation requirements. The requested award, not CGPA alone, determines the label. The Dean's List is described on handbook p. 14. |
| 899 | If a student has already enrolled in an exempted subject, is the course fee refunded? | Credit Exemption -> Fees & Payment | Refund wording overcomes the narrower exemption procedure. The label guide places procedure-specific fee rules with that procedure; handbook p. 35 places this case under credit exemption. |
| 1009 | How long does a student have to submit a written appeal to the Disciplinary Panel? | Disciplinary -> Grading | Appeals appear in multiple procedures, including re-marking. The named Disciplinary Panel should distinguish the route; handbook pp. 44–45 provide its scope. |

The weak classes and unfamiliar held-out procedure families require more
independent coverage before release. Moving related questions across the frozen
split, relabeling errors to match predictions, or tuning on these test cases is
not an acceptable way to improve the reported result.

## EDA and linguistic review

Training class counts range from 27 (Withdrawal) to 65 (Fees & Payment), a ratio
of 2.41. Character and word-count histograms and raw examples are saved in
`outputs/figures/nlp-v1/`. The training noise screen found 25 contraction matches,
31 abbreviation matches, 49 questions with digits, 34 with explicit negation,
and 14 with the screened symbols. It found no URLs, HTML, repeated whitespace,
or non-ASCII characters. These are regex-screen counts, not a complete linguistic
audit; curated text is cleaner than many real chat messages.

Sample stem/lemma comparisons support the readability choice of lemmatization,
not a measured superiority claim. Review also exposed a WordNet artifact:
"student pass" becomes "student pas" in the processed text. Training and
inference consistently use the same tokenizer, but this normalization is
semantically undesirable. It is retained in frozen v1 and recorded for a future
training-only revision; the saved model was not silently changed after testing.

## Informal-language and privacy diagnostics

The 18 authored standard/informal pairs were fixed before training. Standard
accuracy was 17/18 (94.44%); informal accuracy was 18/18 (100%). The changed pair
concerned permanent university withdrawal. This tiny, recognizable keyword-based
set does not prove that informal text is easier, that the model is fair, or that
it understands Malay. General multilingual behavior is not implemented.

Three unrelated questions still received university categories. For example,
"What is the weather tomorrow?" was classified as Registration with probability
0.7015. There is **no validated out-of-scope rejection threshold**. Never interpret
classification probability as the probability of a correct handbook answer.

The two fictional email/mobile contact examples were masked and retained the same
category as their contact-free versions. This is a narrow utility check. Names,
passport numbers, and unrecognized contact formats may remain. The future API
should minimize logging and avoid storing unmasked questions by default.

See [diagnostic evidence](../outputs/metrics/nlp-v1/ethics-diagnostics.json).

## Runtime and package evidence

The champion artifact is 702,896 bytes (about 686.4 KiB). On this local ARM Mac,
100 single-question calls had median 1.09 ms and p95 1.33 ms with a warm model and
language resources, clearing the tokenizer cache for every query. The first
measured call was 1.19 ms after resource/model initialization; it is **not** a
process cold start. The local <100 ms p95 benchmark was met.

These measurements exclude process start, resource/model loading, HTTP, auth,
retrieval, and network time. The artifact size excludes the Python runtime,
Scikit-learn, SciPy, and NLTK resources. Vercel feasibility is still untested.

## Code review and verification

- Meaning-preserving regex checks cover negation, thresholds, grade signs, course
  codes, markup, chat abbreviations, empty input, and limited PII masking.
- Training and calibration both fit the vectorizer inside the fold pipeline.
  A regression test spies on calibration fits to verify that ordering.
- Group-fold tests cover cross-category groups and reject impossible allocations
  or group leakage. Final saved fold checks compare IDs, groups, and families.
- Saved-model checks verify hashes, reload predictions, and normalized probability
  distributions. The terminal prediction path returns classification only.
- Independent metric checks reconstruct every confusion matrix and macro/weighted
  metric from saved predictions, without refitting or selecting anything.
- All five original reference hashes remain unchanged. The frozen split remains
  unchanged. Ruff checks and formatting passed; the final suite has 16 tests.

## Remaining gates

Classification implementation/training/evaluation are complete for v1. Quality
limitations remain open, including weak categories, the lemmatization artifact,
and no validated rejection. Any improvement needs an approved experiment and an
honest evaluation strategy after this holdout has now been observed.

Next in the planned delivery order is an approved Vercel feasibility check using
the real artifact, then reviewed handbook retrieval and modular application
backend work. Handbook citations, clarification/unsupported behavior, independent
answer-quality tests, accounts, persistence, quotas, feedback, frontend, and final
report/slides remain unfinished. No answer-quality claim is made by these results.
