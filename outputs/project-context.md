# University Student Inquiry Chatbot — collected chat context

Current project status is maintained in [the 6 November handoff](../docs/retrieval-recovery-plan.md). The original collected conversation below is historical. The latest request authorizes documentation and private GitHub backup, then waiting for approval before new implementation.

Source: https://chatgpt.com/share/6adf58d6-0a58-83ec-b8f1-db2807c5b5b7

Shared chat title: “pls focuse”. Collected on 26 October 2026.

## Current planning notice

The sections below preserve the earlier shared-chat account and its limitations at collection time, except that platform references were updated at the user's explicit request on 26 October 2026. The user reported that the lecturer accepts any platform and that the handout's tools are examples. The selected platform is Vercel, with a Next.js website and Python backend; the classification assessment view belongs to the same website. All frontend work comes after backend acceptance. The supplied files are now saved in `../references/`, and the assignment and dataset have since been inspected. For current decisions and review results, use [requirements](../docs/requirements.md), [architecture](../docs/architecture.md), and [experiment plan](../docs/experiment-plan.md).

On 26 October 2026, the user reported that the lecturer requires the assessed NLP work and allows additions, and later clarified that the demonstration platform is flexible. Work will be developed in VS Code. The assessed core remains classical NLP classification; its optional bonus demonstration will use the Vercel-hosted website. Three.js, Google/email accounts, chat, settings, feedback, and reference-based answering are product additions under a zero-spend constraint. No external generative model is required in the initial design. Voice remains a later option.

The verified CSV structure is 1,083 rows, 18 categories, populated fields, and consecutive IDs. Three repeated-question pairs have conflicting labels and need review. Dataset provenance remains unverified. The presentation is 10 minutes plus 5 minutes of Q&A. The original phase-weight headings and final rubric differ; the requirements document records the discrepancy. Planning documents were approved; implementation and deployment have not started.

## Purpose and scope

Build a University Student Inquiry Chatbot that answers student questions from the university Student Handbook. Follow CRISP-DM from Business Understanding through Deployment. The planned final product is an online application with text chat, voice input, voice output, and support for follow-up questions.

The user initially asked in Arabic whether the task meant building a website, uploaded two files and an image, and asked “like this?”. The shared page shows attachment placeholders but does not reveal their contents. The user later requested the remaining project plan and asked what files were needed to continue in another account.

## Dataset — reported complete, actual file not verified

- File: `student_inquiries_dataset.csv`.
- 1,083 labelled text/question records across 18 categories.
- Continuous IDs: 1–1083.
- Columns: `id`, `question`, `category`, `source_section`.
- Described as a combined dataset, ready to load into Google Colab.
- A “Download the Final Student Inquiries Dataset” button appears in the chat; the actual dataset has not been retrieved or inspected here.
- The category names, category counts, source sections, individual records, label quality, missing values, and duplicates are not available in the visible conversation.
- Before training, verify the actual CSV, labels, suitability of the questions, and alignment with the handbook. The reported record count alone does not establish dataset quality.

## Remaining work in the recorded plan

Only the dataset was marked done. All work below was marked pending; the conversation contains no training results, completed notebook, working application, or deployment evidence.

### Phase 1 — Business Understanding

Create a Google Colab notebook named `NLP_Project.ipynb` and document:

1. Problem statement.
2. Project context.
3. Stakeholders.
4. Project objectives.
5. Technical success criteria.

No concrete success thresholds were specified in the chat.

### Phase 2 — Data Understanding

Load the CSV with `pd.read_csv()`. Inspect the record count, columns, missing values, duplicate questions, and categories.

Perform exploratory data analysis:

- Class distribution: question counts per category.
- Text length distribution: short versus long questions.
- Raw text inspection: capitalization, punctuation, spelling/noise, unnecessary spaces, and related issues.

### Phase 3 — Data Preparation

Implement and explain lowercase conversion, unnecessary-noise removal, regular expressions with `re`, whitespace normalization, contraction/informal abbreviation handling, tokenization, and a stopword strategy.

Compare stemming and lemmatization, using examples such as `studying`, `studies`, and `studied`, then choose an approach for the final model.

Convert text to numerical features with `TfidfVectorizer()`. Compare unigrams, bigrams, and unigrams plus bigrams.

### Phase 4 — Modeling

- Use a stratified train/test split; 80% training and 20% testing was offered as an example.
- Train Logistic Regression as the baseline.
- Train LinearSVC as the second classifier.
- Compare accuracy, precision, recall, macro F1, and weighted F1.
- Select a champion model based on the comparison.

### Phase 5 — Evaluation and ethics

- Produce a confusion matrix for the champion model.
- Analyze 3–5 misclassified questions. For each, record the question, actual category, predicted category, and likely explanation for the error.
- Discuss dialectal/regional bias, privacy, personally identifiable information protection, and the consequences of incorrect classification.
- Implement at least one safeguard. Confidence thresholding/fallback was proposed: when uncertain, the system should avoid presenting a confident answer. The exact method and threshold were not specified.

### Phase 6 — Deployment and chatbot

Save the champion model as `champion_model.pkl` and also save the TF-IDF vectorizer.

Use `Student_Handbook.pdf` as the answer knowledge source. The classifier identifies the question category; the system then retrieves relevant handbook information and answers the student. The retrieval implementation was not specified.

Planned text flow:

Student question → NLP preprocessing → TF-IDF → classification model → category → relevant handbook information → answer to student.

Planned voice flow:

Student speech → speech-to-text → NLP classifier → handbook retrieval → answer → text-to-speech → spoken response.

Support follow-up questions through conversation context. The example was “When does the semester start?” followed by “How long is it?”, with “it” referring to the semester. The example answer mentioned January, May, and September; this is chat example text and has not been verified against the handbook.

Updated platform decision: build the interface with Next.js and deploy on Vercel. Include text input, chat, displayed answers, conversation controls, and a classification assessment view connected to the Python backend. Voice remains a later option; no speech service has been selected.

Deploy the application on Vercel so students can access the University AI Assistant through its website. No deployed URL exists yet. Follow the current backend-first sequence before implementing the frontend or deploying the full application.

## Report

The plan specifies a 2,000–2,500 word technical report based on CRISP-DM, written after technical work, with these sections:

1. Introduction.
2. Business Understanding.
3. Data Understanding.
4. Data Preparation.
5. Modeling.
6. Evaluation.
7. Deployment.
8. Ethics.
9. Conclusion.

The assignment rubric itself was not visible, so these stated requirements need checking against the lecturer’s actual instructions.

## Presentation

The plan specifies a 10-minute presentation covering the problem, dataset, EDA, preprocessing, models, results, confusion matrix, chatbot, voice feature, deployment, and conclusion.

## Recorded implementation order

Dataset → Colab notebook → Business Understanding → EDA → preprocessing and TF-IDF → model training → evaluation → handbook retrieval → chatbot → voice → conversation context → UI → deployment → report → presentation.

## Files needed to continue

1. Student Handbook PDF — essential source for answers.
2. `student_inquiries_dataset.csv` — essential for training and evaluation.
3. Assignment requirements/rubric — needed to verify lecturer requirements.
4. Current Google Colab `.ipynb` notebook, if one exists; otherwise create it.

The latest recorded next step was to prepare these files, verify the dataset and handbook, then start Phase 1 in Colab. The shared chat’s statement that it remembered the project does not make attachment contents available in this chat; the collected context above is what was actually visible.
