# Assignment Requirements and Product Scope

**Current direction — 4 November 2026:** Launch with City University only and a pending university-addition request workflow. Source-passage retrieval and local request endpoints now exist; the LLM conversation layer is pending account setup and acceptance. The user's v4 conversations demonstrate unresolved understanding/context failures despite passing earlier tests. Keep assessed classifiers and their results. Vercel/Cloudflare is a feasibility decision, not a migration already performed. See the [current plan, implementation status and next steps](project-plan.md); older runtime/architecture statements below are historical. The latest approval covers this local foundation and documentation, not public deployment or resuming the paused GitHub push.

**Current runtime — structured v4:** Approved local intent/slot understanding now handles tuition-amount questions, reversed grade wording and passing-requirement clarification with programme follow-ups. All 160 tests passed. The existing broad regression audit remains 78/84; no independent accuracy claim is made. Sources, knowledge and assessed models are unchanged. No push or deployment was performed. See [v4 behavior and limitations](handbook-answering-v4.md). Earlier runtime notices below are historical.

**Current handbook v3 — 30 October 2026:** The approved broad local upgrade is complete: 168 source-linked cards, 167 family mappings, 59-page coverage review, hybrid semantic/character retrieval, programme-aware grades, limited session follow-ups and actionable nonanswers. All 130 tests passed. The 84-case developer audit improved from 57 to 78 expected routes after fixes; the final observed regression sample had zero incorrect affirmative routes and zero citation mismatches. These are development results, not independent accuracy or a guarantee. Six route mismatches remain documented. ML/data/source artifacts are unchanged. This version has not been pushed or deployed; Vercel remains classification-only. Older status paragraphs below are historical. See [handbook v3](handbook-answering-v3.md).

**Retrieval update — 30 October 2026:** Approved local paraphrase improvements and terminal trial are implemented. The same fresh 36-case set produced 22 expected routes with v1 and 30 with v2; six v2 cases abstained. No incorrect affirmative-answer routes or citation mismatches were observed in this limited same-developer evaluation. All 88 tests passed. Source knowledge and ML evidence are unchanged; v1 is preserved. Run `./try-handbook.command` for English questions with page citations. See [retrieval v2](handbook-answering-v2.md). Vercel remains classification-only.

**Handbook answering update — 29 October 2026:** The user approved uploading the hosting changes and starting cited handbook answers. Hosting code was pushed to the private repository in `27b0649`. The local answer backend now has 26 reviewed cards, all 59 extracted source pages, exact quotations and page/source citations, clarification and abstention. All 81 tests passed. New-wording checks matched 20/36 expected routes, with 16 missed topics and no incorrect affirmative-answer routes observed; this is limited development evidence, not release acceptance. The answer endpoint is local only; the protected Vercel deployment remains classification-only. See [handbook answering v1](handbook-answering-v1.md). Frontend, accounts, persistence, quotas and feedback remain unfinished.

**Hosting update — 29 October 2026:** The approved Vercel feasibility experiment is complete: a protected staging API runs the unchanged v3 classifier on Hobby in sin1, using the Large Functions beta. Real POST classification and invalid-input checks passed; all 56 tests passed. This is a classification-only hosting check, not a complete backend or a public release. Handbook answers, accounts, persistence, quotas and feedback remain next. See [hosting evidence](hosting-feasibility-v1.md). Earlier deployment-pending statements below are historical.

**Current experiment update — 29 October 2026:** The approved MiniLM v3 experiment is complete (96 configurations). The >90% target was not reached. Training-selected LinearSVC scored 78.97% accuracy / 78.15% macro F1 on the previously observed 214-row holdout; RBF SVM scored 81.31% / 81.15% but was not selected by training validation. These are exploratory figures, not fresh independent evaluation. Data, groups, references and v1/v2 evidence remain unchanged. The separate local semantic environment and encoder are ready; handbook answering and application/deployment work remain unfinished. See [v3 results](nlp-results-v3.md) and [protocol](nlp-v3-protocol.md). Earlier status statements below are historical.

Status: approved full classification-data correction completed in version 3; model training and application implementation have not started. Updated on 27 October 2026.

Partition update: the separately approved division step is complete. [Frozen split](../data/splits/v3/README.md): 843 training and 214 test questions, all 18 categories on each side, no shared split groups, and independently verified source-row preservation. This supplies partition evidence for C16; training-only preprocessing/tuning controls remain to be implemented. Earlier statements that partitioning is pending are superseded by this update.

Current core input: [student_inquiries_core_v3.csv](../data/processed/student_inquiries_core_v3.csv), 1,057 reviewed questions across 18 categories, exceeding the assignment's 1,000-record minimum. The complete v3 collection retains 1,080 questions with 23 auxiliary composite examples. Every record has a label/source/answerability disposition and family assignment. The [completion report](data-review-v3.md) records validation, limitations, and the 157 core split groups. Original references and earlier derivatives are unchanged. Earlier batch accounts below are historical; classification-data correction is complete, but actual splitting, experiments, and source-based answering are not.

This document translates the supplied BIT4453 Natural Language Processing group assessment into a delivery checklist. The assignment defines the assessed work. The user reported that the lecturer permits additional features and subsequently clarified that any platform is accepted for the interactive demonstration; the tools named in the handout are examples. Apply that user-reported lecturer clarification by using the Next.js website deployed on Vercel for the demonstration. Retain the required NLP methods, deliverables, and demonstration behaviors. Bonus marks depend on the demonstrated work and assessment, not the hosting choice alone.

The user separately confirmed that they created the question dataset with ChatGPT from the supplied Student Handbook and that the lecturer specifically approved this method. Treat this as user-reported approval of the data construction method, while preserving the assessed requirements and documenting generated content honestly. Data quality still requires correction and validation. The user also directed that the backend be completed and checked before any frontend work, including the assessment view in the Vercel-hosted website.

## Sources and decision authority

| Source | Role |
| --- | --- |
| [GROUP ASSIGNMENT - NLP.docx](../references/GROUP%20ASSIGNMENT%20-%20NLP.docx) | Original source for assignment requirements, deliverables, and marking, preserved unchanged. Apply the separately recorded lecturer clarifications reported by the user; section references below use the handout's numbered headings. |
| [Student Handbook](../references/131_CITYU_INTERNATIONAL_STUDENT_HANDBOOK.pdf) | Domain knowledge for the proposed student inquiry assistant; policies must retain their source and applicability. |
| [Student inquiry dataset](../references/student_inquiries_dataset.csv) | User-created, ChatGPT-assisted questions derived from the handbook; lecturer approval of the method is reported by the user. Quality and final usable count remain subject to review. |
| [FOIT contact announcement](../references/FOIT_HOP_contacts.png) and [add/drop announcement](../references/FOIT_add_drop_subject_request.png) | Additional domain references; publication dates and current applicability are not established. |
| [Previous chat context](../outputs/project-context.md) | Historical context; earlier suggestions do not override the assignment or the latest user decisions. |
| User clarifications and approval on 26 October 2026 | Preserve assessed work and additions, record the approved data construction method, accept any demonstration platform as clarified by the lecturer, choose Vercel, and put all frontend work last. Authorization covers documentation updates, including the collected context, not data changes, implementation, or provisioning. |

## Scope categories

1. **Mandatory assessed work:** classical NLP text classification, CRISP-DM documentation, evaluation, ethical analysis, report, runnable Python code, slides, and individual participation.
2. **Optional assessed bonus:** an interactive classification demonstration within the Next.js website deployed on Vercel, following the user-reported lecturer clarification on platform choice. It is worth up to 10 additional marks under the assessment criteria; omission has no base-mark penalty.
3. **User product additions:** a Vercel-hosted website with a Three.js landing page, accounts, chat, settings, feedback, and answers retrieved from the university references. These supplement the assessed classifier.

Selected domain: **Track C — Topic & Content Classification**, using student inquiries. The working implementation choice is Logistic Regression plus LinearSVC, both permitted by the handout. The assignment permits alternative algorithms listed below but does not require all of them.

## Mandatory requirements traceability

All items are planned unless an evidence entry explicitly states otherwise. A requirement is complete only when the runnable work and its supporting report evidence exist.

| ID | Requirement from the assignment | Required evidence | Source |
| --- | --- | --- | --- |
| C01 | Work in a group of 3–4 students on an applied NLP text classification problem. | Confirmed team list, selected track, problem scope. | Sections 1, 2, 5 |
| C02 | Use at least 1,000 labelled text records, curated from open sources such as Kaggle, Hugging Face Datasets, or verified academic repositories. | Dataset source links, acquisition and labelling account, final eligible record count and label schema. | Section 2; Phase 2 |
| C03 | Structure technical execution and the report around CRISP-DM. | Traceable work for Phases 1–5 and a Phase 6 statement describing the optional prototype decision. | Sections 1, 3, 6 |
| C04 | Define the organizational problem and why automated classification is useful compared with manual review. | Business Understanding discussion tied to student inquiries. | Phase 1 |
| C05 | Identify stakeholders, system objectives, and concrete technical success criteria. | Stakeholder list and measurable targets established before final evaluation. | Phase 1 |
| C06 | Describe data sources, total records, and labels. | Dataset overview and provenance record. | Phase 2 |
| C07 | Plot class distribution and assess balance. | Label-count plot and interpretation. | Phase 2 |
| C08 | Analyze both character-count and word-count distributions. | Histograms and interpretation. | Phase 2 |
| C09 | Inspect raw text for noise such as URLs, HTML, symbols, slang, and typos. | Representative real samples and a noise diagnosis. | Phase 2 |
| C10 | Implement a modular Python `re` preprocessing function covering noise stripping, whitespace normalization, and case folding. | Reusable code, before/after examples, and rationale. | Phase 3 |
| C11 | Handle contractions or informal chat abbreviations. | Documented handling rules and examples. | Phase 3 |
| C12 | Tokenize text and justify word-level versus subword tokenization. | Chosen tokenizer, examples, and explanation. | Phase 3 |
| C13 | Apply and compare stemming and lemmatization on sample inputs and justify the final choice. | Side-by-side examples and decision rationale; a whole-dataset performance comparison is an optional extension. | Phase 3 |
| C14 | Explain whether stopwords are retained or removed and why that suits the task. | Explicit stopword policy with examples. | Phase 3 |
| C15 | Use TF-IDF and compare unigrams with bigrams, including an appropriate configuration such as `(1, 2)`. | Vectorizer settings and comparison results. Bigram-only experiments are optional. | Phase 3 |
| C16 | Make a stratified train/test split and prevent data leakage. | Saved split identifiers, training-only fitting and tuning, duplicate/overlap checks. The handout explicitly specifies an 80/20 stratified split; the frozen grouped partition approximates this ratio while isolating related questions. | Phase 4 |
| C17 | Train and optimize at least two distinct classical classifiers using Scikit-Learn. Baseline choices are Multinomial Naive Bayes or Logistic Regression; comparison choices are LinearSVC, Random Forest, or Gradient Boosting. | Runnable training for the chosen Logistic Regression and LinearSVC models. | Phase 4 |
| C18 | Demonstrate basic hyperparameter tuning. | Documented search settings and validation results for relevant parameters such as regularization, n-gram range, or `max_features`. | Phase 4 |
| C19 | Evaluate both models on unseen test data with Accuracy, Precision, Recall, and F1; report Macro and Weighted measures. | Side-by-side test metrics with averaging definitions and class support. | Phase 5 |
| C20 | Generate and interpret a confusion matrix for the champion model. | Figure and discussion of the main confusions. | Phase 5 |
| C21 | Analyze 3–5 real misclassified test instances and their likely root causes. | Actual text, true label, predicted label, and linguistic explanation. Never invent failures to meet the requested count; report and clarify if fewer occur. | Phase 5 |
| C22 | Audit dialectal bias and local code-switching, including Malaysian English/Manglish examples such as “ya” and “lah”. | Documented evaluation cases, results, and limitations; avoid general fairness claims from a small sample. | Phase 5 |
| C23 | Discuss privacy risks and propose one actionable technical mitigation, such as PII masking or confidence thresholding. | Specific risk-to-mitigation explanation. The project additionally plans to implement the chosen safeguard; the handout uses “propose”. | Phase 5 |

The example targets of Macro F1 ≥ 0.80 and inference latency < 100 ms are **illustrative benchmarks in Phase 1**, not fixed lecturer-mandated thresholds. Final project targets must be stated and justified; achieved results must be reported honestly even if they miss those targets.

For C02 and C06, document the handbook file/version, ChatGPT-assisted generation and user labelling/review process to the extent known, and the user's report of specific lecturer approval. Do not invent a generation prompt, date, model version, or public dataset URL. The approval resolves the sourcing-method question for planning; it does not certify individual records or waive the minimum final usable record count.

## Optional assessed demonstration on Vercel

Platform selection follows the user's report that the lecturer accepts any platform and that the handout's named tools are examples. Vercel is the deployment target; Next.js provides the interface and the Python backend runs the actual NLP pipeline. There is one website, with a classification assessment view alongside its product features.

| ID | Requirement when pursuing the bonus | Acceptance evidence |
| --- | --- | --- |
| B01 | Deliver an interactive classification demonstration on Vercel, applying the user-reported lecturer clarification to Phase 6's platform examples. | A working Next.js assessment view connected to the actual Python NLP backend, accessible through the Vercel deployment. |
| B02 | Accept arbitrary custom text in real time, run the actual preprocessing pipeline, and show the predicted category and confidence probabilities. | Live demonstration using new evaluator inputs; valid probability outputs rather than relabelled raw SVM margins. |
| B03 | For the highest rubric band, demonstrate polished operation, visible real-time preprocessing, and prediction probability distributions. | Live walkthrough and reproducible setup instructions. |

Plan: implement the classification demonstration within the same Next.js website deployed on Vercel. It calls the backend's evaluated model and displays the actual processed text, category, and probability distribution. Build it during the final frontend phase, after backend acceptance checks. No separate prototype application is planned. Google Colab is supported by the assignment, but a GitHub repository containing runnable Python code is also an accepted submission path. Local work in VS Code is compatible with that path.

## User-requested product additions

These are product requirements, not substitute evidence for C01–C23 or guaranteed bonus marks. Detailed component boundaries belong in [architecture.md](architecture.md).

| ID | Addition | Planned behavior and constraint |
| --- | --- | --- |
| P01 | Vercel-hosted website | Publicly usable deployment using free allowances; no claim of unlimited availability or capacity. Use a supplied hosting subdomain unless the user later approves a domain purchase. |
| P02 | Next.js and Three.js landing page | Introduction, useful examples, a lightweight Three.js scene, and a start-chat action. Provide a usable reduced-motion and low-capability experience. |
| P03 | Google and email accounts | Sign in with Google or create an email/password account, with the appropriate verification and recovery flow. Provider setup is a later approved implementation step. |
| P04 | Authenticated chat | Questions, reference-based answers, source attribution, a new-chat action, and private conversation history. |
| P05 | Settings | Profile name, email, Google avatar or default avatar, display preference, message usage, remaining allowance, and reset time. “Image” is currently interpreted as the profile picture. |
| P06 | Usage controls | Enforce per-user and project-wide limits on the server; the earlier 20 messages/day was an example, not an approved quota. Choose limits from measured resource use. |
| P07 | Feedback | Useful/not-useful response feedback, optional comment, and issue reporting. Feedback does not automatically enter the training dataset. |
| P08 | Handbook answers | Retrieve from approved handbook/announcement content, cite the relevant source, and ask for clarification or abstain when evidence is insufficient. Classification quality and answer quality must be evaluated separately. |
| P09 | No required paid AI API | Train and use the project's own classical models. A paid or free-quota external generative model is not required and is outside the initial implementation baseline. |
| P10 | Later enhancements | Voice input/output and more advanced follow-up conversation remain later options from the historical plan, subject to scope, resource, and approval review. |

Free hosting, authentication, storage, and compute are separate resources with separate limits. Staying within the selected no-cost plans is a design constraint, not a guarantee that any number of users can be served forever. Training is planned locally; the deployed application loads a prepared model instead of retraining for each request.

## Deliverables and presentation

| ID | Deliverable | Exact conditions from the handout |
| --- | --- | --- |
| D01 | Technical case-study report, PDF | 2,000–2,500 words, directly structured under CRISP-DM headings, including an individual contribution table. Code, tables, figures, and references are excluded from the word count. |
| D02 | Runnable Python code | GitHub repository or clean Google Colab notebook; preprocessing, training, evaluation plots, and optional UI code. The submission format also accepts `.ipynb`/`.py`. |
| D03 | Presentation slides | PDF/PPTX, uploaded to LMS before the physical presentation. An 8–10 slide structure is suggested, not specified as a strict count. |
| D04 | Live in-class presentation | Scheduled class session in Week 7; 15 minutes total consisting of 10 minutes presenting and 5 minutes Q&A. All members must be present, speak, and handle their technical sections. |
| D05 | Team ownership and contributions | 3–4 members; each owns a primary CRISP-DM stage and contributes to the report and presentation. For a three-person team, distribute the fourth role's ethics/deployment/presentation responsibilities among all three. |

The exact calendar submission and presentation dates are not established by “Week 7”; obtain them from the lecturer or LMS rather than inventing a date.

## Marking discrepancy in the source

The handout's phase headings state 10% for Phase 1 and 10% for Phase 2 separately, followed by 25% each for Phases 3, 4, and 5. However, the final marking rubric combines Phases 1 and 2 into **10 marks total** and assigns **15 marks to the live presentation**, for a 100-mark core total. The assessment counts for 40% of the course, with up to 10 bonus marks for the optional prototype.

Preserve both statements and flag the weighting discrepancy for clarification. Use the final rubric as a provisional planning reference only; do not silently rewrite the handout or infer permission to omit any requirement.

## Decisions needed before implementation

- Retain the user's account of handbook-based, ChatGPT-assisted data creation and specific lecturer approval; document any unavailable generation details as unknown rather than reopening the resolved approval question.
- Use the completed version 3 review and 1,057-record core input; obtain approval for the actual group-aware partition and NLP experiments, respecting the small per-category group counts.
- Confirm team members, roles, and exact LMS deadlines.
- Resolve the handout's marking discrepancy when necessary for submission planning.
- Verify deployment feasibility and the assessment view within the single Vercel-hosted website; the platform choice is settled and neither the backend nor the website has been built.
- Establish measurable success targets, actual usage quotas, and hosting/provider limits during implementation planning.

The read-only review on 26 October 2026 covered all 1,083 questions and relevant handbook passages. Structural checks found 18 categories, four populated columns, and consecutive IDs 1–1083. Academic Calendar has 63 rows; each other category has 60. Normalizing questions with `strip().lower()` gives 1,080 unique questions. Three repeated-question pairs have conflicting labels: IDs 265/943 and 267/945 are Fees & Payment versus Withdrawal; IDs 336/429 are Grading versus Examination.

Additional findings include a visa-renewal question labelled Attendance (391), CGPA where the source says GPA (615), inaccurate section metadata for assessment questions, context-dependent questions, substantial paraphrase repetition, and differences within the handbook. The CSV contains no answers, so this review concerns question/category alignment and source answerability; it does not validate a completed answer system. Detailed evidence is in [experiment-plan.md](experiment-plan.md).

On 27 October 2026, the user-approved first correction batch produced [student_inquiries_v1.csv](../data/processed/student_inquiries_v1.csv): 1,080 records, 18 categories, 43 field edits across 42 retained records, and 3 duplicate exclusions. The original CSV is unchanged. The [label guide](label-guide.md) and [correction ledger](../data/review/corrections_v1.csv) record the decisions. Semantic grouping and the remaining context/source questions are still open; this batch does not complete the data-suitability gate.

## Completion order

1. Review and approve the derived-data corrections, label guide, source mappings, and paraphrase groups.
2. Implement the mandatory NLP preparation, two-model experiments, tuning, evaluation, and ethics evidence.
3. Check hosting feasibility using a real saved model and a minimal backend request before committing to the full application build. A hosted check requires deployment approval.
4. Build reviewed source-based answering and a modular Python backend for authentication checks, private conversations, settings, quotas, and feedback.
5. Verify the backend through API/command-line checks, including answer quality, account isolation, persistence, quotas, and failure handling.
6. Build all interfaces last in the same Next.js website for Vercel: the classification assessment view, account/chat/settings/feedback pages, and Three.js landing page. Test the completed user flows and the live assessment demonstration.
7. Finalize the report, slides, and release review from actual evidence. Collect documentation throughout the earlier stages.

Product additions must not displace the assignment work. This order is an approved plan, not permission to execute implementation or deployment.
