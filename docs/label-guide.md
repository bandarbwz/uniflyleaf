# Student Inquiry Label Guide

Date: 27 October 2026. Version: 3. Status: approved classification-data correction and full record review complete.

## Current version 3

Use [student_inquiries_core_v3.csv](../data/processed/student_inquiries_core_v3.csv), containing 1,057 questions across 18 categories, for the next approved classification experiment. The [complete collection](../data/processed/student_inquiries_v3.csv) retains 1,080 questions, including 23 auxiliary composite examples excluded from both fitting and scored evaluation.

The [completion report](data-review-v3.md) defines the latest boundary rules, all remaining source-answerability limitations, and verification results. [record_review_v3.csv](../data/review/record_review_v3.csv) covers every record; [semantic_groups_v3.csv](../data/review/semantic_groups_v3.csv) provides all families and split groups; [corrections_v3.csv](../data/review/corrections_v3.csv) contains the exact delta from version 2. The review is complete for classification; it does not establish that every question has an exact answer in the handbook or that policy is current.

Version 3 adds rule L06: direct W definitions → Grading; unmet graduation requirements → Graduation; procedure-specific application charges stay with the procedure; repeat-subject fees and expulsion fee forfeiture → Fees & Payment; programme-change grade-transfer approval → Change Programme; hostel exit → Hostel. Q04 clarifies ambiguous text and unsupported presuppositions. S03 maps source sections to the actually reviewed passages. Full ID-level decisions and evidence are in the ledger/report. Use only question/category as model feature/target; preserve grade signs, numbers, and negation. Always partition by `split_group`.

The version 1/2 sections below are retained as historical batch records. Their pending-review statements are superseded by the version 3 report; do not restart those reviews or use older derivatives as the current training input.

## Version 2 history

The user approved the proposed second batch by asking to continue. [student_inquiries_v2.csv](../data/processed/student_inquiries_v2.csv) was that batch's derivative: 1,080 records across 18 categories. The original and version 1 remained unchanged. The sections below describing version 1 preserve its history.

[corrections_v2.csv](../data/review/corrections_v2.csv) is a delta **from version 1**, containing 59 field edits across 56 records: 39 category edits, 19 question edits, and one source-section edit. Replay the version 1 ledger first when reconstructing from the original.

| Rule | Approved version 2 application | Handbook evidence |
| --- | --- | --- |
| L01 | Move 376, 377, 379–383, 385, 389, 390, 392, 414–417, 420, 421 from Attendance to Visa / Student Pass. | pp. 17–18: pass conditions and renewal. |
| L04 | Move 938–960, excluding previously removed 943/945, from Withdrawal to Fees & Payment. Extend the refund boundary to eligibility and refund applications as well as calculations. | p. 28 clause 1.9; p. 30 refund policy. This does not settle policy interpretation. |
| L05 / S02 | Move 616 to Grading and set its source section to Academic Standing. | p. 11: undergraduate CGPA below 2.00 and probation. |
| Q03 | Clarify scope in 347, 348, 420, 424, 547, 548, 550, 616, 617, 658–660, 789, 790, 858, 863, 864, 866, 867. Exact old/new wording is in the ledger. | pp. 8, 11, 14, 16–18, 35. |

These changes clarify undergraduate versus postgraduate rules, programme-change versus external transfer, student-pass conditions, and exemption procedures. Question 866 still asks for a rationale the source does not provide; adding context does not make that rationale supported.

Independent saved-file verification confirmed the authorized IDs/fields, exact ledger replay, unchanged IDs/order, populated fields, 18 original category names, and 1,080 unique questions after trimming/lowercasing. Version 2 SHA-256: `97dd863990a26260f00c69303728819bd909d9c5e7065fb4e9679a597af16e03`.

Category counts now range from 37 (Withdrawal) to 81 (Fees & Payment); Attendance has 40, Visa / Student Pass 79, and Grading 59. Do not artificially rebalance by inventing or duplicating examples.

### Partial semantic and answerability review

- [paraphrase_review_v2.csv](../data/review/paraphrase_review_v2.csv) records 12 candidate families/boundaries, with stable IDs, current questions, evidence locations, and review notes. It is **not** a complete grouping of all 1,080 records and is not a split manifest. Candidate page references identify review evidence, not a claim that every question in a family has identical scope.
- [answerability_review_v2.csv](../data/review/answerability_review_v2.csv) records 15 open cases, including missing source details, unclear context, source differences, and unresolved financial wording. Blank record IDs mean a source-level issue requiring record mapping, not a missing dataset ID.
- Preserve letter-grade signs, numbers, negation, and programme scope during similarity review. A and A-minus, or different numeric thresholds, must not collapse merely because punctuation is stripped.
- Complete semantic grouping and remaining label/source review before splitting or training. Confirm the number of independent groups per category before choosing cross-validation folds.
- No additional questions were removed in this batch. No model or application has been run.

## Data and scope

The user created the original questions with ChatGPT from the supplied Student Handbook and reported specific lecturer approval of this construction method. The questions are generated/curated examples, not a collection of real student messages.

- Original: [student_inquiries_dataset.csv](../references/student_inquiries_dataset.csv), 1,083 records; preserved unchanged.
- Derived version: [student_inquiries_v1.csv](../data/processed/student_inquiries_v1.csv), 1,080 records across the same 18 categories.
- Change ledger: [corrections_v1.csv](../data/review/corrections_v1.csv), 43 field edits affecting 42 retained records, plus 3 duplicate exclusions.
- Evidence: [Student Handbook](../references/131_CITYU_INTERNATIONAL_STUDENT_HANDBOOK.pdf), version `v5.10122025`; page references below are printed page numbers.

Version 1 implements only the correction batch approved by the user on 27 October 2026. The category descriptions below guide further review; they do not mean that every existing record has already been reconciled with every boundary rule. Further data changes require a concrete proposal and approval.

The four-column schema remains `id`, `question`, `category`, `source_section`. Preserve original IDs and row order. IDs 336, 943, and 945 are intentionally absent from version 1; do not renumber the remaining records. The ledger's `original_id` refers to this stable source ID, not a CSV line number.

## Category meanings

Choose the primary intent expressed in the question. A word such as "fee", "grade", or "attendance" alone does not determine the label. For genuinely ambiguous questions, record the competing interpretations for review rather than assuming hidden context.

| Category | Primary intent |
| --- | --- |
| Academic Calendar | Semester timing, sequence, length, and academic calendar structure. |
| Admission / Entry Requirements | Eligibility, qualifications, and requirements for admission. |
| Registration | Registering or enrolling in courses/subjects, registration periods, and general credit-load rules. |
| Add / Drop Subjects | Adding, dropping, or withdrawing from individual subjects. |
| Fees & Payment | General charges, payments, debts, and refund calculations or deductions. |
| Grading | Grade meanings, mark-to-grade conversion, GPA/CGPA calculations, and academic standing. |
| Attendance | Class attendance thresholds, absence, supporting evidence, and attendance monitoring. |
| Examination | Exam participation, timing, conduct, assessment structure, and consequences or procedures for missing an exam. |
| Deferment | Temporarily suspending study, including the procedure, limits, and conditions. |
| Change Programme | Changing study programme and handling relevant previous-programme grades in that context. |
| Visa / Student Pass | Holding, maintaining, renewing, or meeting conditions of a student pass or visa. |
| Scholarship | Scholarship eligibility, applications, coverage, and continuation conditions. |
| Graduation | Academic and administrative requirements for graduation, degree award, and convocation. |
| Credit Transfer | Recognition or transfer of credits, with the external/internal/change-programme context stated where needed. |
| Credit Exemption | Exemption applications, supporting documents, and procedure-specific conditions or charges. |
| Withdrawal | Ending study at the university, withdrawal applications, administrative steps, and re-entry. |
| Disciplinary | Misconduct, disciplinary procedures, sanctions, and related appeals. |
| Hostel | Accommodation, hostel facilities, resident conduct, and hostel entry/exit procedures. |

## Approved boundary rules

| Rule | Decision | Applied records and evidence |
| --- | --- | --- |
| L01 | Questions primarily about student-pass conditions or renewal belong to Visa / Student Pass. Standalone attendance questions belong to Attendance. | 387 and 388: Attendance → Visa / Student Pass, p. 17. 391: the same label change, p. 18. Other mixed attendance/visa questions still need review. |
| L02 | Sitting or missing an examination and the resulting action/status belong to Examination, including an absence-triggered grade outcome. | 334 and 335: Grading → Examination. Keep 429 as Examination and exclude its exact duplicate 336. Evidence: p. 8. |
| L03 | Converting accumulated numerical scores to letter grades belongs to Grading. | 433: Examination → Grading, p. 8. General grade/status meanings remain distinct from the exam-absence scenario in L02. |
| L04 | A question about deductions from a refund calculation belongs to Fees & Payment, even when refund context involves leaving the university. | Keep 265 and 267 as Fees & Payment; exclude their exact duplicates 943 and 945. Evidence: p. 28, clause 1.9. This is a label decision, not a resolution of ambiguous financial-policy wording. |

## Approved text and source corrections

| Rule | Record(s) | Applied change | Evidence |
| --- | --- | --- | --- |
| Q01 | 615 | `What CGPA is required for Student Pass renewal?` → `What GPA is required for Student Pass renewal?` | p. 18 uses GPA 2.0 in the renewal passage. |
| Q02 | 557 | `Does changing programme require approval from the School?` → `Does transferring relevant grades from my previous programme require School approval when changing programme?` | p. 16 attaches School approval to transferring relevant grades from the previous programme. |
| S01 | 424–458, inclusive | Replace `Examination Rules and Regulations` with `Performance Evaluation for Undergraduate Program` in `source_section`. | Section 6, p. 8 supports these assessment/grade questions. |

Record 433 has both a category change and a source-section change, which explains why 43 field edits affect 42 retained records. The ledger contains one row per field edit or excluded duplicate. For exclusions, `retained_id` identifies the kept record and `old_value` preserves the excluded source record as JSON. An empty `new_value` on an exclusion means the row is absent from the derived dataset; it is not missing source data.

## Historical review checklist after version 2

- The listed context corrections for 616/617, 420, 547/548/550, and 858/863/864/866/867 are now applied in version 2. Review other context-dependent questions, including the open cases in the answerability ledger.
- Version 2 explicitly scopes 789/790 to external academic transfer. Question 833 explicitly names the financial definition and must not be treated as an invented claim; answer generation must preserve these scopes.
- Review questions requesting an unspecified reason, procedure, or number, including 511, 564, 725, and 865/866. A valid classification question may still need a clarification or referral when answered.
- Record unresolved handbook differences, including withdrawal timing on pp. 7/11/13 and academic versus financial deferment wording on pp. 6/16/34. Do not silently choose one interpretation.
- Review metadata and label consistency outside the approved records. This batch does not certify every remaining `source_section` or category.
- Complete semantic paraphrase/template groups and review cross-category overlaps. The absence of exact duplicates does not establish independent examples.
- Recount usable records after further review and satisfy the assignment's minimum of 1,000 valid labelled records without padding with duplicates.

See [experiment-plan.md](experiment-plan.md) for the full audit and evaluation plan. Do not train on version 1 as though these remaining reviews were complete.

## Training and evaluation boundaries

Use only `question` as input and `category` as the target. `id`, `source_section`, correction reasons, source pages, and any future group identifiers are audit metadata, not prediction features.

Resolve exact-label conflicts and keep related paraphrases together before a stratified, group-aware train/test split. Fit preprocessing/vectorization choices and model tuning within training folds only. The original IDs must remain traceable through later splits and evaluations.

Question classification and source answerability are separate decisions. The CSV contains no answers. Correcting the category does not establish a correct response, resolve a source conflict, or establish that the handbook is currently applicable.

## Version 1 validation

Independent verification of the saved files against the original passed these checks:

1. The original CSV SHA-256 remains `764f851c9e76bdedbd0f056f7c19637e8074c41820fcd2123afed2ed3c9baaef`.
2. Version 1 has exactly 1,080 records, all four fields populated, the original 18 category names, and no duplicated IDs or questions after trimming and lowercasing.
3. Only IDs 336, 943, and 945 are excluded, with the approved retained IDs 429, 265, and 267 respectively.
4. Exactly six category fields, two question fields, and 35 source-section fields change. Every other retained field equals the original.
5. Replaying the 46 ledger entries against the original reproduces the derived file's records and order exactly.

These checks verify this correction batch. They do not replace the remaining semantic and source review.
