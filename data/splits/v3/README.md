# Frozen Version 3 Train/Test Split

Date: 27 October 2026. Authorization: the user approved the data-division step only. No model training, package installation, or validation-fold assignment was performed.

| Partition | Questions | Fraction | Split groups | Categories |
| --- | ---: | ---: | ---: | ---: |
| Training | 843 | 79.754% | 111 | 18 |
| Final test | 214 | 20.246% | 46 | 18 |
| Total | 1,057 | 100% | 157 | 18 |

## Outputs

- [train.csv](train.csv): training input, preserving the four source columns and original row order.
- [test.csv](test.csv): held-out final test input, with the same schema.
- [manifest.csv](manifest.csv): stable ID, category, split group, and partition for all 1,057 core records.
- [split-summary.json](split-summary.json): algorithm/settings, class-by-class counts and ratios, group counts, and input/output hashes.
- [validation.json](validation.json): independent saved-file checks.

The input is [student_inquiries_core_v3.csv](../../processed/student_inquiries_core_v3.csv). Group membership comes from [record_review_v3.csv](../../review/record_review_v3.csv), not a new lexical grouping. The 23 auxiliary questions remain excluded from both partitions. Every core record appears exactly once, unchanged.

## Method and constraints

The target is 20% test rows, with approximately the same test fraction for each category. Whole `split_group` units are allocated together, including groups that span categories. The assignment asks for stratification; it does not require an exact 80/20 ratio.

The deterministic allocator uses seed 42 with xorshift32, 128 initial assignments, at most 60 improving steps per assignment, all single-group flips, and 400 seeded swap candidates per step. It minimises the sum of squared per-category deviations from 0.20 plus twice the squared overall deviation. A penalty of 100 applies to every missing test group or shortfall below two training groups in a category. The final output is checked to meet these constraints. This is a bounded heuristic, not a claim of a globally optimal partition.

The search uses category counts and group membership only. It never uses question content, fitted features, predictions, or model scores. Multiple internal candidate assignments are part of this single pre-training allocation; do not repeat the search after viewing model results to obtain a better score.

Exact per-category 80/20 balance is impossible with these indivisible groups. The achieved test fractions range from 15.38% for Attendance (6/39) to 26.79% for Add / Drop Subjects (15/56). The latter has only three groups overall. All 18 labels appear on both sides, and each retains at least two training groups. This preserves a necessary condition for later grouped validation; actual fold feasibility and calibration still need checking in the modelling phase.

## Verification and use

Independent Python verification confirmed zero overlap in IDs, split groups, semantic families, and exact questions after trimming/lowercasing. All saved rows equal their source rows; all core IDs are covered once; no auxiliary IDs enter either partition. Input, review, output, and builder hashes were checked. The original CSV is unchanged.

Only `question` is a model feature; `category` is the target. IDs, source sections, group IDs, and review metadata must never become prediction features. Fit preprocessing decisions, TF-IDF, tuning, calibration, and thresholds using training data and grouped validation only. Keep test results for final evaluation after model selection. Do not regard the final test as new real-world data: it is a holdout from the already reviewed, generated handbook dataset.

Reproducibility: [builder](../../../work/split-v3/build.mjs) and [independent verifier](../../../work/split-v3/verify.py). Existing outputs are protected against differing overwrites. Any later justified split revision must use a new version with a documented reason, not silently replace this holdout.
