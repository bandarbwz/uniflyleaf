# Conversation candidate v2

**Live smoke result: not accepted.** The first three conversations (four turns) produced three unavailable outputs and one flawed answer. See [smoke review](../outputs/evaluation/candidate-v2/live-smoke-review.md) and [next proposal](retrieval-recovery-plan.md). Do not run the full evaluation unchanged. Commands below describe the preserved experimental version, not a recommended next action.

Implemented locally on 5–6 November 2026 under the user's approval. The baseline v4 runtime and its frozen 30-conversation / 50-turn comparison suite remain unchanged. This candidate is not a deployed or accepted replacement.

## Architecture

`question + bounded history → LLM goal/facts/search plan → source-section retrieval → cited draft → separate LLM source review → locally resolved citations`

- `data/knowledge/rag-v2/`: 196 traceable source units, including section excerpts and five programme-specific grading tables. The original PDF, knowledge bundle, quotations and offsets are hash-checked. Page-9 column/status interpretation was checked visually. Metadata marks source conflicts and scope, rather than silently choosing a rule.
- `backend/src/university_api/evidence_v2.py`: stemmed word and character TF-IDF retrieval over source units, using the LLM's English query reformulation plus original wording. It does not train or replace the assessed classifiers. This candidate does not use the local MiniLM encoder; a later comparison can measure whether semantic retrieval adds value.
- `backend/src/university_api/conversation_v2.py`: explicit goal, up to four user facts with quotation provenance, unresolved detail and bounded recent history. Interpretation is performed by the LLM rather than a growing list of question-specific branches. Corrections are passed to interpretation; factual slot accuracy still depends on the model and live testing.
- The generator can request one additional evidence search. Source assertions, including those in clarifications, must be claims with supplied source IDs. The renderer determines pages and quotations from local source records.
- A separate model request checks every claim and the uncited conversational message against evidence and goal. Rejected output is withheld. This is the same provider/model in a separate call, not an independent expert or a proof of truth; correlated errors remain possible.
- `try-rag-v2.command`: opt-in local preview. `try-rag.command` continues to run the old baseline.
- `work/evaluate-conversation-v2.py` and `evaluate-rag-v2.command`: run the unchanged comparison fixture into a separate result file, capture prompts/completions/usage without credentials, and checkpoint individual stages so completed calls are not repeated after an interruption.

## Free-budget behavior

Normally three provider requests per substantive turn (interpret, draft, review); at most four with one additional search. A second request to search again ends in a bounded abstention. Greetings are handled locally. There is an 80-attempt ceiling per conversation; clearing context does not reset it.

The existing conservative 7,400-unit rolling request budget remains in force. The new wrapper accounts for schema, UTF-8 body, output allocation and overhead before waiting. It waits in short interruptible intervals before an unsent request. HTTP errors and rate-limit failures are not automatically retried. `/continue` resumes a pending terminal question; the evaluation command resumes saved stage state after rerunning.

This is a quality experiment with a latency tradeoff. A turn may take roughly two or more minutes when each stage exhausts the conservative minute budget. A 50-turn comparison may require 150–200 calls and several hours; the account's daily token allowance may require continuation on another day. These are estimates, not a service guarantee. No paid provider, automatic paid fallback, new account or deployment was enabled.

## Validation and acceptance

Final local validation: 245 tests passed (including 24 candidate tests); Ruff and diff whitespace checks passed. Baseline runtime hashes, fixture hash and live-capture hash were independently rechecked and unchanged.

Local tests cover actual source retrieval, table scope/conflicts, unknown citations, model-review rejection, user-fact quotation provenance, corrected goal propagation, stage resume, request pacing, limits and evaluation checkpoint recovery. Fake model outputs exercise control flow only; they do not demonstrate that Groq will interpret or answer correctly.

The offline 50-turn run uses deliberately labelled placeholder responses. It is not a quality score. The small live capture has now been reviewed and failed acceptance. No full candidate capture or demonstrated improvement is available.

First capture a small live smoke sample in the key-bearing terminal:

```zsh
zsh "/Users/bandarkhaled/Documents/University Student Assistant/evaluate-rag-v2.command" --live --limit 3
```

This starts with the first three frozen conversations (four turns). After examining format, evidence, actual token use and latency, continue the same capture with:

```zsh
zsh "/Users/bandarkhaled/Documents/University Student Assistant/evaluate-rag-v2.command" --live
```

Existing completed turns are skipped; run only one evaluation process at a time. Keep the Mac awake. Do not modify candidate runtime or source files during live capture; the evaluation identity prevents resuming a different version accidentally.

For an interactive trial:

```zsh
zsh "/Users/bandarkhaled/Documents/University Student Assistant/try-rag-v2.command"
```

## Remaining limitations

1. The handbook contains genuine contradictions; current policy applicability is not verified.
2. Section extraction does not fully reconstruct every complex table or image. Large units can be omitted by the prompt budget; warnings identify unreviewed table layouts.
3. Lexical retrieval relies on useful model reformulation; it may still miss evidence. Re-search is bounded and not exhaustive.
4. The model may interpret facts/corrections incorrectly despite quotation provenance. The review model can share the generator's mistakes.
5. Natural-language arithmetic is not a deterministic calculator. Numerical examples still require source review; no arbitrary calculation accuracy claim is made.
6. This is an English-first evaluation. Arabic instructions to the user do not establish multilingual assistant accuracy.
7. Terminal state is memory-only. Evaluation checkpoints intentionally retain scripted test content in ignored `.local/`; no account access or production persistence is provided.

Next: await approval of the retrieval recovery plan; preserve this failed candidate for comparison. Only then consider backend answer acceptance and remaining authentication, persistence, quotas, feedback, university requests and frontend work.
