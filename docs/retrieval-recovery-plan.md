# University Student Assistant: status and retrieval recovery plan

Updated 6 November 2026. This is the authoritative current handoff. Earlier design proposals and runtime status notices are historical where they conflict with this document.

## Authorization and stop point

The user authorized English documentation and a backup push to the existing private GitHub repository, followed by an Arabic explanation. The next implementation phase below is **awaiting explicit user approval**. Do not start new retrieval implementation, model downloads, experiments, deployments or paid services as part of this documentation/push task.

## Product and assignment boundaries

City University is the only active university at launch. A future university-request flow submits a name and handbook for administrator review; it does not automatically activate another university. Build the backend first and the frontend last. Keep the assessed classical NLP pipeline and evidence separate from generative handbook answering.

The product is intended to have a Three.js introduction/landing page, chat, Google/email sign-in, settings with profile and usage limits, feedback and university requests. Vercel has passed an earlier protected classification-only feasibility check; it is not a full deployed chat product. Cloudflare was discussed as an alternative, but no migration has been completed. Zero spending means bounded free allowances, not unlimited users, guaranteed speed or 100% correct answers.

## What has been completed

| Area | Actual result | Important limit |
| --- | --- | --- |
| References | Assignment, handbook, original CSV and two announcements preserved | Availability does not establish current university policy validity |
| Data review | 1,080 corrected records; 1,057 core records across 18 categories; 23 auxiliary records | Generated from the handbook with ChatGPT, with lecturer approval reported by the user; not real student conversations |
| Split | 843 training / 214 test records with related-question group isolation | Frozen; do not resample to improve scores |
| Assessed NLP | Preprocessing, TF-IDF, Logistic Regression and LinearSVC implemented and evaluated; semantic experiments retained | Requested >90% was not achieved; later tuning used a previously observed holdout |
| Selected semantic classifier | 78.97% accuracy / 78.15% macro F1 on the observed holdout | Exploratory classification results, not handbook-answer accuracy |
| Hosting | Protected Vercel classification API feasibility tested | Full conversational backend and website not deployed |
| Local foundations | Source retrieval, City catalogue and pending university-request endpoints exist | Upload review/security, production storage and administrative workflow remain incomplete |
| Groq connection | A live completion succeeded; later live conversation captures exist | API credentials stay local; no paid fallback authorized |
| Answering experiments | Reviewed cards, passage RAG, context experiments and an isolated three-stage candidate implemented | Natural conversations exposed factual and usability failures |
| Baseline evaluation | 30 conversations / 50 turns captured and source-reviewed | Assistant review, not independent human validation: 9 cases pass, 11 partial, 10 fail |
| Candidate v2 engineering | 196 source units, five visually reviewed grade tables, goal planning, drafting, model review and resumable evaluator | Uses word/character retrieval, not the proposed hybrid semantic retrieval with reranking |
| Local validation | Last full run: 245 tests passed, including 24 candidate tests | Code checks do not establish live response quality |

Original sources, assessed models, training data and frozen evaluation history remain preserved. We are not restarting the assignment or deleting its models.

## What the latest live sample showed

The candidate ran three conversations / four turns. Three outputs were `unavailable`, and one was `answer`. These statuses are not accuracy scores.

1. The interpretation stage unnecessarily asked which university or grading system was being used, although City is fixed for this product.
2. CGPA calculation evidence was missed; scholarship, transcript or unrelated material occupied the prompt.
3. The reviewer rejected the first three drafts rather than repairing missing evidence or giving a useful clarification.
4. The add/drop response mixed add/drop with withdrawal and asserted an unsupported conflict. Its reviewer approved the same mistake. It also leaked internal source IDs into prose.
5. Three calls and conservative pacing added long waits without demonstrating a quality improvement.

Therefore candidate v2 is **not accepted**. Do not continue the full expensive comparison unchanged. Preserve it as diagnostic evidence. The smoke review is in `../outputs/evaluation/candidate-v2/live-smoke-review.md`; raw traces remain in ignored `.local/`.

## One proposed implementation direction

`question + bounded conversation context → local hybrid retrieval → local reranking → complete evidence with scope → usually one LLM answer → exact source excerpt and page`

### 1. Repair source and evidence selection

Reuse verified source text, offsets and programme-specific table work. Retain section headings, governing conditions, neighbouring context, exceptions and conflicts. Correct inappropriate chunk boundaries and duplicated/irrelevant context. Do not assume every table/image has already been accurately transcribed. Structured numerical facts need source-level review before use.

### 2. Hybrid local retrieval and reranking

Combine exact-term retrieval (BM25 or an explicitly evaluated equivalent) with semantic embedding retrieval. Fuse candidate results, then evaluate a local reranker for question–passage relevance. Select the smallest practical model compatible with deployment resources; no model or package has been chosen or downloaded for this phase yet. Do not install a large framework merely to rename the existing search pipeline.

Preserve names, programme qualifiers, numbers and the latest user correction. Include the relevant earlier goal for follow-ups; clear stale goals when the topic changes. Fix City identity in application context. Translation/query reformulation is conditional on need, not a mandatory provider call for every English question. Its added latency must be measured.

### 3. Prove retrieval before generating answers

Run the actual selection and prompt-packing path against diverse existing questions and held-out new formulations. Check that the necessary rule, conditions, table row and competing/conflicting rule actually reach the final prompt—not merely appear somewhere in top-k search results.

Record evidence recall, inappropriate material, missing conditions and timing separately. Existing failure questions become development cases. Keep a new evaluation set unmodified after inspection. Do not use the classical classifier as a hard filter that can hide another relevant handbook section.

### 4. One answer-generation call normally

Give the LLM the user's question, bounded relevant context and selected source evidence. Use a direct natural answer, with a targeted clarification only when a user detail changes the applicable rule. Display supporting original excerpts and locally resolved page numbers. Use reviewed structured values and deterministic arithmetic for supported calculations rather than asking the model to invent or compute unchecked numbers.

Remove mandatory interpretation and separate LLM-review calls from the new default path. Keep citation-ID/quotation integrity checks, but do not mistake them for semantic correctness. For missing evidence, conflicts or unavailable personal account information, explain the precise limitation and a supported next step. Do not claim a fee does not exist merely because no evidence was retrieved.

### 5. Measure speed and quota honestly

Replace blanket conservative inter-stage waits in the proposed path with bounded token-aware accounting and the provider's available remaining/reset headers. Respect `Retry-After`, account-wide limits and daily allowances. Keep a hard spending constraint, no paid fallback, output limits and shared quota controls before public deployment. A one-call design reduces request count but does not guarantee a specific response time.

### 6. Acceptance, then stop tuning and complete the product

First validate a small live sample for behavior, format, latency and actual token use. Only then run the frozen broad comparison and inspect claims against the source. Evaluate new multi-turn conversations not used during development. Record material errors and coverage separately; abstention is not automatically a correct or incorrect answer.

The prior 90% correct/useful supported-turn threshold is a project target, not a promise. Freeze the review rubric and test set before measuring. Seek no observed material policy errors on the acceptance sample while explicitly stating that this cannot guarantee universal error-free answers. If the gate fails, diagnose the failing stage; do not add provider calls indiscriminately.

## What remains after answer acceptance

1. Integrate the accepted answer path into the modular backend API.
2. Complete authentication, per-user ownership, durable persistence, shared quotas, privacy handling, feedback endpoints and administrator review of university requests/uploads.
3. Verify end-to-end backend behavior and hosting feasibility for the actual retrieval stack within free resource limits. Retain the current protected deployment until a replacement is demonstrated.
4. Build the frontend last: landing/Three.js, sign-in, chat, settings/profile/usage, feedback, university-request UI and the assessed classifier demonstration.
5. Complete source-reviewed report and presentation evidence: CRISP-DM, preprocessing/model comparisons, confusion matrices, error analysis, ethics, contributions and demonstration.
6. Obtain the appropriate approval for public launch after acceptance; do not present a staging classification test as a released full application.

## Guarantees and limits

Exact quotation matching can establish that displayed text occurs in the supplied source. It cannot guarantee that the selected passage answers the question, that a summary is faithful, that the source is internally consistent, or that the policy is current. Neither RAG nor an LLM can honestly promise 100% correct answers to arbitrary questions.

## Research informing the proposal

- [Anthropic: Contextual Retrieval](https://www.anthropic.com/research/contextual-retrieval): context-preserving retrieval, keyword plus semantic search, and reranking improved retrieval in their experiments. Their reported gains are not results for this project.
- [Anthropic: Reduce hallucinations](https://platform.claude.com/docs/en/test-and-evaluate/strengthen-guardrails/reduce-hallucinations): grounding, direct quotations and uncertainty help reduce hallucinations, not eliminate them.
- [Groq: Rate limits](https://console.groq.com/docs/rate-limits): organization-wide allowances, remaining/reset headers and `Retry-After`; account settings remain authoritative for the user's exact limits.

These sources were consulted in the preceding research step. Documentation and GitHub backup are approved now. Implementation of this proposal remains paused until the user approves it.
