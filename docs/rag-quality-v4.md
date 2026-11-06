# Structured budget RAG v4: quality work and acceptance

Updated 5 November 2026. This phase addresses response-shape failures, interpreting result questions and source-grounded evaluation. It does not complete live answer acceptance.

## Changes

- Groq requests use strict JSON Schema on the existing GPT-OSS 120B model, including an enum of the source IDs actually sent. This constrains response structure, not factual accuracy. The full serialized schema is included in the client's conservative request reservation.
- Message budget is reduced from 4,800 to 4,000 bytes to leave room for the schema. One provider call remains the maximum per substantive turn. No new paid fallback or retry loop was added.
- A valid cited answer may contain an extra message: that message is discarded, never displayed as an uncited assertion. One enclosing JSON code fence is accepted; arbitrary prose or partial JSON is not extracted. Invalid response content produces a safe unavailable result without displaying the provider text or losing the prior pending question.
- “How can I know my CGPA?” is treated as ambiguous: a local clarification distinguishes calculating a value from finding the recorded value. Calculation and viewing wording produce different local search hints. A failed viewing answer does not ask the user where they would like to view it; it explains that steps could not be verified from the retrieved evidence. No portal navigation is invented.
- Complete short source pages (up to 1,400 UTF-8 bytes) are kept together. This prevents a retrieved heading from losing its following conditions. Larger pages still use the existing passages; table understanding remains a limitation.

## Reviewed live answer issue

The earlier add/drop answer conflated two conditions. PDF page 34 links the RM100-per-subject penalty to adding/dropping **after submitting the registration form**. It separately links 100% of the course fee to dropping **after the add/drop period**. The earlier answer's condition “after this date incurs RM100” was not a faithful statement of that passage. PDF page 7 uses awkward wording “within the second (2) weeks”; do not silently treat source wording as independently confirmed current policy. Original sources were not modified.

## Acceptance fixture and local evidence audit

`data/evaluation/rag-acceptance-v1.json` contains 15 cases / 16 turns covering academic matters, finance, disciplinary processes, hostel rules, the declaration and unsupported/injection requests. Cases include the user's observed failures and developer-authored probes, so this is development acceptance evidence, not independent accuracy or exhaustive coverage of every clause.

Each factual case includes source-verified anchors and a review expectation. The local fake-provider run checks which evidence reaches the prompt, not whether an LLM answers correctly. Initial evidence coverage was 12/13 anchors; after preserving complete short pages it is 13/13. All 13 anchors match saved original-source page text. Nonfactual/ambiguous cases have separate behavior expectations and are not included in that denominator. Offline “unsupported” fixture outputs are placeholders, not real model answers.

The offline results are in `outputs/answering/rag-v1/acceptance-retrieval.json`. Live factual review remains pending.

## Automated live trial

In the same terminal holding the exported replacement key:

```zsh
zsh "/Users/bandarkhaled/Documents/University Student Assistant/evaluate-rag.command" --live
```

This sends only the predefined public test questions and relevant handbook excerpts. It paces provider calls at least 65 seconds apart, saves each result to ignored `.local/rag-acceptance/live.json`, and stops on provider errors without automatic retries. Allow roughly 15–20 minutes for all cases; `--limit 3` is a shorter first batch. Ctrl+C stops safely after the last saved result. Running again resumes saved cases and rebuilds conversation context. A changed fixture or runtime requires preserving the prior report before starting a new one; results are not silently mixed.

The agent cannot use the key exported in the user's separate terminal. No live calls or live answer-quality score are claimed in this phase. After capture, review every claim and qualifier against the cited source, distinguish incorrect claims from missing information, and mark each case supported/partial/incorrect/clarification/abstention. Review citation relevance and conversational usefulness separately. Presence of an anchor or successful JSON validation is not a factual pass.

Interactive preview: restart `try-rag.command`; the banner is `structured budget RAG preview v4`. No GitHub push or deployment is included in this phase.

Official provider contract: [Groq Structured Outputs](https://console.groq.com/docs/structured-outputs), checked 5 November 2026. Model support and schema compliance do not guarantee correct interpretation of handbook content.

Final local verification: **215 tests passed**; Ruff, launcher syntax and Git whitespace checks passed. These are engineering checks, not live factual accuracy.

## General clarification follow-up — 5 November 2026

The user emphasized understanding the goal and asking useful follow-ups rather than handling isolated phrasings. The active v4 prompt now asks the LLM to identify intent, ask one necessary question, preserve the pending goal, interpret short replies and avoid repeated/needless questions. GPA/retest terms supply local search hints, not predetermined clarification responses. This supersedes the earlier local-GPA-clarification description. Greetings remain local; substantive turns still use at most one provider call.

The reported retest and passport queries were added to the acceptance fixture, now 17 cases / 19 turns. PDF pages 11/12 describe Dean-fixed supplementary examination dates for incomplete requirements; that is not a universal registration deadline. A vague retest question should clarify the examination type before applying a rule. PDF page 38 states the zero-outstanding-payment condition for releasing renewed passports; it does not establish a collection processing duration. Do not invent a duration or promise immediate release.

The user's exposed `Supported answer format could not be verified` terminal message is consistent with an older running preview: the updated v4 ask path catches that validation failure and returns a safe unavailable result. Exit and relaunch; running a shell command at the `You:` prompt does not restart Python.

The complete suite passed 216 tests. After compacting the general instructions to preserve source capacity, the offline audit has 15/15 answer-stage anchors present. Initial clarification turns are assessed for conversational behavior, not for supplying a factual answer's source. The offline client returns synthetic clarification placeholders to exercise context, not genuine model responses. Live clarification usefulness and answer correctness remain unverified; no arbitrary-question comprehension or zero-error guarantee is claimed.
