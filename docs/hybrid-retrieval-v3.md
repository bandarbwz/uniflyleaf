# Local hybrid handbook assistant — 7 November 2026

The primary question for this phase was whether the right evidence reaches the language model. The new candidate runs separately from the assessed classifiers and earlier chat experiments. It is not approved for release.

## From the PDF to an answer

1. Use the existing verified handbook extraction and the 196 source units built from it. Each source carries its original text, section and PDF page. Five reviewed grade-table columns replace unreliable flattened parallel columns on page 9. The indexed text is historical; some tables and image content are not fully represented.
2. Encode 476 overlapping, titled search views offline. At question time, combine stemmed BM25 keyword candidates and local MiniLM semantic candidates by reciprocal rank. Rerank up to 40 candidate units using a pinned local cross-encoder. A short follow-up can also search with previous context. The assessed classifier does not restrict search.
3. Expand selected excerpts to small governing sections when possible; retain selected related provisions. Pack up to six complete units, then trim from the bottom against the actual candidate token estimate. The original question and recent turns go to Groq with this evidence. A score is not proof of relevance. In particular, retrieval can include distracting text next to the correct source.
4. Normally ask Groq once for an answer or clarification. Arabic questions can require one translation call; an English search can optionally be repaired once. There is no compulsory second model reviewer. Source IDs must be in the actual prompt; the application resolves the quotation and page from the local corpus. A valid ID cannot prove a paraphrase. Use `/sources` to inspect source records, `/new` to clear the conversation, and `/calculate 4:3,3:2` for explicit grade points and credit hours (3.60 in this example, using the formula on PDF page 10).
5. The local transport estimates tokens using a pinned encoding, reserves output allowance, reconciles against actual reported usage and observes rate-limit headers and Retry-After. The live evaluator only sleeps for a known unsent local reservation, never blindly resends a completed or failed HTTP request. Organization limits may also be consumed by other processes. This is not shared production quota enforcement.

## Retrieval measurement

The frozen 30-case source-anchor fixture predates the first measurement. Development results progressed from 18/20 to 19/20 to 20/20 after candidate fusion, exam/payment terminology normalization and packing improvements. The 10 reserved developer-written wordings then yielded 10/10. Median local retrieval and packing time was 0.78 seconds on the final development run and 0.86 seconds on reserved wordings, on this Mac; neither includes Groq or predicts deployed latency. The original runs and all selected evidence are in `outputs/evaluation/hybrid-v3/`.

These are single-turn checks for the presence of **one expected literal anchor on the expected page** in the final evidence. A match does not establish complete conditions, correct interpretation, relevant follow-ups, full handbook coverage or independent answer accuracy. The frozen comparison conversations and live claim review are separate. A correct page and a natural response are insufficient if the source does not support the claim.

## Reproduce and try

On this configured Mac, run `zsh try-hybrid.command` from the project directory in the terminal with the exported Groq key. Never paste credentials into chat or Git. Source passages and questions go to Groq, so use synthetic questions, not private records. For a new checkout, install `requirements-hybrid.txt` into the separate semantic environment and explicitly run `work/prepare-hybrid-v3.py` with that interpreter. Normal retrieval does not download weights. Index files and SHA-256 manifests live under `data/knowledge/rag-v3/` and `configs/`.

`zsh evaluate-hybrid.command --live --limit 3` runs the first three frozen comparison conversations (four turns); it saves raw results in ignored `.local/hybrid-v3/<version>/live.json` and resumes completed turns. It never scores its own answers. Only after passing a manually source-reviewed smoke test should the remaining frozen conversations and fresh multi-turn cases run. Previous candidate and baseline captures are kept unchanged; no public endpoint or paid service was enabled.

## Live decision

The three-conversation smoke stopped on the third of four turns. The correct GPA formula was retrieved, yet a generated answer added unsupported portal/transcript guidance. Another used the book's example numbers without clearly labeling them. The next answer failed citation formatting. See the [turn-by-turn source review](../outputs/evaluation/hybrid-v3/live-smoke-review.md). Do not run the full comparison or promote this candidate until factual support and clarification pass a small live review. A subsequent formatting cleanup has offline coverage only.

## Sentence and table-row selection

The current interactive launcher and live evaluator use `GroundedChat`. The generator receives addressed source passages and chooses the passages to display. For policy answers the application copies the selected source text and supplies its PDF page locally. Grade answers include the reviewed programme table title and row. This design favors verifiable English wording. It limits natural paraphrasing and can still show the wrong rule, miss an exception, or ask an unnecessary clarification. The original GPA formula is selectable, and the flattened worked example following it is excluded in its page 10 formula section. The existing calculator accepts explicit grade points and credits.

A clarification can contain one short question. Conversation history includes the question and the student's reply. The provider decides when two interpretations change the answer. The source-text guarantee applies to policy answer selections. Clarifying questions still need behavioral review.

Run `zsh evaluate-hybrid.command --live --smoke` for five frozen conversations covering GPA calculation and viewing, registration, student passes and library fees. Six turns are expected. The capture is versioned and private. Check each turn against the source for relevance, completeness, unnecessary clarification and omitted conditions. Local regression tests use real retrieval and scripted selection to check source integrity and follow-up history. Live results require a separate review.

## Whole-handbook backend review

The [page audit](../outputs/evaluation/hybrid-v3/handbook-page-audit.md) covers all 59 PDF pages. Six contain the cover, contents or section dividers. Across the other 53 pages, 52 page-and-anchor probes reached selectable evidence. These development probes exercise local retrieval through prompt packing. The sole missing target was page 57. Its exit-form rule applies when graduating or withdrawing; the probe asked about moving out more generally. A useful response should resolve the reason for departure before applying that rule.

The live smoke exercised six turns across five conversations. Broader acceptance should use student questions spanning academic rules, registration and assessment, student passes, finance, discipline, accommodation and declarations. Include ambiguous wording, negative cases, follow-ups, conflicting rules and multi-page conditions. Review actual responses against the complete applicable passage. Prioritize the English competency chart on page 17, refund and payment tables on pages 29–31 and the disciplinary tables on pages 47–50 for visual source validation before relying on numerical or row-specific answers.

After this answer review, connect the accepted chat path to the backend API and verify authentication, ownership, persistence, quotas, feedback and university-request handling through endpoints before starting the interface.

## Reviewed table search and follow-ups, 8 November 2026

The hybrid index now loads 98 additional source-linked entries from the reviewed edition: 48 language test mappings, five payment rows, three refund provisions and 42 disciplinary rows. Each entry has its own searchable wording, source page and selectable key. The rows participate in keyword search, semantic retrieval and cross-encoder reranking. The supplementary manifest binds the PDF, the rows and their embedding file by checksum. The offline builder is `work/build-reviewed-tables.py`.

The registration window on page 7 and change-of-registration charges on page 34 enter the evidence together when either section is retrieved. Rendering a selected fee provision includes the available window. Current/new student refund tables and the competing general provision are grouped. When a percentage table is selected, the response includes the available discretionary provision and directs individual cases to the university for confirmation.

Full-sentence updates can retain the previous retrieval subject. The selector receives instructions to identify what changed and select the applicable condition. For a follow-up about credits, the application adds a reviewed explanation of weighting when the selected source includes the cumulative credit formula. Support for other open-ended follow-ups still depends on the selected evidence and the live model.

These changes have local retrieval and conversation regression coverage. The previous eight-section live report describes an earlier candidate. Real student usage and general answer accuracy have not been measured for this revision.

## November 8 acceptance batch

The assistant now distinguishes submitting a form from changing a subject after submission, explains the relative weight of two stated semester credit loads, and identifies requests that require access to a student's balance or passport status. A refund guarantee question receives a direct first sentence when the model selects the relevant percentage table and the corresponding discretionary provision is present. The model's selection schema enumerates only the passage keys actually packed for the current request.

The interactive transport holds the prepared question for one short local quota wait of up to 65 seconds. It submits the same prepared payload after the local reservation becomes available. A provider rejection or network failure is still reported to the user. No duplicate HTTP request is made on the basis of a provider error.

Run the fixed eight-conversation, nine-turn suite with `zsh ./evaluate-hybrid.command --live --acceptance`. The fixture in `data/evaluation/handbook-acceptance-nov8.json` defines the expected conditions before capture. Classify incorrect charges, eligibility decisions or personal status assertions as material errors. Record verbosity and presentation issues separately. The private capture is versioned by runtime and fixture. Local regression results alone cannot establish a live pass.
