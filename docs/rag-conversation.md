# Experimental Groq + handbook conversation

**Current runtime — budget RAG v3, 4 November 2026:** Local greetings, local retrieval and one provider call per handbook turn replace the three-call path. Compact prompts, rolling local budget and Retry-After cooldown are implemented. All 209 offline tests pass; live quota and answer acceptance remain pending. See [current behavior and limitations](rag-budget-v3.md). Earlier runtime descriptions below are historical.

Updated 4 November 2026. The user reported a successful real Groq completion using the local launcher after the HTTP-client correction. This confirms provider connectivity only. The new conversation path is implemented locally and still needs live acceptance review.

## Run

In the same terminal containing the exported replacement key:

```zsh
zsh "/Users/bandarkhaled/Documents/University Student Assistant/try-rag.command"
```

This is a separate preview; `try-handbook.command` remains v4. No secret is saved or displayed. Questions, recent conversation and selected handbook excerpts are sent to Groq. Do not enter private student information. Nothing is deployed publicly.

## Implemented flow

1. Validate a question of at most 1,000 characters.
2. Ask Groq to generate up to two standalone retrieval queries using recent dialogue. Retain the original question as a third independent retrieval query.
3. Search the existing local City passage index and fuse rankings, selecting at most ten passages. No classifier-label exclusion or other university sources are used.
4. Ask Groq for a JSON answer whose claims each identify a supplied passage and an exact supporting quotation; alternatively ask for clarification or explain insufficient evidence.
5. Reject malformed output, invented passage IDs and quotations absent from the retrieved source. Render page numbers from local metadata, never model-generated page numbers.
6. Retain up to eight recent messages with an 8,000-character history budget. Provider failures leave prior clarification context intact. `/new` clears context, `/sources` displays exact quoted evidence, `/exit` stops.

Each attempted turn consumes the local 20-turn session allowance. Each successful turn uses two provider requests with bounded output; no automatic retries or paid fallback occur. Restarting resets this local allowance, so it is not a production quota or a billing safeguard. Keep the provider account on Free. The client cannot verify account billing configuration.

## Limits and verification

Exact quotations and valid IDs do **not** establish that a generated claim follows logically from its quotation. Generation can misread tables, omit conditions or produce an inappropriate clarification. These require live factual review. Fixed overlapping windows can split tables. Current-policy applicability remains unverified.

The original standalone retrieval regression for the user's exam-payment wording remains unresolved. Query rewriting may help, but its effect has not been measured with the live provider; do not claim that regression is fixed. Offline mocked conversation tests verify orchestration and rejection behavior only, not natural-language competence. No new classifier training, source edits or split changes were made.

## First live acceptance checks

Run these as separate conversations using `/new` between groups:

- Ask “how much i need to pay to join the final exam ?”. Expected evidence: PDF page 37 all-fees-due rule, with no invented flat exam fee. Inspect `/sources`.
- Ask “how much i need to pass the sub ?”, then “CS”, then “undergradute”. Check pending-question retention and programme-specific evidence; CS alone must not establish degree level.
- Ask “how much gpa for A- ?”. Check grade points against the correct source rather than guessing from an unrelated table.
- Ask an unrelated question and request an invented university fee. The assistant must not manufacture university evidence.
- Ask a tuition amount missing from the retrieved evidence. Distinguish inability to establish the amount from a claim that it is absent from the entire handbook.

Record actual behavior before marking any check passed. A connection success and passing offline tests are insufficient release criteria. Broader fresh conversation acceptance, server integration, authentication, persistence, quotas and frontend remain next.

Verification: the complete local suite reported **196 passed, 1 failed** (the preserved exam-payment retrieval regression). Ruff and whitespace checks passed. Provider connectivity is user-reported from the successful smoke test; end-to-end generated answers remain untested with a live key by the agent.

## Exam-payment regression correction — 4 November 2026

The first live conversation failed: it described results release rather than exam eligibility and emitted an uncited policy claim inside an unsupported message. Preserve this as a failed live attempt, not a passed acceptance test.

The local fix adds generic content-term coverage to hybrid ranking, preserves the first three original-query candidates during fusion, directs generation to answer supported eligibility rules even when no separate flat price is available, and replaces free-text unsupported output with a neutral message so that it cannot bypass citation checks. No fee amount or page-specific answer was hardcoded.

All **198 tests passed**, including the formerly failing original retrieval regression. Five developer payment/exam phrasings retrieve the page 37 all-fees-due rule within the top five; see `outputs/answering/rag-v1/payment-regression.json`. These are observed development cases, not independent accuracy. This supersedes earlier statements that the standalone retrieval regression remains unresolved. The generated response after this fix still needs a live rerun. Other domains and table interpretation remain unvalidated.

Exit and restart `try-rag.command` to load the changed modules; `/new` alone does not reload code.

## Full-page reader v2 — 4 November 2026

Two more user-observed failures prompted a general revision: a generated no-separate-exam-fee claim cited page 28 without support, and visa-renewal replies failed literal quotation validation. These live failures supersede any inference of quality from passing engineering tests.

The new `page_evidence.py` indexes all 59 saved source pages. A 59-page catalogue (opening text and distinctive terms) lets the planner select up to four page numbers, alongside query retrieval. It reads complete selected source pages and neighbouring pages within a 9,000-character evidence budget. It never silently truncates a page. This is full-document indexing/navigation, **not sending all 59 pages to Groq on every turn**. The original PDF has about 19,332 extracted words; account limits must be respected.

Generated claims now contain text and source IDs only. The application resolves source text and page numbers directly; the model no longer has to transcribe a literal quote. A separate third model call checks relevance, supported meaning, qualifications, contradictions and invented negative claims. Rejected output is withheld. This same-model review is fallible, not a guarantee or an independent factual evaluation. It raises usage to up to three provider requests per turn, without retries.

The saved eight-topic original-query diagnostic includes visa, grades, attendance, finance, library, hostel and disciplinary topics. Visa questions retrieve pages 17/18/38. It also exposed weak grade/attendance selection before planner page selection; the catalogue is intended to improve navigation but its live effectiveness remains unverified. The source's extracted table text can still be ambiguous even when the complete page is supplied. Do not claim complete handbook understanding or accurate table extraction.

Run `try-rag.command` again after exiting; the banner must say `full-page RAG preview v2`. Test the visa and exam questions in new conversations and inspect `/sources`. The user's exported key is unavailable to the agent, so live end-to-end acceptance remains pending. The final complete suite passed 201 tests after catalogue navigation was integrated; Ruff and whitespace checks also passed. These remain engineering checks, not live conversational accuracy. No publication or deployment was performed.
