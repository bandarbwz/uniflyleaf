# University Student Assistant — current plan

Updated 4 November 2026. This document supersedes older delivery and platform assumptions. Project documentation is English; user communication is Arabic.

## Product decisions

City University Malaysia is the **only active university at launch**. The platform has an explicit university identity so future approved additions can be isolated, but this is not a launch with multiple universities.

A future “Request a university” button will submit the university name, official website, handbook edition and PDF for review. Submission never activates the university. The administrator must verify the source, applicability, document safety, extraction and evaluation before a later approved indexing/activation step. Until then, uploaded documents remain quarantined and cannot affect City answers.

The desired answer path is: question and bounded conversation context → interpretation/query formulation → retrieval of relevant handbook passages → LLM response grounded in those passages → validated references. RAG is the retrieval-and-generation architecture; extracting PDF text/tables and building the index is its preparation stage. The LLM also helps interpret natural language and follow-up replies. Restricting it to wording alone would leave the current understanding failures unresolved.

The new conversation system is a product addition. Preserve TF-IDF, Logistic Regression, LinearSVC, preprocessing comparisons, frozen data/splits, model artifacts and their evaluation history for the assignment. The classifier may assist retrieval ranking but must not exclude other relevant sections. City-trained classification metrics do not demonstrate generalization to other universities.

## Completed work and honest status

| Area | Current evidence/status |
| --- | --- |
| References and dataset review | Originals preserved; 1,080 reviewed records, 1,057 core records and 23 auxiliary records |
| Partition | Frozen 843 training / 214 test questions with group isolation |
| Assessed NLP | Classical preprocessing, TF-IDF, Logistic Regression and LinearSVC implemented and evaluated; later semantic experiments preserved |
| Classification quality | Selected semantic v3 classifier: 78.97% accuracy / 78.15% macro F1 on the already observed holdout; the requested >90% target was not reached |
| Hosting | Earlier protected Vercel classification-only feasibility experiment completed; no full chat deployment |
| Local answering v1–v4 | Reviewed answers, citations, retrieval and bounded rules implemented; 160 tests previously passed, but the user's natural conversations exposed unacceptable usability gaps |
| Answer evaluation | The old 84-case regression sample matched 78 routes; this is observed development evidence, not independent conversation accuracy |
| New source retrieval | Separate passage index and local retrieval endpoint implemented; it returns evidence candidates, not generated answers |
| University requests | Local City-only catalogue and persistent pending-request endpoint implemented; no activation or public administration interface |
| LLM conversation | Not connected or validated: the user confirmed that no Groq account/key is ready |
| Frontend | Not built; remains after backend acceptance |

Passing tests must not be presented as proof that arbitrary conversation works. Historical versions and evaluation outputs remain available.

## Work implemented in this phase

- `backend/src/university_api/rag_retrieval.py`: searches actual source passages without requiring a match to a reviewed question/card; returns exact quotation offsets, page, source metadata and university ID.
- `work/build-rag-v1.py` and `data/knowledge/rag-v1/`: a separate index of 341 overlapping passages from the verified handbook bundle, using the existing pinned local MiniLM encoder. No model is trained and no paid API is called. Whole PDF pages 1–4, 27 and 42 are excluded as front matter/dividers. The 80-word windows overlap by 20 words; tables can span windows, so this index alone does not establish table interpretation quality.
- `backend/src/university_api/university_requests.py`: only City is active; other submissions are stored as `pending_review` in local SQLite with quarantined PDF bytes. Maximum PDF 5 MiB; local ceiling 100 submissions / 100 MiB. Metadata and the PDF signature are checked, but files are **not** certified valid or safe, parsed, published or indexed. Document scanning, controlled review, retention and administrator workflow remain prerequisites for a public upload service.
- `backend/src/university_api/serve_preview.py`: local-only HTTP endpoints for catalogue, requests and evidence. There is deliberately no claim of a connected LLM or finished chat endpoint.
- `.local/` is ignored by Git so submissions and request metadata stay private. Local storage is not a durable cloud storage solution.

## Next implementation stages

1. **Provider and zero-spend gate.** Set up a Groq Free account, check actual model access/limits and save the API key only in ignored local configuration. GPT-OSS 120B is a research candidate, not a tested project dependency. Confirm data controls and bound context/output size. Do not enable paid billing or automatic paid fallback.
2. **Conversation and evidence integration.** Implement a separate experimental adapter with bounded history, a pending clarification state that survives an unrecognized reply, query formulation, passage retrieval and grounded generation. Treat document text as evidence, never executable instructions. Validate citation IDs/pages; additionally review that each factual claim follows from its cited passage. Preserve structured numerical grade checks and source conflicts. Distinguish absent user context, retrieval failure and missing source information.
3. **Conversation acceptance.** Freeze about 30 conversations / 100 turns across all handbook domains before evaluation. Include typos, abbreviations, topic changes, unrelated questions, missing prices, conflicting rules, source injection and repeated queries. Keep the user's examples as regression cases, not unseen evaluation. Proposed gate: at least 90% correct/useful supported-turn outcomes in human review, all reported failure conversations repaired, and no invented amounts or fabricated citations observed. This is a target, not a promised result or zero-error guarantee. Measure retrieval coverage, factual correctness, context retention, clarification, latency and quota usage separately.
4. **Hosting decision and backend completion.** Compare an actual small protected deployment on the candidate platform. Keep Vercel configuration until a replacement passes. Complete authentication/ownership, persistent conversations, atomic user/project quotas, profiles/settings, feedback, and authenticated submission/admin review flows. Test timeouts, quota exhaustion and data separation. Provisioning/deployment needs the agreed approval.
5. **Frontend last.** Next.js landing page with Three.js, Google/email authentication screens, chat with sources, settings/avatar/usage counters, feedback, City selection and the university-request form. A future university request is not an active university option.
6. **Assessment and release.** Finish the CRISP-DM report, figures, contribution breakdown, slides and live classification demonstration. Keep LLM conversation results separate from the assessed classifier metrics. Release a limited free version only after end-to-end acceptance.

## Required regression conversations

- “How much do I need to pay to join the final exam?” must retrieve the page 37 all-fees-due rule and page 40 docket restrictions. Explain that the student's actual balance needs their fee statement/Bursary; do not invent a flat examination-entry fee.
- After asking for the programme, preserve the pending passing-grade question through “CS”, “computer scince” and “undergradute”. Confirm the degree level when unknown; Computer Science alone does not establish undergraduate status.
- Handle letter grades before/after the word “grade”, signed grades, mark ranges and programme-specific tables without confusing an article with grade A.
- A request to add another university must not change City retrieval, active catalogue or conversation sources.

## Free launch and platform decisions

A limited zero-spend launch is the target; unlimited free traffic, permanent third-party free tiers and mistake-free answers cannot be promised. RAG reduces the need to send entire handbooks repeatedly but adds ingestion, storage, embedding and retrieval work. Process each approved handbook version once and measure actual consumption.

Vercel supports RAG applications; changing platforms is not a cure for retrieval or conversation failures. Hobby is restricted to personal/non-commercial usage. Cloudflare is a candidate, not an approved migration: Workers Free has tight CPU/memory limits, so the current Python/Torch backend must not be assumed to run there unchanged. A lightweight orchestration layer can call hosted inference and a retrieval service; expensive document processing can initially remain local during review. Training and assessed model evidence remain preserved regardless of serving platform.

Cloudflare Workers AI and Vectorize have free allowances, but model eligibility and quotas must be checked in the account. R2's free allowance is not a guarantee against charges beyond it. Do not enable a billed storage or inference product under the zero-spend requirement without a concrete approved safeguard/alternative. Hitting a free limit must produce a clear temporary-limit response, not a silent upgrade or fabricated answer. Final free capacity and provider suitability remain unverified in this project.

Research references (recheck before activation): [Groq limits](https://console.groq.com/docs/rate-limits), [Groq data controls](https://console.groq.com/docs/your-data), [Vercel Hobby](https://vercel.com/docs/plans/hobby), [Workers limits](https://developers.cloudflare.com/workers/platform/limits/), [Workers AI pricing](https://developers.cloudflare.com/workers-ai/platform/pricing/), [Vectorize pricing](https://developers.cloudflare.com/vectorize/platform/pricing/), [R2 pricing](https://developers.cloudflare.com/r2/pricing/).

## Local developer preview

Use the existing semantic environment described in [environment.md](environment.md). The encoder cache is ignored by Git; restore it using the documented pinned download script after cloning. Original references, classifier binaries and saved evaluation artifacts are preserved; do not regenerate frozen experiments casually.

```sh
PYTHONPATH=backend/src:ml/src .venv-semantic/bin/python -B -m university_api.serve_preview
```

The server binds only to `127.0.0.1:8082`:

- `GET /api/universities`: active City catalogue.
- `POST /api/passages`: JSON `question` and `university_id: city-university-malaysia`; returns evidence candidates with `llm_connected: false`.
- `POST /api/university-requests`: JSON `university_name`, `website`, `edition`, `handbook_base64`; returns a pending receipt. The future browser form will handle file encoding. Requests persist under ignored `.local/university-requests/`.

This server has no production authentication and must not be exposed publicly. The existing `try-handbook.command` remains the old v4 preview; it does not use an LLM. No new deployment or GitHub upload was performed in this phase. The earlier documentation/publication task was paused by the user; the present phase does not silently resume cloud publication.

## Verification checkpoint — 4 November 2026

The complete local test run finished with **174 passed and 1 failed**. Ruff checks for the new foundation files and Git whitespace checks passed. These are engineering checks, not conversational accuracy measurements.

The failing regression is `test_exam_payment_retrieves_actual_rule`: “how much i need to pay to join the final exam ?” does not retrieve the page 37 all-fees-due passage in the first five candidates. Adding word-level retrieval and normalizing common exam/payment terms did not resolve it. Keep this test failing until the evidence is genuinely retrieved; do not remove it or substitute an easier question. A canonical query alone is not sufficient acceptance evidence. The next retrieval work must evaluate broader fresh wording and table-aware context as well as this observed case.

All 341 indexed quotes match their saved source-page offsets. Local pending-request persistence and the HTTP request/catalogue flow passed their tests. This does not establish production upload security or end-to-end answer correctness. The new foundation is partial: there is no connected LLM, no accepted conversation pipeline, and no public release. The user has no Groq account ready. Set up the account and store its key locally outside Git before live provider evaluation; never paste a key into chat.
