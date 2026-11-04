# Handbook retrieval v2 and interactive local trial

Implemented on 30 October 2026 with the user's approval for paraphrase improvements,
new tests, documentation and a local interactive terminal trial.

## Changes

The source knowledge remains `handbook-v1`: the same 26 reviewed cards and exact
page quotations. Retrieval is now identified as `handbook-retrieval-v2` in responses.
No source facts, classifier, training data or frozen split were changed.

`answering.py` normalizes common synonyms and word inflections with the existing
NLTK Porter stemmer, accepts common English typographic punctuation and includes
additional reviewed question formulations in `retrieval_v2.json`. All meaningful
query tokens must still belong to the candidate's reviewed vocabulary; topic,
similarity and ambiguity gates remain. Unknown details such as visa-renewal fees
must not be supplied from an unrelated answer. Stemming is used only for retrieval,
not for changing source quotations or response text.

The 36 previously observed v1 evaluation cases are explicitly development evidence
for v2. They now match all expected routes, but this is not an independent result.
The original implementation is preserved byte-for-byte in `answering_v1.py`; the
v1 evaluation script now imports that module for reproducibility. Old evaluation
files and their original fingerprints are retained as history.

## Fresh checks

The 36 cases in `backend/tests/fixtures/handbook-v2-evaluation.json` were authored
after the changes. No code was tuned after seeing these results. These remain
same-developer-authored cases, not an independent external or production benchmark.

| Measure | Result |
| --- | ---: |
| v1 expected routes on this same fresh set | 22 / 36 |
| v2 expected routes | 30 / 36 (83.3%) |
| Supported-answer cases | 19 |
| Supported answers returned | 15 / 19 |
| Missed reviewed topics, including clarification/conflict cases | 6 |
| Incorrect affirmative-answer routes observed | 0 |
| Citation mismatches observed | 0 |

See `outputs/answering/handbook-v2/evaluation.json` for outputs and fingerprints.
All 88 regression tests passed, including a real terminal subprocess with a question
and `/exit`, existing HTTP checks, and preservation/source tests. Ruff passed.

Remaining misses include some withdrawal, probation, card-replacement and hostel
phrasing. Vocabulary coverage is still restrictive. This is not human-level general
conversation, a guarantee of accuracy, or evidence of current policy applicability.
The 26-topic coverage and existing factual limitations remain unchanged. Queries
with personal numbers, unsupported reasons, current policy requests, unrelated
topics or unsupported language still abstain. Each question is independent.

## Try it

Double-click `try-handbook.command` in the project folder. Alternatively, run from
the project root in VS Code's terminal:

```bash
./try-handbook.command
```

Type an English question, for example `When do I need to renew a student pass?`.
The tool prints the response status, reviewed answer, source filename, PDF page(s),
and source-version notice. Type `/exit` to quit. It does not save your questions.
This is the actual backend answer function, not a simulated conversation.

No frontend, new cloud deployment, external model service or dependency installation
was performed. Vercel still serves the previous classification-only preview.
