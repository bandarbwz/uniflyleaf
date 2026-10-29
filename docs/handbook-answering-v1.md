# Handbook answering v1

Implemented on 29 October 2026 after the user approved pushing the hosting changes
and starting handbook answers with page/source citations. This is a local backend
feature with limited reviewed coverage. It has **not** passed public-release
acceptance and has **not** been deployed to Vercel.

## What works

- Extracted all 59 pages of the immutable supplied handbook, preserving one-based
  PDF and printed page numbers separately. They coincide for this document.
- Authored 26 reviewed response cards: 18 answers, 3 clarification responses and
  5 source-limitation responses. Only these cards can produce answers; extraction
  of a page does not authorize answering every question about that page.
- Every selected card returns the source filename, version, SHA-256, page,
  section/topic, exact whitespace-normalized supporting quotation and text offsets.
- A separate TF-IDF retriever ranks reviewed question formulations. Topic gates,
  complete meaningful-token vocabulary coverage, minimum similarity 0.28 and
  runner-up margin 0.08 control selection. Similarity is explicitly not a probability.
- Unknown questions abstain; missing programme context requests clarification.
  Source conflicts remain visible rather than being silently resolved.
- The bounded JSON HTTP transport is shared with the classifier. The existing
  classification endpoint still runs the unchanged saved classifier. Answering does
  not load, retrain, or use category predictions as proof of policy correctness.

No external generative service or new dependency was installed. Runtime answering
reads local reviewed JSON; it does not extract PDFs, download models, train the
classifier or call paid APIs. The small retrieval index is initialized once per
process. Questions are not logged or cached by the answerer.

## Source integrity and review

Source: `references/131_CITYU_INTERNATIONAL_STUDENT_HANDBOOK.pdf`, version
`v5.10122025`, SHA-256
`ef932fdd8cc0e9a014e3b6a5b8e1de25c7b24c940b253d760a8bb513cf0c9cd8`.

`data/knowledge/handbook-v1/handbook-v1.json` contains the page extraction and
reviewed cards; `manifest.json` records its checksum. The runtime pins the bundle
checksum in code and validates quotation offsets. Tests independently re-extract
the original PDF and compare all pages and quotations. Regenerating with the builder
produced byte-for-byte identical JSON. This proves traceability, not independent
human approval or universal factual accuracy.

Review used the original relevant pages, the assignment, and the completed v3
source/answerability audit. PDF pages 5 and 55 were also rendered and visually
inspected. Page 55 contains an additional timing ambiguity: registration-day-only
visits coexist with weekend visiting hours. The visitor card explicitly reports it.
Withdrawal, deferment and refund ambiguities remain unresolved. Programme-specific
graduation credits and the exact IEP fee are not invented.

The two supplemental announcements are not active answer sources in this version;
their dates/applicability remain unverified. Original references, CSVs, frozen
splits and ML code/models were not modified. The classifier's accuracy is unchanged.

## Running locally

From the active repository root:

```bash
PYTHONPATH=backend/src:ml/src .venv-semantic/bin/python -B -m university_api.serve_answers --port 8081
```

In another terminal:

```bash
curl --request POST http://127.0.0.1:8081/api/answer \
  --header 'Content-Type: application/json' \
  --data '{"question":"What is the minimum class attendance?"}'
```

The result has `status: "answer"`, a reviewed response containing the handbook's
85% attendance requirement and supporting-document condition, and page 16 evidence.
Each response also includes `request_id`, `knowledge_version`, `matched_card_id`,
`reason`, `source_notice`, and a clearly labelled retrieval similarity. `sources`
is empty when no reviewed card was selected. A cited `unsupported` response can
explain an actual source conflict; it does not claim to resolve it.

The development server binds to loopback. It has no app accounts, persistence,
quota enforcement or conversation memory. It is not a public deployment server.
The existing Vercel hosting bundle deliberately remains classification-only; it
does not include this knowledge collection or answer endpoint.

## Verification and measured limits

All 81 tests passed (43 existing ML tests, 13 existing HTTP tests, 25 new answering
tests). New tests cover independent PDF extraction, modified-bundle rejection,
development questions, out-of-scope/mixed questions, source conflicts, missing
programme context, input validation and a real loopback HTTP request with citation.
The authored retrieval questions are development checks, not quality benchmarks.

A separate 36-case new-wording evaluation was authored after the implementation.
Its inputs and code checksums are saved alongside complete results in
`outputs/answering/handbook-v1/evaluation.json`. The implementation was not tuned
against those results. These are same-developer-authored checks, **not** an
independent human or production evaluation.

| Measure | Result |
| --- | ---: |
| Exact expected status and topic | 20 / 36 (55.6%) |
| Expected supported-answer questions | 22 |
| Supported answers returned | 11 / 22 (50.0%) |
| Missed reviewed topics across all statuses | 16 |
| Incorrect affirmative-answer routes observed | 0 |
| Citation-text mismatches observed | 0 |

Zero observed errors in this small sample is not a guarantee. Conservative lexical
coverage rejects many valid paraphrases, including unfamiliar words such as
"percentage", "renewed" and "replace". The next improvement should use a declared
development set, preserve this observed evaluation history, then assess fresh
questions. Do not present reruns on these 36 cases as independent evaluation.

Current scope is single English questions. Non-ASCII input, numerical scenarios,
"why" questions and requests for current policy/dates abstain. This includes some
otherwise answerable questions and English punctuation outside ASCII. There is no
personal eligibility calculation, general conversation, Arabic support or follow-up
context. Current applicability of the handbook has not been verified; the source
notice is returned on every response. Questions outside the 26 cards also abstain.

## Reproduction

The builder refuses to overwrite an existing output directory. Use the pinned
environment and preserve the source PDF:

```bash
.venv-semantic/bin/python -B work/build-handbook-v1.py --output /tmp/handbook-rebuild
.venv-semantic/bin/python -B -m pytest -q -p no:cacheprovider backend/tests ml/tests
.venv-semantic/bin/python -B work/evaluate-handbook-v1.py --output /tmp/handbook-evaluation.json
```

Evaluation output also refuses overwrite. Never alter frozen classification data
or scores to improve answer retrieval. Future knowledge changes need a new reviewed
bundle/checksum and source checks.

## Remaining backend work

Improve paraphrase coverage and expand reviewed topics; independently review answer
quality and failure cases. Integrate classification and answering into the eventual
authenticated chat flow without making classification confidence an answer-confidence
score. Implement authentication, authorization, persistence, conversation APIs,
atomic quotas, settings and feedback, then perform backend acceptance and a protected
deployment check. Frontend work remains last.
