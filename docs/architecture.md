# University Inquiry Assistant Architecture

**Current status and approval boundary — 6 November 2026:** See [retrieval recovery plan](retrieval-recovery-plan.md) for the authoritative handoff. Candidate v2 failed its live smoke review (three unavailable responses; the fourth contained an unsupported interpretation despite reviewer approval). It is not accepted. The user authorized documentation and a private GitHub backup only at this step. Hybrid keyword/semantic retrieval, reranking, usually one generation call, source excerpts, structured numerical handling and quota-aware pacing are **proposed, not implemented**, and must wait for explicit approval. Earlier status notices below are historical where superseded.


**Latest approved candidate — 6 November 2026:** The 30-conversation / 50-turn baseline capture and assistant source review are complete (9 pass, 11 partial, 10 fail at conversation level; not independent accuracy). The user then approved a separate local conversation candidate: source sections and reviewed grade tables, LLM interpretation, bounded retrieval/re-search, generation and claim review. See `docs/conversation-candidate-v2.md` (or `conversation-candidate-v2.md` from this directory). Live candidate acceptance remains pending; do not claim the failures are fixed from offline tests. The old `try-rag.command` remains baseline v4; use `try-rag-v2.command` for the candidate. No new push, deployment or paid activation was performed.


**Current direction — 4 November 2026:** Launch with City University only and a pending university-addition request workflow. Source-passage retrieval and local request endpoints now exist; the LLM conversation layer is pending account setup and acceptance. The user's v4 conversations demonstrate unresolved understanding/context failures despite passing earlier tests. Keep assessed classifiers and their results. Vercel/Cloudflare is a feasibility decision, not a migration already performed. See the [current plan, implementation status and next steps](project-plan.md); older runtime/architecture statements below are historical. The latest approval covers this local foundation and documentation, not public deployment or resuming the paused GitHub push.

**Current runtime — structured v4:** Approved local intent/slot understanding now handles tuition-amount questions, reversed grade wording and passing-requirement clarification with programme follow-ups. All 160 tests passed. The existing broad regression audit remains 78/84; no independent accuracy claim is made. Sources, knowledge and assessed models are unchanged. No push or deployment was performed. See [v4 behavior and limitations](handbook-answering-v4.md). Earlier runtime notices below are historical.

**Current handbook v3 — 30 October 2026:** The approved broad local upgrade is complete: 168 source-linked cards, 167 family mappings, 59-page coverage review, hybrid semantic/character retrieval, programme-aware grades, limited session follow-ups and actionable nonanswers. All 130 tests passed. The 84-case developer audit improved from 57 to 78 expected routes after fixes; the final observed regression sample had zero incorrect affirmative routes and zero citation mismatches. These are development results, not independent accuracy or a guarantee. Six route mismatches remain documented. ML/data/source artifacts are unchanged. This version has not been pushed or deployed; Vercel remains classification-only. Older status paragraphs below are historical. See [handbook v3](handbook-answering-v3.md).

**Retrieval update — 30 October 2026:** Approved local paraphrase improvements and terminal trial are implemented. The same fresh 36-case set produced 22 expected routes with v1 and 30 with v2; six v2 cases abstained. No incorrect affirmative-answer routes or citation mismatches were observed in this limited same-developer evaluation. All 88 tests passed. Source knowledge and ML evidence are unchanged; v1 is preserved. Run `./try-handbook.command` for English questions with page citations. See [retrieval v2](handbook-answering-v2.md). Vercel remains classification-only.

**Handbook answering update — 29 October 2026:** The user approved uploading the hosting changes and starting cited handbook answers. Hosting code was pushed to the private repository in `27b0649`. The local answer backend now has 26 reviewed cards, all 59 extracted source pages, exact quotations and page/source citations, clarification and abstention. All 81 tests passed. New-wording checks matched 20/36 expected routes, with 16 missed topics and no incorrect affirmative-answer routes observed; this is limited development evidence, not release acceptance. The answer endpoint is local only; the protected Vercel deployment remains classification-only. See [handbook answering v1](handbook-answering-v1.md). Frontend, accounts, persistence, quotas and feedback remain unfinished.

**Hosting update — 29 October 2026:** The approved Vercel feasibility experiment is complete: a protected staging API runs the unchanged v3 classifier on Hobby in sin1, using the Large Functions beta. Real POST classification and invalid-input checks passed; all 56 tests passed. This is a classification-only hosting check, not a complete backend or a public release. Handbook answers, accounts, persistence, quotas and feedback remain next. See [hosting evidence](hosting-feasibility-v1.md). Earlier deployment-pending statements below are historical.

**Current experiment update — 29 October 2026:** The approved MiniLM v3 experiment is complete (96 configurations). The >90% target was not reached. Training-selected LinearSVC scored 78.97% accuracy / 78.15% macro F1 on the previously observed 214-row holdout; RBF SVM scored 81.31% / 81.15% but was not selected by training validation. These are exploratory figures, not fresh independent evaluation. Data, groups, references and v1/v2 evidence remain unchanged. The separate local semantic environment and encoder are ready; handbook answering and application/deployment work remain unfinished. See [v3 results](nlp-results-v3.md) and [protocol](nlp-v3-protocol.md). Earlier status statements below are historical.

Status: backend-first architecture remains a plan. Full classification-data correction is complete in version 3; model training and application implementation have not started. Updated: 27 October 2026.

Data partition update: the [frozen version 3 split](../data/splits/v3/README.md) is complete with 843 training and 214 test questions. All 18 categories are represented on both sides and group isolation passed independent checks. Future ML code must consume this saved split. This step did not create or run a model, backend, or frontend; earlier partition-pending statements below are historical.

Current experiment data is [student_inquiries_core_v3.csv](../data/processed/student_inquiries_core_v3.csv): 1,057 reviewed questions and 18 categories. The full collection contains 1,080 questions; 23 composite examples are auxiliary and excluded from fitting and scored evaluation. Complete source mappings, answerability handling, and 157 core split groups are available in the [version 3 report](data-review-v3.md). Classification correction is complete; actual partitioning and training are the next separately approved stage. Current-policy applicability and answer release remain separate checks. References below to earlier batches retain their history.

## Purpose and governing decisions

Build the assessed NLP text classification system in VS Code, then add a public university inquiry application. The assignment remains the authority for academic requirements. On 26 October 2026, the user reported that the lecturer requires the assignment to be followed as written and permits additional features. The user separately confirmed that they created the CSV with ChatGPT from the Student Handbook and that the lecturer specifically approved this method. Record that approval as user-reported; preserve the required methods, deliverables, and final usable data count.

The user further clarified that the lecturer accepts any platform for the interactive assessment demonstration and that the named tools in the handout are examples. Vercel is the chosen deployment platform. Build one Next.js website with the product pages and a classification assessment view, connected to the Python backend. No separate prototype application is planned. Record the platform clarification as user-reported lecturer guidance rather than rewriting the original handout.

The backend comes first, and every interface comes last, including the assessment view in the website deployed on Vercel. First establish the data, model, reference-based answering, application API, and backend acceptance evidence. Account screens, chat screens, settings, feedback controls, and the Three.js landing page must wait until that backend work is ready. Current planning documents supersede the earlier sequence in the historical chat context.

Read [requirements.md](requirements.md) for the assignment mapping and [experiment-plan.md](experiment-plan.md) for training and evaluation. Communicate with the user in Arabic and keep Markdown documentation in English. Implementation, service setup, and deployment require the next explicit approval under [AGENTS.md](../AGENTS.md).

## Architecture decisions

| Area | Planned decision | Reason |
| --- | --- | --- |
| Development | One repository opened in VS Code | Keep source, experiments, references, and deliverables together |
| Assessed model | Python, Scikit-learn, TF-IDF, Logistic Regression and LinearSVC | Preserve the assignment's classical NLP requirements |
| Reusable inference | One saved, versioned preprocessing/vectorizer/classifier pipeline | Evaluation, chat, and the website's assessment view must use equivalent processing |
| Application backend | One modular Python backend importing the shared NLP package | Keep classification, retrieval, authentication checks, authorization, quotas, and persistence behind one application API |
| Assessment demonstration | A classification view within the Next.js website deployed on Vercel, built in the final frontend phase | Follow the lecturer's platform flexibility reported by the user while retaining custom input, visible preprocessing, category, and probabilities |
| Public website | Next.js with TypeScript | Support landing, authentication, chat, settings, and feedback pages |
| Landing animation | Three.js, integrated through React Three Fiber | Keep the requested 3D introduction isolated from chat and model execution |
| Hosting target | Vercel Hobby for the website and lightweight inference | User requested Vercel and zero spending; deployment suitability must be tested |
| Authentication | Firebase Authentication on the no-cost Spark plan | Planned Google and email/password sign-in without requiring a purchased website domain |
| Application data | Firestore on Spark | Store user settings, conversations, messages, usage counters, and feedback |
| Answering | Source-passage RAG with bounded conversation context and an LLM for interpretation and grounded response wording | Planned replacement conversation path; local retrieval exists, live LLM quality is unverified |
| Generative language model | Planned product addition; Groq Free is the initial account-dependent experiment | Preserve assessed classical models; validate grounding, limits and cost before adopting |
| Profile images | Google profile image or a bundled/default avatar | Avoid requiring a billed file-upload service in the first version |

These are design decisions, not evidence of a functioning deployment. No accounts, cloud resources, or application code have been created. The approved first data correction batch is available in [student_inquiries_v1.csv](../data/processed/student_inquiries_v1.csv), with its scope and remaining review recorded in [label-guide.md](label-guide.md).

## Component boundaries

```mermaid
flowchart TD
    CSV[Immutable labelled questions] --> CHECK[Validation and label review]
    CHECK --> SPLIT[Fixed training and test partition]
    SPLIT --> TRAIN[Training-only pipeline search]
    TRAIN --> MODEL[Versioned trained pipeline]
    MODEL --> EVAL[Final held-out evaluation]
    MODEL --> API[Modular Python application backend]

    SOURCES[Handbook and supplied announcements] --> KB[Reviewed passages with source metadata]
    KB --> API

    USER[Student or evaluator] --> WEB[Next.js website and assessment view on Vercel]
    WEB --> AUTH[Firebase Authentication]
    WEB --> API
    API --> VERIFY[Token verification and owner checks]
    API --> QUOTA[Atomic user and project quotas]
    API --> DB[Firestore]
    API --> WEB
```

The website owns presentation, the assessment view, and the authentication-provider sign-in interaction. One Python application backend owns trusted token verification, authorization, quotas, inference, reference retrieval, answer selection, profiles, conversations, and feedback persistence. The ML package owns reusable preprocessing, training, evaluation, and saved-model prediction, and is imported by the backend. Both chat and the assessment view call that backend. Classification and retrieval are internal backend calls, not a second public inference service. Avoid duplicating these responsibilities in Next.js server routes. The browser must not receive server credentials or decide its own quota.

Backend integration is tested through API requests and command-line clients before UI work. Hosting configuration may evolve after the feasibility check; it must preserve these ownership boundaries and the same evaluated model.

## Proposed repository structure

References, documentation, the first corrected CSV and its ledger, and supporting data-correction scripts currently exist. The tree below describes the intended full implementation layout; the ML, backend, and frontend packages have not been created.

```text
University Student Assistant/
  AGENTS.md
  README.md
  references/                     # Original supplied files, unchanged
  docs/
    requirements.md
    architecture.md
    experiment-plan.md
    label-guide.md                # First-batch rules and remaining review
  configs/
    experiments.yaml              # Model search and reproducibility settings
  data/
    review/                       # Approved correction ledger
    processed/                    # Reviewed derived dataset
    splits/                       # Persisted record/group assignments
    knowledge/                    # Reviewed passages and source metadata
  ml/
    pyproject.toml
    src/university_nlp/
      data.py
      preprocessing.py
      training.py
      evaluation.py
      prediction.py
    notebooks/                    # EDA and explanations using shared functions
    tests/
  backend/
    pyproject.toml
    src/university_api/
      app.py                      # Application entry point and routes
      schemas.py                  # Request/response contracts
      auth.py                     # Token verification and ownership checks
      quotas.py                   # User/project reservations and retry handling
      answering.py                # Retrieval, evidence checks, response selection
      conversations.py
      profiles.py
      feedback.py
      storage.py                  # Firestore access boundary
    tests/                        # API, access, quota, and answer checks before UI
  web/
    src/app/                      # Pages; final UI phase
    src/components/               # Landing, chat, settings, feedback, assessment UI
    src/lib/                      # Sign-in integration and typed backend client
    public/                       # Small local visual assets/default avatars
    tests/
  artifacts/                      # Versioned pipeline and retrieval index
  outputs/
    project-context.md            # Historical shared-chat summary
    figures/
    metrics/
    reports/
```

Deployment configuration is deliberately deferred until a small Python backend packaging check succeeds with a real saved model on the selected free hosting setup. This check does not require building Next.js or any other UI. Run it early, after an actual model artifact is available and before committing to the full product backend; obtain approval before deploying the check. Later verify frontend/backend routing when the frontend is introduced. Do not assume that this directory tree alone establishes deployability. Keep model artifacts, build size, memory, cold start, and response latency within verified platform limits. If Vercel packaging is unsuitable, present a revised zero-cost plan before changing providers, algorithms, or architecture. Do not replace the evaluated Scikit-learn model with unrelated hardcoded predictions.

## User journeys and pages

These are final-phase interface requirements. Backend endpoints and their contracts are implemented and checked first.

| Route | User-visible behavior |
| --- | --- |
| `/` | Introduction, lightweight Three.js scene, capability explanation, example questions, and Start Chat button |
| `/login` | Google sign-in or email/password sign-in; return to the intended chat after successful login |
| `/signup` | Account creation and email verification flow |
| `/reset-password` | Password reset request and recovery flow |
| `/chat` | New conversation, recent conversations, messages, sources, clarification states, and feedback controls |
| `/settings` | Name, email, profile image/default avatar, theme, usage count, remaining allowance, reset time, and sign-out |
| Feedback dialog | Helpful/unhelpful rating and optional comment, plus a general problem-report option |
| Assessment view within the website | Custom text input, actual processed text, predicted category, and calibrated/model probability distribution from the evaluated backend pipeline |

Start Chat sends an authenticated user directly to chat and an unauthenticated user through login. Each user sees only their own conversations. Three.js loads only on the landing page, has a static fallback, respects reduced-motion preferences, and does not prevent navigation on devices without suitable graphics support.

The assessment view belongs to the same Vercel-hosted website and uses the backend's authentication and quota controls. Its additional classifier outputs must reflect actual pipeline execution, not simulated preprocessing or fabricated probabilities. Provide access for the live evaluation without exposing other users' data.

The user described settings as including a limit and an image. The planning interpretation is message allowance plus profile image. Custom image uploads are not yet selected. The specific site name, visual direction, interface language, and detailed 3D composition remain open design choices. The first classifier is evaluated on the supplied English data; do not advertise Arabic or unrestricted multilingual understanding without separate evidence.

## Question and answer processing

1. Verify the session on the server and derive the user identity from trusted authentication state.
2. Validate the input length and format; reject empty input. Apply the selected privacy safeguard before logging or persistence.
3. Atomically reserve an allowed request against both the user's allowance and the application's budget. Use a request identifier to avoid double counting retries.
4. Load the saved pipeline and classify the question. Do not train or extract the full PDF during a chat request.
5. Retrieve relevant passages using a separate handbook index. Category can guide ranking, but an uncertain category must not force an unrelated answer.
6. Check evidence relevance. Return a concise source-supported answer, request clarification, or state that the references do not contain a reliable answer.
7. Return source filename, page/section or announcement identifier, category, and appropriate uncertainty information. Classification probability is not the probability that an answer is correct; retrieval similarity is not a calibrated probability.
8. Save authorized conversation data and finalize the usage reservation. Infrastructure failures must not silently consume repeated user allowances.

The CSV's `question` is the model input and `category` is its target. Its `id` and `source_section` are audit metadata, not predictive features. The CSV contains no answer column: it cannot by itself supply answers to users.

Knowledge passages retain `source_id`, filename, page/section, exact supporting text, reviewed display text, applicable audience, and version/date where known. Keep financial, academic, visa, and faculty-specific rules in their proper scope. Preserve differences between the general handbook and the FOIT announcements; do not silently treat the announcement as overriding the handbook. Do not invent the destination of an undecoded QR code.

The data audit identified source conflicts, scope differences, and questions for which the handbook lacks an exact answer. Maintain an explicit review/conflict status in the knowledge records. For example, do not choose one withdrawal deadline from pages 7 and 11 without resolving their difference, or invent a universal graduation credit count from page 18. Clarify the applicable programme or procedure when this resolves the question; otherwise explain the source limitation and provide an appropriate verified referral. See the audit in [experiment-plan.md](experiment-plan.md).

Follow-up support is a later addition using explicit session topic and relevant previous turns. Ambiguous references should trigger clarification. Do not promise open-ended human-level dialogue from TF-IDF classifiers and templates.

## Backend response contract

Define and test the contract before building consumers. A successful chat request returns a request identifier, a response `status`, display text, any predicted category, supporting source references, and the relevant model/knowledge versions. Classification probability, when supplied, is named as such and never presented as answer correctness.

| Status | Meaning | Required behavior |
| --- | --- | --- |
| `answer` | Reviewed evidence supports the response in the stated scope | Include source filename/identifier and page or section; do not invent missing details |
| `clarification` | More context is needed to select a supported response | Ask a specific question, such as programme or procedure; do not present a guessed policy as settled |
| `unsupported` | Evidence is missing, unresolved, or outside the reviewed scope | Explain the limitation and provide a verified referral when available; cite conflicting passages if relevant |

Invalid input, unauthenticated requests, forbidden access, exhausted quotas, and infrastructure failures use explicit API error responses rather than masquerading as an `unsupported` knowledge answer. The final endpoint paths and schema are implementation decisions; the behavioral contract is the planning baseline.

## Application data and access

| Collection | Main purpose | Access rule |
| --- | --- | --- |
| `profiles` | Display preferences and avatar choice | User accesses their own profile; authentication provider owns credential fields |
| `conversations` | Owner and conversation metadata | Owner only |
| `messages` | Questions, responses, and source references | Conversation owner only |
| `feedback` | Rating/comment tied to an answer or general issue | User submits their own feedback; authorized project reviewers access it |
| `usage` | Reserved/completed requests for each quota window | Server writes; user reads their own displayed allowance |
| `app_usage` | Global usage counters and configured ceiling | Server/admin only |

Enforce authorization in every application endpoint and Firestore access rules as applicable. A service SDK may bypass database rules, so the server must still check ownership. Run inference and retrieval behind the same authenticated and quota-controlled request path; do not expose an unprotected inference bypass. Keep server secrets out of frontend bundles and version control.

Use minimized operational logs. Do not log passwords, auth tokens, or unmasked sensitive input. Define retention before launch and apply it to stored conversations and feedback. Feedback must not automatically become training data; later reuse requires a documented review and consent policy.

## Zero-spend policy and usage limits

The user's requirement is zero spending. Use no-cost plans and a free hosting address; do not enable paid upgrades, billing-backed storage, paid model APIs, automatic top-ups, or a purchased domain without a separate explicit change to this requirement.

Free plans have capacity limits and may stop accepting requests when limits are exhausted. They do not establish an uptime guarantee or unlimited use. An application quota limits application demand, but cannot guarantee that all hosting or database traffic stays below a provider's limits; monitor actual provider usage before a public launch.

The previously mentioned 20 messages per day was an illustration, not an agreed value. Decide the allowance after measuring an end-to-end request's CPU time, transfer, database reads/writes, and expected number of users. Use both a per-user limit and a global limit. Keep their counters server-controlled and shared across instances. Define the quota window/reset time explicitly and show it in settings.

A trained model has no per-question external API fee when run within our own application, but its compute, hosting, and data storage consume resources. Measure those resources. Natural language generation from an external model is not required for the initial design.

## Validation and release gates

| Gate | Evidence required |
| --- | --- |
| Data suitability | Documented user-reported source method/approval, corrected derived data, label rules, paraphrase groups, final count, and source alignment |
| Academic core | Reproducible experiments and complete assignment evidence from `experiment-plan.md` |
| Hosting feasibility | Small real inference request deployed within the selected free plan, measured package size and latency |
| Backend contract and access | API tests for valid/invalid authentication, account isolation, profile/conversation/feedback persistence, errors, and the documented response statuses |
| Quotas and failures | User/project quotas survive concurrency and retries; bypass is blocked; failed operations have defined accounting behavior |
| Answer quality | Independent questions, informal wording, ambiguity, source conflicts, and unsupported cases receive supported answers or appropriate clarification/fallback |
| Frontend entry | Academic core, hosting feasibility, backend contract/access, quota/failure, and answer-quality evidence are available before any UI work |
| Assessment demonstration | In the final frontend phase, the Vercel-hosted website accepts live custom text and shows actual preprocessing, category, and probability distribution through the backend |
| User flows | After UI implementation, Google and email sign-up/sign-in, verification/reset, chat, settings, and feedback work end to end |
| Public release | Actual resource use reviewed, zero-spend settings checked, and user approves deployment |

The chat and assessment view must use the same evaluated pipeline version. Vercel is the selected demonstration platform under the lecturer clarification reported by the user; assessment evidence must still show the required behaviors. Hosting alone does not establish completion or award marks.

## Delivery order

1. Apply approved corrections in a derived dataset, finalize the label guide and paraphrase groups, and document the already clarified source method and reported lecturer approval.
2. Establish the reusable Python package, preprocessing, and reproducible experiments.
3. Evaluate the models and perform the ethics audit. Preserve the full pipeline and evidence.
4. Verify Python model packaging and measured inference on the selected free hosting target, before the full product backend. A hosted check requires approval and no UI.
5. Build reviewed knowledge retrieval/answers and the modular Python application API, including token verification, ownership, conversations, profiles, feedback, and quota controls.
6. Complete backend acceptance checks through API/command-line requests: response contracts, answer quality, access isolation, persistence, concurrent quotas, retries, and failures.
7. Build all frontend work last in the same Next.js website for Vercel: the assessment view, account/chat/settings/feedback pages, and Three.js landing page. Verify the live classification demonstration, full user journeys, mobile behavior, and accessibility.
8. Finalize the report, slides, resource review, and approved release using evidence collected throughout the project.

Voice input/output and more elaborate conversational behavior remain later extensions from the earlier conversation. They do not block or replace academic completion.

## Platform references

Consulted during feasibility planning on 26 October 2026. Recheck availability and plan terms before provisioning or launch; no service has been provisioned.

- [Vercel Hobby scope and limits](https://vercel.com/docs/plans/hobby).
- [Vercel Python runtime](https://vercel.com/docs/functions/runtimes/python).
- [Vercel function limitations](https://vercel.com/docs/functions/limitations).
- [Firebase pricing plans](https://firebase.google.com/docs/projects/billing/firebase-pricing-plans).
- [Firebase Google sign-in](https://firebase.google.com/docs/auth/web/google-signin).
- [Firebase authentication limits](https://firebase.google.com/docs/auth/limits).
- [Firestore quotas](https://firebase.google.com/docs/firestore/quotas).

## Decisions still required

- Version 3 correction decisions, label boundaries, and split-group assignments are complete. Next approve actual group-aware partitioning and experiments. The source method and specific lecturer approval remain documented from the user's account.
- Team members, individual roles, and the calendar date corresponding to Week 7.
- Final success targets and message allowance after baseline/resource measurements.
- Account ownership and availability of the planned free services at implementation time.
- Product name, interface language, and visual direction.

## Scaffold preparation

The repository directories now exist for ML, backend, and frontend work. These are placeholders only; they do not establish an implemented pipeline or application. A local Python 3.12 environment supports the next approved NLP work. The original data and frozen split are unchanged.
