# NLP Experiment and Evaluation Plan

**Current direction — 4 November 2026:** Launch with City University only and a pending university-addition request workflow. Source-passage retrieval and local request endpoints now exist; the LLM conversation layer is pending account setup and acceptance. The user's v4 conversations demonstrate unresolved understanding/context failures despite passing earlier tests. Keep assessed classifiers and their results. Vercel/Cloudflare is a feasibility decision, not a migration already performed. See the [current plan, implementation status and next steps](project-plan.md); older runtime/architecture statements below are historical. The latest approval covers this local foundation and documentation, not public deployment or resuming the paused GitHub push.

**Current runtime — structured v4:** Approved local intent/slot understanding now handles tuition-amount questions, reversed grade wording and passing-requirement clarification with programme follow-ups. All 160 tests passed. The existing broad regression audit remains 78/84; no independent accuracy claim is made. Sources, knowledge and assessed models are unchanged. No push or deployment was performed. See [v4 behavior and limitations](handbook-answering-v4.md). Earlier runtime notices below are historical.

**Current handbook v3 — 30 October 2026:** The approved broad local upgrade is complete: 168 source-linked cards, 167 family mappings, 59-page coverage review, hybrid semantic/character retrieval, programme-aware grades, limited session follow-ups and actionable nonanswers. All 130 tests passed. The 84-case developer audit improved from 57 to 78 expected routes after fixes; the final observed regression sample had zero incorrect affirmative routes and zero citation mismatches. These are development results, not independent accuracy or a guarantee. Six route mismatches remain documented. ML/data/source artifacts are unchanged. This version has not been pushed or deployed; Vercel remains classification-only. Older status paragraphs below are historical. See [handbook v3](handbook-answering-v3.md).

**Retrieval update — 30 October 2026:** Approved local paraphrase improvements and terminal trial are implemented. The same fresh 36-case set produced 22 expected routes with v1 and 30 with v2; six v2 cases abstained. No incorrect affirmative-answer routes or citation mismatches were observed in this limited same-developer evaluation. All 88 tests passed. Source knowledge and ML evidence are unchanged; v1 is preserved. Run `./try-handbook.command` for English questions with page citations. See [retrieval v2](handbook-answering-v2.md). Vercel remains classification-only.

**Handbook answering update — 29 October 2026:** The user approved uploading the hosting changes and starting cited handbook answers. Hosting code was pushed to the private repository in `27b0649`. The local answer backend now has 26 reviewed cards, all 59 extracted source pages, exact quotations and page/source citations, clarification and abstention. All 81 tests passed. New-wording checks matched 20/36 expected routes, with 16 missed topics and no incorrect affirmative-answer routes observed; this is limited development evidence, not release acceptance. The answer endpoint is local only; the protected Vercel deployment remains classification-only. See [handbook answering v1](handbook-answering-v1.md). Frontend, accounts, persistence, quotas and feedback remain unfinished.

**Hosting update — 29 October 2026:** The approved Vercel feasibility experiment is complete: a protected staging API runs the unchanged v3 classifier on Hobby in sin1, using the Large Functions beta. Real POST classification and invalid-input checks passed; all 56 tests passed. This is a classification-only hosting check, not a complete backend or a public release. Handbook answers, accounts, persistence, quotas and feedback remain next. See [hosting evidence](hosting-feasibility-v1.md). Earlier deployment-pending statements below are historical.

**Current experiment update — 29 October 2026:** The approved MiniLM v3 experiment is complete (96 configurations). The >90% target was not reached. Training-selected LinearSVC scored 78.97% accuracy / 78.15% macro F1 on the previously observed 214-row holdout; RBF SVM scored 81.31% / 81.15% but was not selected by training validation. These are exploratory figures, not fresh independent evaluation. Data, groups, references and v1/v2 evidence remain unchanged. The separate local semantic environment and encoder are ready; handbook answering and application/deployment work remain unfinished. See [v3 results](nlp-results-v3.md) and [protocol](nlp-v3-protocol.md). Earlier status statements below are historical.

Updated: 27 October 2026. Status: complete classification-data correction and record review finished in version 3; no model training has been run.

## Frozen holdout completed

The user approved division only. [data/splits/v3](../data/splits/v3/README.md) contains 843 training questions (79.754%, 111 split groups) and 214 final-test questions (20.246%, 46 groups). All 18 categories appear on both sides; every category retains at least two training groups. Independent validation confirmed unchanged rows, complete core-ID coverage, exclusion of auxiliary examples, and zero ID/group/family/exact-question overlap. Seed 42 and metadata-only group stratification were used; per-category ratios and all hashes are saved. This is the frozen holdout for future experiments. Do not generate a fresh split when training begins or after examining model performance. Validation folds and training have not been run. Earlier no-split statements below describe the pre-division state and are superseded here.

## Current version 3 status

Use the [1,057-record core CSV](../data/processed/student_inquiries_core_v3.csv), with all 18 classes. The full collection retains 1,080 questions; 23 composite overviews are excluded from fitting and scored evaluation. Every record has a label/source/answerability disposition and family assignment. [data-review-v3.md](data-review-v3.md) documents the complete review, the 157 core split groups, correction ledger, verification, and source limitations. Join review metadata by stable `id` and use `split_group` for every partition; do not feed audit metadata into the classifier. Earlier findings below are historical unless explicitly carried forward in that report.

Classification-data correction is complete. Model partitioning, experiments, and answer-system work remain separate approved stages. Add / Drop Subjects has only three groups overall: five-fold tuning is not viable with every class represented after a held-out group. Choose a feasible grouped validation design, provisionally two folds only if the actual training partition supports it. Preserve group isolation rather than reverting to row-wise validation. No split has yet been executed.

## Version 2 history

[student_inquiries_v2.csv](../data/processed/student_inquiries_v2.csv) contains 1,080 records and 18 categories. The [version 2 delta ledger](../data/review/corrections_v2.csv) records 59 approved edits across 56 records: 39 category changes, 19 question clarifications, and one section correction. Saved-file verification confirmed the expected changes, exact replay from version 1, unchanged IDs/order, complete fields, unique questions under trimming/lowercasing, and unchanged original/version 1 files.

[Paraphrase review](../data/review/paraphrase_review_v2.csv) contains 12 candidate families/boundaries, not complete final groups. [Answerability review](../data/review/answerability_review_v2.csv) contains 15 open cases. Details and scope are in the [label guide](label-guide.md). Some original findings below are now resolved by version 2; preserve them as historical audit evidence. Complete remaining semantic groups and ambiguous-label/source decisions before any split or training. Current authorization covers the completed second batch and its documentation only.

## Objective and assignment alignment

Develop a classical multiclass student inquiry classifier for Track C. Follow the supplied assignment's CRISP-DM requirements, retain TF-IDF and at least two Scikit-learn algorithms, and produce reproducible evidence for preprocessing, modeling, evaluation, ethics, and presentation. The website and handbook-answering features are additions, with separate acceptance checks.

Read [requirements.md](requirements.md) for requirement ownership and [architecture.md](architecture.md) for integration. All proposed experiment settings below are project choices, not lecturer-prescribed values unless explicitly identified as assignment requirements.

The user reported that the lecturer accepts any platform for the interactive assessment demonstration and that the handout's tools are examples. The chosen platform is Vercel, hosting the Next.js website connected to the Python backend. The assessment view is part of that same website and is built after backend acceptance; there is no separate prototype application.

## Data origin and approval

The user confirmed that they created `student_inquiries_dataset.csv` with another ChatGPT conversation using the supplied Student Handbook, and that the lecturer specifically approved this method. This is user-reported lecturer approval, not independently verified correspondence. The construction-method question is resolved for planning. Record the dataset as handbook-derived, ChatGPT-assisted question data; do not describe it as naturally collected student messages or an imported Kaggle/Hugging Face dataset. Do not invent unavailable generation prompts, model versions, or dates.

Approval of the construction method does not validate individual labels, factual assumptions, test independence, or every possible answer. The original CSV remains unchanged. The first correction batch below was separately approved on 27 October 2026; further corrections require approval before application.

## First correction batch completed

The approved [version 1 dataset](../data/processed/student_inquiries_v1.csv) contains 1,080 records and the original 18 categories. Six category edits, two question edits, and 35 source-section edits affect 42 retained records; duplicate IDs 336, 943, and 945 are excluded while their approved counterparts remain. The [46-entry ledger](../data/review/corrections_v1.csv) preserves each field change or duplicate exclusion, its rationale, and source page. The [label guide](label-guide.md) defines the applied boundaries and lists remaining work.

Independent checks of the saved CSVs confirmed the expected schema, IDs/order, 1,080 distinct questions after trimming and lowercasing, populated fields, no changes outside the approved batch, and exact reconstruction of the derivative from the ledger. The original CSV hash is unchanged. Semantic near-duplicates, remaining ambiguous labels, and source limitations still prevent treating version 1 as fully ready for training.

## Read-only source-file findings

Read-only checks of `references/student_inquiries_dataset.csv` on 26 October 2026 found:

| Check | Observed result |
| --- | --- |
| Records | 1,083 |
| Columns | `id`, `question`, `category`, `source_section` |
| Categories | 18 |
| Class counts | Academic Calendar has 63 records; each other class has 60 |
| IDs | Exactly 1 through 1,083 in file order |
| Blank values | None in the four columns under whitespace-stripped checks |
| Normalized exact-question count | 1,080 unique strings after trimming leading/trailing whitespace and lowercasing |
| Duplicate groups | Three groups of two rows; all have conflicting class labels |
| Question word counts | Minimum 3, median 10, maximum 22, using whitespace splitting |
| Yes/no-style openings | 523 questions begin with is/are/do/does/did/can/could/will/would/should/must/has/have; this is a surface-form count, not a semantic annotation |

The review read all 1,083 questions and compared their topics and factual assumptions with relevant handbook passages. This establishes review coverage, not a claim that every record has a final verified label or answer. The CSV contains no answer column: the audit concerns label fit and source answerability, not validation of generated answers. A complete correction ledger and semantic-group assignment have not been produced. The handbook's present-day applicability has not been established by this document comparison.

| Record IDs | Question | Conflicting labels |
| --- | --- | --- |
| 265, 943 | Are hostel outstanding amounts excluded from the refund calculation? | Fees & Payment; Withdrawal |
| 267, 945 | Are penalties or fines excluded from the refund calculation? | Fees & Payment; Withdrawal |
| 336, 429 | What happens if a student misses a final examination for a reason accepted by the Dean? | Grading; Examination |

The table records the original conflicts. Under the approved first-batch rules, retain 265 and 267 as Fees & Payment and 429 as Examination; exclude 943, 945, and 336 only from the derivative. For further conflicts, review the handbook and label guide, document the decision, and preserve original IDs rather than silently keeping the first label.

The categories are Academic Calendar; Admission / Entry Requirements; Registration; Add / Drop Subjects; Fees & Payment; Grading; Attendance; Examination; Deferment; Change Programme; Visa / Student Pass; Scholarship; Graduation; Credit Transfer; Credit Exemption; Withdrawal; Disciplinary; and Hostel.

### Specific findings and proposed handling

IDs refer to the original CSV. Page references use the supplied handbook's printed page numbers. The following table preserves the original audit findings and proposed handling. Corrections for 391, 615, 557, source-section metadata for 424–458, and the other approved label/duplicate changes are complete in version 1, as recorded above and in the ledger. Other context, answerability, and source-conflict findings remain open.

| IDs | Finding and evidence | Proposed handling |
| --- | --- | --- |
| 391 | Student Pass renewal timing is labelled Attendance. Renewal timing belongs to the Student Pass material on pp. 17–18. | Change the derived label to Visa / Student Pass and check overlap with existing renewal questions. |
| 615 | The question asks for CGPA for renewal; p. 18 uses GPA 2.0. | Replace CGPA with GPA in the derived question, then check for duplication. |
| 616, 617 | These visa-labelled questions ask about low CGPA or unsatisfactory progress without identifying visa renewal. Question 616 can instead imply academic probation on p. 11. | Specify the intended procedure or relabel under the agreed guide. Do not blindly replace CGPA with GPA and create another copy of question 626. |
| 387, 388, 420 | Attendance-labelled questions refer broadly to holding a student pass or monitoring its expiry. | Review against the Visa / Student Pass boundary; add context where the intended attendance aspect is missing. |
| 424–458 | These assessment/grade questions are all tagged `Examination Rules and Regulations`, but much of their supporting material is in p. 8's undergraduate performance evaluation. Conduct rules are on pp. 20–21. | Map each question to its actual page and section rather than inheriting one section for the whole class. Clarify Grading versus Examination for overlapping intents. |
| 557 | The question asks whether changing programme needs School approval. Page 16 specifically attaches approval to transferring relevant grades. | Narrow the question to approval for grade transfer when changing programme. |
| 511 | The handbook gives a maximum of two consecutive and six total deferred semesters (pp. 6, 16), without fully explaining repeat-application timing after the consecutive maximum. | Ask about the documented limits or explicitly refer the unspecified repeat-application procedure for confirmation. |
| 564 | The question asks why international students must reapply for a visa on changing programme; p. 16 states the requirement without its rationale. | Ask what the requirement is, or make the response state that the reason is not supplied. |
| 725 | Page 18 requires the programme's minimum credits but gives no universal numerical graduation credit count. | Retain with a programme-specific clarification/referral or revise to ask about the requirement; never invent a number. |
| 64, 287 | Page 5 refers programme entry requirements to the website/counsellor; p. 33 refers the IEP fee to a separate fee structure. Exact thresholds/amounts are not supplied by those passages. | Treat a general referral as supported and exact values as unavailable from these references. These questions need not be deleted solely because the exact answer is absent. |
| 547, 548, 550 | Questions about transferred grades do not state the change-programme context of p. 16 and may be confused with Credit Transfer. | Add `when changing programme` where needed to preserve the intended class. |
| 858, 863, 864, 866, 867 | Processing fees, qualification documents, or marking systems are asked about without naming credit exemption. Some also occur in other procedures (pp. 35–36). | Add the credit-exemption context rather than automatically treating the labels as wrong. |
| 865, 866 | Page 35 requests a syllabus and marking-system information but does not explicitly state why each is needed. | Ask about required documents, or clearly distinguish a reasonable explanatory inference from an explicit policy statement. |

### Source differences and scope limits

Do not treat every source difference as a bad dataset label, silently choose one passage, or turn inference into a definitive university policy. Retain the passages and scope in the knowledge review record.

| Topic | Source evidence | Handling before answers are published |
| --- | --- | --- |
| Subject withdrawal | p. 7 permits withdrawal after the first week until revision week; W-status passages on pp. 11 and 13 refer to after the fourth week. Relevant examples include 205–207, 215–217, 243, and 342. | Record the unresolved timing difference and seek authoritative clarification; do not merge the two into a single asserted deadline. |
| Deferment timing | pp. 6 and 16 say applications may be submitted only two weeks after registration week; the financial provision on p. 34 discusses requests after commencement and before week 2. Examples: 486–488, 525–526, 540–541. | Preserve the academic and financial contexts and flag the timing ambiguity. |
| Credit transfer and grades | p. 14's external-transfer context excludes transferred-course grades from CGPA; p. 36's financial definition describes transfer with grades after admission. | Qualify 789/790 by scenario. Question 833 explicitly names the financial definition and is supported; do not mark it as fabricated. |
| Academic standing | Undergraduate and postgraduate provisions differ, including registration limits on pp. 11 and 13. | Specify level before applying limits; review unqualified questions such as 347/348. |
| Other sensitive interpretations | Refund tables/conditions on pp. 30–32, general versus academic disciplinary sanctions on pp. 43–46, and the hostel furnishing/sharing sentence on p. 52 require careful scope or wording interpretation. | Review the exact passage before creating an answer template. Do not infer one universal refund, sanction, or shared-bed rule. |

### Paraphrases and evaluation independence

Many rows restate a small number of facts. For example, Change Programme has 60 questions largely derived from the short paragraph on p. 16. Useful paraphrases can remain in training, but closely related variants must not appear on both sides of a validation/test boundary.

Candidate related groups found during review include:

- Academic Calendar: 10/11/16/35 (January semester length).
- Deferment: 490/508/510/531/542 (maximum consecutive semesters).
- Change Programme: 561/562/566/582 (new complete application), and 548/555/574/588 (CGPA inclusion).
- Graduation: 782/783, and 730/739/781.
- Credit Transfer: 798/801, and 806/807.
- Credit Exemption: 870/871/897, and 878/879/899.

These are review candidates, not a completed grouping algorithm or final group labels. Group by shared answer proposition/template with manual checks, including cross-category conflicts; do not automatically place every question from one broad source section in a single group. Resolve or exclude irreducibly ambiguous single-label examples before splitting. Recount records and independent groups separately, and report both. The exact-unique count of 1,080 is not an independent-test-case count.

## Gate 1: provenance and usable data

The assignment asks for at least 1,000 labelled text records curated from open sources such as Kaggle, Hugging Face Datasets, or verified academic repositories. Preserve that wording in the requirements traceability, alongside the user's report that the lecturer specifically approved the handbook-derived, ChatGPT-assisted construction method. The remaining gate is data quality and honest provenance documentation, not another request to confirm approval of the same method.

Before training:

1. Document the source files/version, user-reported generation method and lecturer approval, known labelling/review steps, and generated/paraphrased content. Record missing construction details as unavailable rather than inventing them.
2. Prepare an ID-level correction proposal with original/proposed text and labels, source pages, reason, and decision status. Obtain approval before creating or changing derived data; do not assume this documentation approval authorizes cleaning.
3. Check exact duplicates, conflicting labels, close paraphrases, shared question templates, and source alignment. Keep related question groups together during partitioning when independence would otherwise be compromised.
4. Create a documented label guide for overlapping topics such as grading/examination and fees/withdrawal.
5. Record retained, corrected, excluded, and grouped record IDs. Recount usable labelled records after review. If fewer than 1,000 remain, obtain additional valid records; do not inflate the count with duplicates.
6. Preserve the source CSV unchanged and save derived data plus an audit record separately after approval. Keep a separate source-answerability status: supported, needs context, unsupported detail, or unresolved source difference. A valid classification example may still require clarification or fallback when used in the answer system.

## Gate 2: business understanding and EDA

Document the operational problem, target students/staff, intended routing assistance, limitations, and success criteria. Proposed initial target: macro F1 at least 0.80 on the held-out classification test, subject to confirmation before experimentation. This value is an example in the assignment, not a guaranteed outcome or universal pass requirement.

Measure model inference latency independently from full website latency. Report hardware, sample size, input sizes, warm/cold behavior, and median/p95. Establish a concrete latency target before final evaluation based on a measured baseline; do not confuse the assignment's illustrative 100 ms figure with a verified cloud performance claim.

Produce class distribution, character-count and word-count histograms, representative raw examples, and noise diagnostics covering URLs, HTML, punctuation, capitalization, contractions, abbreviations, slang, and typos. Check whether the curated data is much cleaner than likely real student inputs and discuss the resulting limitation.

Dataset-wide structural checks may happen before splitting. Freeze model/feature decisions using training data only and avoid using held-out examples to develop rules. Final unseen evaluation is distinct from explanatory raw-data inspection.

## Partition and leakage controls

- Use `question` only as input and `category` as the target. Exclude `id` and `source_section` from model features because they can encode provenance or category information unavailable in a real question.
- Use the frozen version 3 partition: 843 training and 214 final-test records, approximately 80/20, with seed 42 and group-aware stratification. Record/group assignments and hashes are saved in `data/splits/v3/`; do not resample to improve reported scores.
- Resolve conflicting exact duplicates before partitioning. For remaining related paraphrases/templates, use a stratified group-aware assignment and verify zero group overlap. If exact class ratios cannot be maintained because of groups, document achieved ratios and the reason.
- Use stratified group-aware validation within the training partition. Version 3 has as few as three groups per category before holdout, so five-fold validation is not the default. Provisionally use two folds if the resulting training groups support all classes; otherwise document a feasible group-held-out design before tuning. Never split a group to increase fold counts.
- Fit TF-IDF vocabulary and IDF values only inside each training fold through a Scikit-learn Pipeline. Never fit a vectorizer on the complete dataset before validation.
- Select preprocessing, hyperparameters, champion model, calibration, and thresholds using training/CV or an internal training-only validation set. Do not use the final test set for these decisions.
- Freeze the selected configurations, then evaluate both models on the same held-out test. If test results motivate changes, disclose the iteration and obtain a fresh independent evaluation set rather than treating the reused test as untouched.

## Preprocessing experiments

Create small reusable functions for regex noise handling, whitespace normalization, case folding, contractions or chat abbreviations, and tokenization. Preserve text that is useful for this domain, including meaningful negation, course codes, and numbers when relevant; justify the final regex choices rather than removing every symbol indiscriminately.

| Comparison | Evidence to retain |
| --- | --- |
| Raw versus normalized text | Before/after examples and tests for meaningful edge cases |
| Word versus subword tokenization choice | A written justification; implement the selected strategy |
| Stemming versus lemmatization | Side-by-side sample outputs and justification for the final pipeline; training-only performance comparison may support the decision |
| Stopwords retained versus selected removal | Explain the effect on questions and preserve negation where needed |
| Unigrams versus unigrams plus bigrams | Cross-validation macro F1 under the same partition and model settings |

Bigrams-only may be explored if useful, but the assignment does not require an exhaustive search of every representation. Do not mistake sample-based normalization comparisons for a requirement to train every possible combination.

## Models and bounded tuning

Train Logistic Regression as the baseline and LinearSVC as the second classical classifier. Use the same partition, feature-search policy, and scoring protocol for a fair comparison.

Proposed initial search, to be recorded exactly before running:

| Setting | Candidate values |
| --- | --- |
| TF-IDF n-gram range | `(1, 1)`, `(1, 2)` |
| Regularization `C` | `0.1`, `1`, `10` |
| Selection metric | Cross-validation macro F1 |
| Validation folds | Provisionally 2 grouped folds, subject to actual post-holdout class/group feasibility; no row-wise fallback |

This starts with six configurations per algorithm, avoiding an unnecessarily large search. Fix and record all other settings. Tune `max_features` or other parameters only when training-only evidence motivates it, recording the reason and added experiment budget. Confirm convergence and sufficient maximum iterations. Use seeds wherever an algorithm has randomness.

Select the champion from training/CV results, using runtime, size, and stability as documented tie-breakers. Final test performance is reported for both frozen models, not used as an additional tuning leaderboard.

## Probabilities and safe fallback

The optional assessment interface asks for confidence probabilities. Logistic Regression can provide model probability estimates; LinearSVC decision scores are not probabilities. If LinearSVC is selected, fit a probability calibration procedure using training-only folds/validation data. Preserve group separation in calibration if grouped examples remain; if the chosen calibration API does not enforce groups automatically, supply valid precomputed splits or use a documented independent calibration partition.

Evaluate and save the actual calibrated pipeline used by chat and the assessment view in the Vercel-hosted website. Calibration may change predictions, so do not display uncalibrated metrics as evidence for a different deployed model. Choose confidence/fallback thresholds without consulting the held-out test. Report accuracy of classification separately from evidence relevance and answer quality. Avoid presenting a percentage as a guarantee that a university policy answer is correct.

## Final evaluation and ethics

For both frozen models, report accuracy, precision, recall, macro F1, weighted F1, per-class support, and appropriate averaging details. Produce a labelled champion confusion matrix and interpret important confusions.

Select 3–5 genuine misclassified held-out instances where available. Show original question, true label, predicted label, and a reasoned error explanation. Do not fabricate mistakes or intentionally degrade a model. If fewer than three errors occur, report all available errors, investigate leakage and dataset simplicity, and document an additional independently labelled challenge set separately from the original test results.

Audit regional/informal phrasing, including Manglish particles, abbreviations, typos, and code-switching where meaningful. Prepare paired standard/informal prompts independently of tuning; compare outcomes and disclose the limited size and representativeness of this check. Do not claim broad fairness from a few examples or infer personal demographic attributes from writing style.

Discuss privacy risks and a concrete mitigation. The assignment asks for a proposed safeguard; the planned implementation will also demonstrate input PII masking and/or validated uncertainty fallback. Evaluate any masking effect on model utility. Do not store original sensitive test examples in public artifacts.

## Reproducibility and saved evidence

Keep dataset hash/version, split/group IDs, label decisions, seeds, dependency versions, exact preprocessing settings, CV results, final test metrics, confusion matrix, real error examples, and ethics findings. Save the complete reusable pipeline and calibration state, category ordering, and model metadata. Save only trusted model artifacts; do not load untrusted pickle/joblib files.

Use the same artifact version for chat and the assessment view in the Vercel-hosted website. A small set of regression checks must compare representative predictions through the shared package and deployed endpoint. Test important behaviors such as preprocessing negation, unseen wording, empty input, out-of-scope questions, and uncertainty fallback rather than implementation details.

## Backend-first answer and application evaluation

Complete these checks through API/command-line requests before implementing any interface. Once a real model artifact exists, perform an approved minimal Vercel hosting feasibility check before the full application build. Verify that the actual saved pipeline can run within the selected no-cost hosting constraints; this check requires no frontend interface.

Prepare a separately reviewed answer-evaluation set with source pages and acceptable responses. Include unseen wording, informal input and typos, ambiguous categories, missing programme context, contradictory source passages, unsupported exact amounts/dates, and out-of-scope questions. Include explicit expected `answer`, `clarification`, or `unsupported` behavior. Develop answer-selection thresholds on development examples, freeze them, and evaluate on independent cases. Report set sizes, response correctness, citation support, clarification/fallback behavior, and unsupported-claim counts separately from classification accuracy/F1. High category accuracy alone does not establish a useful answer system.

Test backend authentication and owner isolation; profile/conversation/message persistence; feedback ownership; atomic user and project quotas; retry accounting; validation errors; and infrastructure failure handling. Verify the response contract in [architecture.md](architecture.md). Measure inference and end-to-end backend latency separately, along with hosting/database consumption. No user-facing page is required to establish these backend behaviors.

The website's initial answers use reviewed references and templates. Neither model training nor a successful text classification score establishes human-like conversational competence. External generative models and voice features are outside the initial experiment requirements.

## Final-phase interfaces

After backend acceptance, build the Next.js interfaces and Three.js landing page for Vercel. Include the classification assessment view in the same website: show raw input, actual processed text, predicted category, and the probability distribution returned by the Python backend. A live custom question must flow through the saved pipeline. This view supplies the optional bonus demonstration under the lecturer's platform clarification reported by the user.

Evaluate Google/email account flows, chat, settings, feedback, the assessment view, reduced-motion/mobile behavior, and complete browser-to-backend journeys. Verify that all consumers use the evaluated model version; do not substitute simulated responses for a live model demonstration. Preserve the backend-first sequence and avoid adding a separate demo application.

## Reporting and completion

Organize the technical report under CRISP-DM, include individual contributions, and keep it within the assignment's 2,000–2,500 word limit and stated exclusions. Prepare slides and a 10-minute presentation plus 5 minutes of Q&A, with every group member speaking. Link each reported claim to a retained experiment or source. Include unsuccessful experiments and limitations when they explain a decision.

The approved complete correction phase and independent saved-file validation are complete in version 3. The next proposal is data exploration, a feasible group-aware partition, and the mandatory NLP experiments. Source limitations have documented per-record handling for the later answering stage. Current execution approval covers data correction and its documentation only; no model result, deployed endpoint, or measured answer quality exists yet.

## References

- [Original assignment](../references/GROUP%20ASSIGNMENT%20-%20NLP.docx), sections 2–7.
- [Supplied dataset](../references/student_inquiries_dataset.csv), read-only structural and content review dated 26 October 2026; original unchanged.
- [Student Handbook](../references/131_CITYU_INTERNATIONAL_STUDENT_HANDBOOK.pdf), version label `v5.10122025`, 59 pages; source for factual alignment. The construction history and lecturer approval come from the user's account.
- [Scikit-learn leakage and pipeline guidance](https://scikit-learn.org/stable/common_pitfalls), consulted during planning.
