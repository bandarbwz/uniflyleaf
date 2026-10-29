# NLP v2 Results — Target Not Reached

Review completed: 29 October 2026. This report closes the previously approved v2
experiment. The requested target was accuracy and macro F1 both above 90%.
**The target was not reached.** No independent new test set is available.

## What changed

V2 corrects the WordNet normalization of "pass" to "pas" by using the first valid
base form, while retaining numbers, negation, course identifiers, and grade signs.
It compares word TF-IDF, character TF-IDF, and combined features; surface tokens
and safe lemmas; balanced and unweighted classes; five regularization values;
and the two assignment classifiers, Logistic Regression and LinearSVC.

All 180 planned configurations completed using the original two whole-group
validation folds, totaling 360 search fits. Both selected models were refitted;
the chosen SVC also received training-only full-pipeline sigmoid calibration.
No convergence warning was accepted. No question, label, original file, dataset
split, group, v1 code, or v1 model was changed. Model selection used only training
CV scores. No test-derived rules, augmented questions, or label changes were added.

See [protocol](nlp-v2-protocol.md),
[all candidate scores](../artifacts/nlp-v2/cv-results.json), and
[frozen selection](../artifacts/nlp-v2/selection.json).

## Training-only selection

Both winning configurations use word unigrams+bigrams with safe lemmas, surface
character 3–5 grams, equal word/character branch weights, balanced class weights,
and C=0.1. Each feature branch is fitted separately inside each training fold.

| Model | Mean fold accuracy | Mean fold macro F1 | F1 fold 0 / fold 1 |
| --- | ---: | ---: | --- |
| Logistic Regression | 70.23% | 66.68% | 64.42% / 68.94% |
| LinearSVC, selected | 71.18% | 67.36% | 63.96% / 70.76% |

The best v1 SVC mean CV macro F1 was 65.02%; v2 improves it by 2.34 percentage
points. The pooled out-of-fold macro F1 is a different statistic: v2 SVC is
67.68%, with pooled accuracy 71.17%. Neither statistic is independent of model
selection; the same small folds were used repeatedly to select configurations.

Best mean CV macro F1 within each representation family was 65.56% for words,
65.55% for characters, and 67.36% for combined features. These are maxima over
different configurations, not controlled causal estimates of each feature's
benefit. The 180-candidate search can overfit the reused folds.

## Previously observed holdout: exploratory comparison only

The 214-row holdout was already examined in v1. After freezing v2, one comparison
was performed on it. These are **exploratory figures**, not fresh generalization
evidence. The old holdout was not fitted, but its earlier error analysis informed
the improvement task, so it cannot regain untouched-test status.

| Model | Accuracy | Macro precision | Macro recall | Macro F1 | Weighted F1 |
| --- | ---: | ---: | ---: | ---: | ---: |
| V2 Logistic Regression | 76.64% | 77.49% | 78.22% | 75.54% | 75.38% |
| V2 raw LinearSVC | 79.91% | 79.91% | 81.58% | 78.94% | 78.71% |
| V2 saved calibrated SVC | 78.50% | 78.07% | 79.97% | 77.64% | 77.46% |

The raw SVC correctly classified 171/214 questions. The saved calibrated SVC
classified 168/214 correctly and made 46 errors. Relative to the v1 calibrated
champion, saved-model accuracy increased from 77.57% to 78.50% and macro F1 from
76.38% to 77.64%. The v1 Logistic Regression baseline still exceeds the v2 saved
champion on both legacy metrics. No model was switched after this comparison.

Calibration changed 22 labels compared with raw SVC: four errors were fixed,
seven previously correct labels became wrong, and eleven changed between wrong
labels. This is why raw classifier and calibrated artifact scores are separated.
The calibrated artifact's log loss is 0.8197 and summed multiclass Brier score is
0.3269. Classification probabilities do not measure handbook-answer correctness.

![Exploratory comparison](../outputs/figures/nlp-v2/exploratory-comparison.png)

Full evidence: [metrics](../outputs/metrics/nlp-v2/exploratory-metrics.json),
[predictions](../outputs/metrics/nlp-v2/legacy-predictions.json),
[errors](../outputs/metrics/nlp-v2/legacy-champion-errors.json), and
[confusion matrix](../outputs/figures/nlp-v2/exploratory-confusion-matrix.png).

## Why feature tuning was insufficient

The evidence points to limited topic coverage and difficult category boundaries
as contributors; it does not prove that 90% is impossible for every approach.
Some categories have only two independent training groups. In Add / Drop
Subjects, 17 training questions concern timing and late requests and 24 concern
penalties and late-drop fees. The subject-withdrawal family is in the holdout.
For Visa / Student Pass, training groups contain 51 and 9 questions. Keeping
these groups intact gives very uneven per-class validation coverage.

This evaluates transfer to held-out source-fact/template families, which is more
demanding than recognizing another near-paraphrase of a trained question. Do not
silently weaken that protocol or move similar rows into training to raise scores.
Grouping may conservatively cover broader topics than near-duplicates; any audit
of its granularity must be justified independently of the desired score and must
not overwrite this experiment's split.

The v2 pooled OOF recalls are especially low for Registration (16.67%), Attendance
(24.24%), and Withdrawal (29.63%). These training-only diagnostics support a
coverage investigation. They do not by themselves establish incorrect labels.

Examples of actual calibrated-model errors on the observed holdout:

| ID | Question | True -> predicted | Interpretation |
| --- | --- | --- | --- |
| 62 | Is the academic calendar subject to amendment? | Academic Calendar -> Grading | Raw SVC was correct; calibration changed the top category. This is an observed calibration regression. |
| 125 | When do students need to validate their subjects? | Registration -> Grading | Generic subject terminology does not clearly distinguish the procedure for this model. The handbook p. 7 places subject validation under registration. |
| 128 | In which week of the semester should students register their subjects? | Registration -> Academic Calendar | Timing vocabulary competes with the registration action. The question belongs to the subject-registration rule on handbook p. 7. |
| 130 | What is the registration period for subjects? | Registration -> Add / Drop Subjects | Registration and add/drop both describe subject procedures and periods, but are distinct rules on handbook p. 7. |
| 206 | Until when can students withdraw from subjects? | Add / Drop Subjects -> Fees & Payment | The source rule combines subject withdrawal, transcript status, and fee obligations. The action's scope matters; the known deadline difference remains an answerability caveat. |

The linguistic interpretations above are hypotheses based on wording and source
context, not causal feature-attribution results. No model was edited in response.

## Runtime, diagnostics, and verification

The saved champion is 2,179,536 bytes. For 100 warm local single-query calls,
clearing the safe-lemma cache each time, median inference was 1.93 ms and p95 was
2.60 ms. This excludes process/model/resource loading, network, retrieval, and
backend work. It does not establish Vercel feasibility or deployed latency.

The existing 18-pair language diagnostic produced 17/18 correct standard and
18/18 correct informal predictions. These previously observed, small authored
examples are not a representative fairness evaluation. Unrelated questions still
receive university categories; the weather question received Registration with
probability 0.6109. No validated out-of-domain rejection exists.

The terminal smoke check now displays "student pass" correctly. Unit tests cover
the normalization correction, all nine representations, serialization, no
vocabulary fitting during prediction, bounded input, and classification-only
output. Preservation hashes verify unchanged references, datasets, and v1
artifacts. Both versions remain reproducible and their binary models stay local.
The full implementation still produces no handbook answer.

## Next decision

The approved v2 experiment is complete; the >90% objective remains unmet.
Repeating a larger search against the known holdout would not establish success.
The next justified step is a source-linked coverage and label-boundary audit,
followed by an approved plan for genuinely varied training examples and a new
independent evaluation set. Any data additions or grouping revision require a
separate concrete proposal and approval; neither is performed by this report.

If a stronger semantic representation is later considered as a product addition,
retain the assessed TF-IDF/classical-model work and document extra dependencies,
resource costs, and the evaluation design before implementation. No semantic
model has been downloaded and no additional model result is claimed here.

Verification on 29 October 2026: all 31 tests passed, Ruff checks and formatting passed, and independent reconstruction confirmed all saved comparison metrics, 46 champion errors, and selection from all 180 candidates. Original references and both experiment versions passed preservation checks.
