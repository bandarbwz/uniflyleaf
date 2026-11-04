# Structured question understanding v4

Implemented locally with user approval on 30 October 2026. The live facade now uses `answering_v4.py`; v1–v3 implementations and observed evaluation histories are preserved.

## Scope and architecture

`understanding.py` separates conservative text normalization and intent/grade extraction from factual answering. It retains original text internally and preserves numbers, grade signs and negation. A bounded vocabulary corrects common semester/tuition/subject spellings; “mush” is corrected only in “how mush”. This is not general-purpose spelling correction or LLM-level language understanding.

`answering_v4.py` reuses the v3 source-checked retrieval engine. Its explicit routes are tuition amount, grade lookup (including letter-before-grade word order), and generic subject passing requirements. Other topics retain the existing hybrid retrieval and its limitations. Response metadata includes the selected intent; missing programme context and unavailable source amounts have distinct reasons. The existing classifier, frozen splits, source documents and knowledge bundle have not been modified. No API subscription, model download or installation was added.

## Observed behavior

| Input | Behavior |
| --- | --- |
| `how mush i need to pay per semaster ?` | Recognizes tuition amount; explains the missing exact programme price and directs the student to the Bursary/offer-letter fee structure, citing pages 28–29 |
| `how much A grade ?` | Answers 4.00 grade points, citing pages 9–10 |
| `how mush i need a grade to pass the sub ?` | Requests the programme, then uses the appropriate table after the reply |

Programme minima come from the explicit Pass rows on page 9. General undergraduate D/40 is scoped to the general table, not the separate engineering/nursing and architectural-design tables. Those tables start at C/50 and conflict with page 10's general D statement; the response discloses the conflict and asks for School confirmation. Master's coursework starts at B/60 and DBA/EdD at B/70. Explicit research requests do not inherit coursework thresholds. The source's present-day applicability remains unverified.

Tuition amount remains `unsupported` because the exact price is absent, although the question itself is understood. Asking for a programme would not manufacture the missing fee structure. The new response explains this and provides the relevant next step rather than a generic failure.

## Verification and limits

All 160 backend/NLP tests passed, including 30 new cases covering the user's three questions, alternative word order, typo handling, programme follow-ups, source conflicts, absent amounts, out-of-range marks and special requests. The existing 84-case audit is reused only as regression evidence: 78 expected routes, zero incorrect affirmative routes observed, zero citation mismatches; its six known mismatches remain. It is not a fresh benchmark and does not establish arbitrary-question accuracy. See `outputs/answering/handbook-v4/` for recorded responses and fingerprints. Ruff checks passed after style corrections.

The terminal and HTTP facade share the same interpreter. Local per-session context remains limited; the HTTP endpoint is stateless. Real terminal smoke checks cover the original questions and a programme reply. No GitHub push or Vercel deployment was performed. Further independent student-authored testing is needed before public acceptance; no zero-error guarantee is made.

## Run

Exit an old session with `/exit`, then launch:

```sh
zsh "/Users/bandarkhaled/Documents/University Student Assistant/try-handbook.command"
```

The banner should say `local preview v4`. Ask in English; `/new` resets context and `/sources` shows the exact quoted evidence. The local encoder may still print a harmless loading message on its first semantic query.
