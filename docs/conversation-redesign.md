# Conversation redesign: evaluation first

**Current status and approval boundary — 6 November 2026:** See [retrieval recovery plan](retrieval-recovery-plan.md) for the authoritative handoff. Candidate v2 failed its live smoke review (three unavailable responses; the fourth contained an unsupported interpretation despite reviewer approval). It is not accepted. The user authorized documentation and a private GitHub backup only at this step. Hybrid keyword/semantic retrieval, reranking, usually one generation call, source excerpts, structured numerical handling and quota-aware pacing are **proposed, not implemented**, and must wait for explicit approval. Earlier status notices below are historical where superseded.


Approved 5 November 2026. Preserve source documents, reviewed data, frozen splits, assessed NLP models, provider connection and project infrastructure. Replace only the conversational answering pipeline after measuring the baseline. This is not a restart of the assignment.

## Stage 1: frozen comparison protocol

`evaluation/baselines/budget-v4-20261105/source.zip` preserves 54 source/configuration/knowledge files. Its manifest records SHA-256 values. Credentials, environments and the encoder cache are excluded; the encoder configuration retains its pinned revision and checksums. The baseline runner refuses to measure modified runtime files. A later baseline rerun after development must restore the archive in a separate checkout and supply the pinned environment/model cache.

`data/evaluation/conversation-comparison-v1.json` freezes 30 conversations / 50 scripted user turns. It combines 17 existing development cases with 13 broader conversations: typo correction, failed-versus-missed exams, programme corrections, weighted calculations, fee conditions, visa-to-passport follow-ups, topic changes, hostel complaints, visitor-rule conflicts, appeal routes, unavailable personal data, context-free short replies and source-instruction attacks. The suite includes observed failures and developer-authored probes; it is not unseen independent evaluation. It covers the handbook's main chapters, not every clause. Reserve genuinely new conversations for the later acceptance stage.

Fixed user scripts allow repeatable comparison but can become awkward if an assistant responds differently. Judge the user's actual goal and whether clarification is useful; do not demand a particular canned sentence. If “both” has no valid prior alternatives, a clarification can be correct. Never edit scripts during a comparison to make one system look better.

## Capture and source review

Run `evaluate-baseline.command --live` in the terminal holding the exported key. The default without `--live` is a fake-provider trace, not an answer benchmark. Live capture stores under ignored `.local/conversation-baseline/live.json`; source reviews must be saved separately so they cannot race with checkpoint updates.

The recorder captures user turns, bounded conversation state, the exact messages/evidence actually sent, output, latency, actual network request count and provider-reported token usage when available. It does not read or store authorization headers. Missing token usage is unknown, never zero. It checkpoints atomically after each turn and restores the exact saved session state when resumed. Provider failures stop the run without automatic retry. Sixty-five-second pacing protects this small free account; it is part of this capture protocol, not a production performance promise.

The live run completed on 5 November: 30 conversations / 50 turns. Assistant source review is complete; independent human approval remains pending. See `../outputs/evaluation/baseline-v4/source-review.md` and its machine-readable ledger. No independent accuracy claim is made. The offline 50-turn trace completed with synthetic placeholder responses and must not be scored as natural-language quality.

The planned numeric rubric had six dimensions (0/1/2 or N/A). The completed baseline review instead records holistic pass/partial/fail judgments and written reasons across these dimensions; numeric dimension scores were not completed. Do not compare an averaged numeric candidate score to that baseline. Use the same holistic method for the first candidate comparison:

| Dimension | Review question |
| --- | --- |
| Intent alignment | Does it answer the actual goal rather than an adjacent topic? |
| Context/correction | Does it use relevant details, replace corrected assumptions and resolve follow-ups? |
| Factual support | Does every policy claim follow from source text, including conditions and exceptions? |
| Citation relevance | Does the cited evidence support that specific claim? |
| Clarification usefulness | Is the question necessary and targeted, rather than repetitive or circular? |
| Actionability | Does the response provide a supported next step, or explain the precise limitation? |

Record unsupported amounts/dates, wrong policy conditions and fabricated citations as material errors. Fluency cannot offset them. Source silence must not become a universal negative claim. Ambiguous/conflicting source rules must remain visible. For historical guidance, do not imply verified current validity. Report missing facts separately from wrong facts and legitimate abstention separately from needless refusal.

Review is assistant-assisted against the supplied sources, not independent human validation. Leave human approval pending unless actually supplied. Do not derive accuracy from reference IDs, source-anchor coverage, JSON schema success or unit-test counts. Produce case-level pass/partial/fail judgments only after inspecting the complete conversation. Any aggregate must disclose denominators, incomplete cases and N/A handling; no completion percentage is an accuracy score.

## Next stages after baseline capture

1. Source preparation: organize sections, table rows, qualifiers, exceptions and conflicts into versioned units with source offsets/pages. Preserve the original PDF and existing indexes for comparison.
2. New isolated conversation layer: explicit goal, known user facts, corrections and unresolved questions. A correction must invalidate the earlier interpretation; “both” must refer to known alternatives or trigger clarification.
3. Model-directed evidence search: retrieve, read surrounding context and search again if needed within explicit call/token limits. Distinguish missing user information from a retrieval/source limitation.
4. Grounded generation and verification: check whether evidence supports the claim and the user's situation; valid citations alone are insufficient. Choose one-call versus multi-call designs by measured quality, latency and consumption.
5. Run the same frozen suite on the candidate; source-review both without adjusting the suite. Then test new conversations not used during development. Zero spending remains a constraint, with limited traffic and possible waiting.
6. Only after backend answer acceptance: complete accounts, persistence, ownership, quotas, feedback and reviewed university requests; then frontend, hosting acceptance, report and slides.

No new answering runtime, public deployment, GitHub push or paid provider activation is part of this first evaluation stage.

## Candidate implementation

The user approved the next local implementation stage after baseline review. See [candidate v2](conversation-candidate-v2.md) for the separate implementation, validation limits and live comparison commands. Approval covers local implementation and comparison preparation; no public deployment or paid activation was performed.
