# Handbook answering v3

Completed locally on 30 October 2026 under the user's approval to improve handbook coverage, natural wording, source-grounded responses, useful refusals and testing. This supersedes the v2 runtime; previous implementation and evaluation files remain historical evidence. It is not a public deployment or complete application backend.

## What changed

The live `answering.py` facade now imports `answering_v3.py`. The engine retrieves reviewed answer text using a pinned local MiniLM encoder and character TF-IDF, then applies relevance, requested-detail and ambiguity checks. It does not generate new university policies or call a paid generative API. The assessed classification models, frozen splits and their reported accuracy are unchanged.

The knowledge bundle contains 168 answer cards, maps all 167 reviewed dataset families and records a disposition for all 59 PDF pages. Pages 1–4, 27 and 42 are front matter or dividers; the other pages have at least one associated card. This is a source-coverage audit, **not proof that every sentence or possible question is answered**. There are 1,169 retrieval formulations, including the existing reviewed dataset questions and added formulations. All existing dataset questions used here are observed retrieval examples, not independent answer-evaluation cases.

The manual source review is an agent-produced review against the supplied PDF, not lecturer, university or independent human approval. Source files are preserved. Full-page evidence includes exact quotes, PDF page numbers, source version, hash and offsets. The terminal shows concise references; `/sources` shows the underlying quotations. A matching citation demonstrates source integrity, not by itself the relevance or truth of an answer.

## Components

| File | Responsibility |
| --- | --- |
| `data/knowledge/handbook-v3-review.tsv` | Reviewed family answers, limitations and next steps |
| `data/knowledge/handbook-v3-extra.tsv` | Additional handbook topics beyond dataset families |
| `work/build-handbook-v3.py` | Reproducible source extraction, grade tables and coverage mapping |
| `work/build-retrieval-v3.py` | Offline question-embedding index |
| `backend/src/university_api/semantic_v3.py` | Local encoder integrity checks and serialized CPU inference |
| `backend/src/university_api/answering_v3.py` | Retrieval, structured grade lookup, referrals and limited session context |
| `backend/src/university_api/chat.py` | Interactive local terminal preview |
| `backend/src/university_api/answer_transport.py` | Existing bounded local HTTP answer transport |

Code comments explain the principal steps and safety decisions. No packages were installed and no model downloads were required for this phase; the existing semantic environment and pinned encoder are reused.

## Retrieval and grade behavior

Retrieval uses 80% semantic similarity and 20% character similarity, taking the best formulation per card. A strong semantic match permits fewer literal word overlaps; weaker matches need stronger lexical evidence. Exact thresholds are explicit in `answering_v3.py`. Close competing topics request clarification except for reviewed explicit facets such as APEL nationality, add/drop timing, examination writing and student-pass responsibility. Scores are similarities, not calibrated answer probabilities.

Grade lookup preserves `A-`, `B+` and other signs, uses programme-specific page 9 tables, and distinguishes an English article from grade A. For example, `how much gpa for A-?` gives 3.67 grade points and explains that a subject grade point is not the whole semester GPA. Numeric marks outside 0–100 and unspecified rounding are rejected. Missing programme context prompts clarification. The architectural-design table's duplicate B+ entries and other source conflicts are not silently repaired.

The terminal keeps short context per session for grade/programme replies and limited procedure follow-ups. `/new` clears it. No conversation is saved to disk or shared globally. The HTTP endpoint remains stateless. Arbitrary long conversations and non-English questions are not validated. Inputs are limited to 4,000 characters and 256 encoder wordpieces; overly long questions must be shortened.

Nonanswers give a next step when a relevant office or procedure is established. Missing fee amounts, document lists, current rules and individual approvals are not invented. A referral's citation supports the referral or related procedure, not the missing answer. Exact current staff, banking and emergency-contact details are not claimed from the undated or unverified supplied references.

## Evaluation and verification

The 84-case broad audit is authored by the same developer and is not an independent external benchmark. Preserve every result. After the initial outcomes were inspected, the cases became regression/development evidence. Do not call the final percentage unseen accuracy or the classifier's accuracy.

| Measure | Initial audit | Final regression audit |
| --- | ---: | ---: |
| Expected status and card route | 57/84 | 78/84 |
| Affirmative answers | 46 | 63 |
| Incorrect affirmative routes in this sample | 2 | 0 |
| Citation text mismatches | 0 | 0 |
| Nonanswers with next steps | 38/38 | 21/21 |

Evidence is saved under `outputs/answering/handbook-v3/`: `evaluation-initial.json`, `evaluation-regression.json` and `evaluation-final.json`. Each records actual responses and implementation/data fingerprints. The initial failures exposed grade/article parsing and examination-start routing errors; those were fixed and added to regression tests. Coverage gating was also improved for natural phrasing. No assurance of zero future errors follows from these results.

The six remaining route mismatches are preserved: computing entry requirements, missed-registration penalty, a written withdrawal request, the exact IEP fee, a move-out form without explicit hostel context, and guaranteed refund approval. All are nonanswers; some refer to a relevant broader office rather than the expected specific card. These are known usability limits, not silently counted as successes.

Verification completed:

- 130 backend/NLP tests passed, including real local HTTP transport tests, independent source extraction, grade distinctions, missing-information referrals, session isolation and preserved historical versions.
- Ruff checks passed for the new implementation, builders, evaluation script and tests.
- Rebuilding knowledge in a temporary directory reproduced `knowledge.json`, `manifest.json` and `coverage.json` byte for byte.
- The five original reference hashes match their preserved values; no tracked changes affect ML sources, frozen data/review/splits, model configurations or original references.
- The actual terminal launcher was exercised with the original A- question, B-/bachelor follow-ups, student-pass renewal and a missing-document question.

## Local trial

Exit any already-running older preview with `/exit`, then run this in a new terminal prompt:

```sh
zsh "/Users/bandarkhaled/Documents/University Student Assistant/try-handbook.command"
```

Ask in English. The first semantic query loads the local encoder and can take a few seconds. Try `how much gpa for A-?`, then `and B-?`, then `bachelor`. Use `/new` before changing context if needed, `/sources` for exact evidence, and `/exit` to stop.

The local HTTP server remains available through `python -m university_api.serve_answers` in the documented environment. The Vercel staging deployment still serves classification only. This phase did not push to GitHub or deploy. Authentication, persistence, quotas, feedback endpoints, public deployment acceptance, final frontend and assessment report/presentation work remain separate tasks.

## Source limitations

The supplied handbook is version v5.10122025; current applicability remains unverified. It has conflicting withdrawal, deferment, refund, grade/pass, appeal and fine provisions. The engine preserves scope differences or asks for official confirmation rather than manufacturing one universal rule. Programme-specific requirements and live administrative decisions can require the relevant university office even when the handbook describes the general procedure. Natural-language retrieval can still miss topics or choose an unsuitable card; broader independent testing remains necessary before public release.
