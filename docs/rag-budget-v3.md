# Budget RAG preview v3

Updated 4 November 2026. This revision supersedes the three-call/full-page experimental runtime. The user's reported Groq account limits are 8,000 TPM, 200,000 TPD, 30 RPM and 1,000 RPD for GPT-OSS 120B. A live 429 is recorded; the precise exhausted limit was not established.

## Current behavior

- Exact standalone greetings/thanks are answered locally with zero provider calls and without initializing retrieval or credentials. A greeting with a substantive question does not take this shortcut.
- Retrieval runs locally over the existing handbook passage index. Short replies additionally search recent user questions and a pending clarification question.
- One Groq request generates an answer and is instructed to check its claims internally. The separate LLM planner, full-page catalogue request and second review call are removed from the active path. The full-page reader remains available as an experimental module, not the current runtime.
- Compact history and whole retrieved passages fit a 4,800-byte serialized-message ceiling. Passages are omitted rather than truncated when they do not fit. Sources/page numbers still resolve to original text in code.
- The transport reserves request-body UTF-8 bytes plus the output allowance and 256 overhead units against a conservative 7,400-unit rolling 60-second local budget. This is deliberately conservative accounting, not actual tokenizer measurement or a guarantee of provider admission. Generation reserves up to 1,536 output tokens.
- If the local budget is full, no network call is made and a wait duration is shown. The user retries after that duration; there is no blocking sleep or automatic network retry.
- For HTTP 429, numeric/date Retry-After is parsed safely and a local cooldown is applied. Without that header, the message says the actual retry time is unknown and applies a 60-second local pause. This does not imply a daily quota resets in one minute.
- Context clearing does not reset the client budget or the 20-attempt session ceiling. No automatic paid fallback is configured.

## Limits

Accounting is per client/process, not shared across terminals, restarts, users or other account usage. Groq's organization limits remain authoritative. Daily usage and billing plan are not inspected; no claim of a hard account-wide zero-spend safeguard is made. Keep the account on Free.

Removing the separate review call reduces cost, but also removes that independent invocation as a quality gate. Citation identity does not prove semantic support. Shorter evidence can omit qualifications. Known live unsupported-fee and visa errors remain acceptance cases; offline test success is not conversational accuracy. No classification model, split or original handbook was changed.

## Verification

All **209 local tests passed**. Tests cover no-call greetings, one-call handbook flow, prompt bounds, pending-context preservation, malformed responses, source IDs, local budget expiry and safe retry cooldown. The previously known exam-payment retrieval test also passes.

A real local retrieval diagnostic with a fake provider measured:

| Input | Provider calls | Serialized prompt bytes | Important evidence retained |
| --- | --- | --- | --- |
| hey | 0 | 0 | Not applicable |
| when i need to renew my visa? | 1 | 4,654 | PDF page 18 |
| how much i need to pay to join the final exam ? | 1 | 4,474 | PDF page 37 |

See `outputs/answering/rag-v1/budget-diagnostic.json`. No live API requests were made by the agent. Recheck actual quota behavior and answer correctness from the user's key-bearing terminal after the rate limit clears.

```zsh
zsh "/Users/bandarkhaled/Documents/University Student Assistant/try-rag.command"
```

Exit the old preview first. The banner must say `budget RAG preview v3`. Start with a greeting, then one handbook question; respect any displayed wait. `/sources` shows source evidence. This revision has not been pushed or deployed.

Official header semantics: [Groq rate limits](https://console.groq.com/docs/rate-limits), checked 4 November 2026.

## User trial and next steps — 5 November 2026

The user supplied a real budget-v3 terminal transcript. A local greeting succeeded. Visa renewal and CGPA calculation produced cited answers. Add/drop produced a cited answer whose policy details still require source review. These are observed responses, not independently verified accuracy results. Local pacing rejected immediate follow-ups with 33-second and 2-second wait messages; these were local guard decisions, not fresh Groq 429 responses.

Open failures: “how can i know my cgpa” triggered schema validation failure, whereas a more explicit calculation question produced an answer. “how can i see my GPA” produced an unhelpful clarification. Earlier live exam-payment claims remain acceptance regressions; the latest transcript does not establish their repair.

Next backend work: handle model response-shape variation safely without accepting unsupported content; distinguish calculating a GPA from locating its display; review actual claims, qualifications and citations across all handbook domains; freeze and evaluate broader multi-turn acceptance conversations; refine conservative pacing using available provider usage/header evidence. Do not equate 209 passing engineering tests with conversational accuracy.

After answer acceptance, complete authentication, persistent conversations, ownership, account/project quotas, feedback and the reviewed university-request workflow. Frontend remains last, followed by complete hosting acceptance and assessment report/presentation evidence. Preserve classical assessed models and frozen data.

The user authorized uploading the current work to the existing private GitHub repository on 5 November. This is source backup, not public chat release or deployment approval. Credential files, environments, model caches and private submissions remain excluded.
