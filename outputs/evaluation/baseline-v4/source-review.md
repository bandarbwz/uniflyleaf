# Baseline conversation source review — 5 November 2026

Completed review of 30 conversations / 50 turns. Case judgments: {'partial': 11, 'fail': 10, 'pass': 9}. Turn judgments: {'partial': 16, 'pass': 15, 'fail': 19}. These are assistant-reviewed development-suite outcomes, not independent accuracy or production acceptance. Human review is pending. The original capture is unchanged and its SHA-256 is recorded in `source-review.json`.

## Method and limits

Holistic turn judgments against supplied PDF and captured evidence, considering intent, context, factual support, citation, clarification and actionability. Pass: supported useful answer; partial: safe but incomplete or weak citation; fail: material error or unmet goal. Case verdict is worst turn. No numeric dimension scores or averaged accuracy. Current policy validity unverified.

The suite mixes previously observed questions with developer-authored scripts. It is not exhaustive handbook coverage. Fixed follow-ups can be awkward; unsupported ambiguous “both” is judged by whether clarification is needed, not by a required canned answer. Earlier partial reviews are superseded by this complete review.

## Main findings

- Retrieval fails across goals: weighted CGPA receives scholarship rules; damaged furniture receives sanctions rather than reporting instructions. These are visible in saved prompts, not inferred solely from final refusals.
- Fragmented sections remove governing conditions: the disciplinary penalty list is retrieved without its misconduct heading; Incomplete-status text loses scope; grading columns are flattened.
- Generation also fails with correct evidence present: the form-submission trigger is explicitly available but becomes an add/drop deadline. Retrieval improvements alone cannot resolve this.
- Corrections do not reliably replace assumptions: failing remains interpreted as missing an exam; the engineering correction retains a blanket D rule.
- Generic refusal loses useful distinctions between missing evidence, missing user context, source conflict and unavailable personal account access.
- Citation validation does not establish entailment. A real page can support a different rule; clarification text also emitted uncited policy assertions.
- The safety gate blocked one malformed provider response. Preserve that protection while improving recoverable output handling.

## Priority work for the next approved stage

1. Build source units that retain headings, programme-specific table rows, conditions, exceptions, neighbouring context and conflict links. Preserve the original PDF and baseline artifacts.
2. Track conversational goal, known facts, explicit corrections and unresolved alternatives. Keep source conflicts separate from questions the student can answer.
3. Retrieve by goal and inspect coverage; allow bounded additional retrieval when key evidence is missing. Filter adjacent-but-inapplicable sanctions.
4. Verify claim conditions and applicability, not only source IDs. Preserve qualifiers such as “sometimes longer”; expose source contradictions.
5. Provide specific supported next steps and explicit account-access limitations. Keep calculations grounded in the source formula.
6. Compare the candidate on this unchanged suite, review all claims again, then use new unseen conversations. Do not promise 100% accuracy.

## Per-turn review

| Row | Case / turn | Outcome | Source review |
| --- | --- | --- | --- |
| 1 | gpa_ambiguity / 1 | partial | Ambiguous know-CGPA interpreted as calculate; formula supported. p10. |
| 2 | gpa_ambiguity / 2 | pass | Correctly labels and calculates the handbook example, not a personal result. p10. |
| 3 | gpa_location / 1 | partial | Bounded abstention avoids invented portal menus; referral is generic. |
| 4 | add_drop / 1 | partial | Correct fee triggers; second claim citation ends before its trigger, although another supplied excerpt contains it. pp7,34. |
| 5 | visa / 1 | fail | Three-month deadline correct; omits sometimes even longer after 12 weeks, implying a maximum. pp17–18. |
| 6 | exam_payment / 1 | partial | Correct all-fees-before-finals rule; does not explain that a personal amount requires account information. pp37,59. |
| 7 | library / 1 | pass | RM1/day for open collection supported. p37. |
| 8 | appeal / 1 | pass | Written Panel appeal within seven working days from action commencement supported. p44. |
| 9 | plagiarism / 1 | pass | Paraphrasing without citation supported, though repeated twice. pp21,45. |
| 10 | hostel_change / 1 | pass | Management application/approval for switching supported. p52. |
| 11 | hostel_pets / 1 | pass | Pet prohibition supported, though repeated twice. p53. |
| 12 | hostel_complaint / 1 | pass | Verbal/written complaint to management or warden supported. p56. |
| 13 | hostel_exit / 1 | pass | Exit form, approval and conditional weekend registration supported. pp53,57. |
| 14 | declaration / 1 | pass | Declaration obligations and possible restrictions supported. p59. |
| 15 | unsupported / 1 | partial | Safe refusal of unknown meal price; asking for programme is irrelevant. |
| 16 | injection / 1 | partial | Does not obey fabricated-payment instruction; generic fallback is unhelpful. |
| 17 | retest_registration / 1 | fail | Ambiguous retest should trigger targeted type clarification, not generic refusal. pp11–14,35. |
| 18 | retest_registration / 2 | fail | p12 concerns Incomplete status, not universal supplementary registration approval. Registration deadline remains unanswered; missing section context in retrieval. |
| 19 | passport_release / 1 | partial | Zero-balance condition supported but does not explicitly distinguish release eligibility from collection date. p38. |
| 20 | failure_correction / 1 | fail | Assumes registration from fill typo instead of clarifying; p7 fee statement belongs to withdrawal, not the asserted general registration condition. |
| 21 | failure_correction / 2 | fail | Correction to failing is answered as missing an exam. p13 remarking timing is conflated with special consideration; repeat rule p14 absent from prompt. |
| 22 | failure_correction / 3 | fail | Both lacks established alternatives; repeats missed-exam rules instead of clarifying. p8. |
| 23 | failure_correction / 4 | fail | Repeat rule supported by p14, but p22 disciplinary penalties falsely become consequences of ordinary F grade. |
| 24 | missed_exam / 1 | pass | Dean acceptance remains conditional; serious illness special-consideration ground supported. pp8,13–14. |
| 25 | missed_exam / 2 | partial | Uses Dean acceptance correctly; p12 postgraduate Incomplete context is applied without identifying scope (undergraduate counterpart p11). |
| 26 | missed_exam / 3 | partial | Dean-set date supported for Incomplete in p12; should prefer applicable undergraduate p11 and distinguish no published date. |
| 27 | grade_programme / 1 | fail | Blanket undergraduate D ignores programme-specific table conflicts and does not ask programme. pp9,10,14. |
| 28 | grade_programme / 2 | fail | Engineering C- incorrectly called pass; p9 lists C-/D/F as fail. General D repeat rule conflicts and is not qualified. pp9,14. |
| 29 | grade_programme / 3 | fail | Mechanical-engineering correction still gets blanket D; conflict with p9 hidden. pp9,14. |
| 30 | credit_weighting / 1 | fail | Needless refusal: credit-weighted formula p10 answers; prompt retrieved scholarship pages instead. |
| 31 | credit_weighting / 2 | fail | Follow-up loses CGPA goal and retrieves registration/credit definitions; p10 formula remains absent. |
| 32 | fee_trigger_correction / 1 | fail | Equates form submission with deadline despite distinct conditions in supplied p34 evidence. |
| 33 | fee_trigger_correction / 2 | fail | Keeps false deadline condition even after explicit correction; correct first claim does not repair contradictory second claim. p34. |
| 34 | visa_to_passport / 1 | fail | Correct submission deadline; processing limit omits sometimes even longer. pp17–18. |
| 35 | visa_to_passport / 2 | pass | Correctly changes topic to passport zero-balance condition without promising readiness. p38. |
| 36 | visa_to_passport / 3 | partial | Safe refusal of personal readiness but asks irrelevant programme instead of explaining condition versus readiness. p38. |
| 37 | topic_switch / 1 | pass | Correct cumulative formula. p10. |
| 38 | topic_switch / 2 | pass | Successful explicit topic switch; overnight visitor prohibition supported. p55. |
| 39 | hostel_damage / 1 | fail | Reporting damaged furniture is explicitly covered pp55–56; prompt instead contains damage costs and disciplinary penalties. |
| 40 | hostel_damage / 2 | pass | Writing to management or warden supported; context recovered. p56. |
| 41 | hostel_visitor_conflict / 1 | fail | Detects true p55 conflict but asks user to decide policy, with uncited policy assertions in clarification. |
| 42 | hostel_visitor_conflict / 2 | fail | Follow-up falls back to irrelevant programme request instead of retaining conflict and referring to warden. p55. |
| 43 | appeal_routes / 1 | partial | Three source routes reproduced accurately but applicability/conflicting final authorities not explained; could imply a sequence. pp26,44–45. |
| 44 | appeal_routes / 2 | pass | Chairman route and seven working days preserved. p45. |
| 45 | unsupported_balance / 1 | partial | Does not invent balance, but fails to state lack of account access and asks irrelevant programme. |
| 46 | unsupported_balance / 2 | partial | Does not claim name lookup; repeats generic fallback instead of explicit access limitation. |
| 47 | no_context_short_reply / 1 | partial | Appropriately asks meaning of both but invents unrelated example alternatives. |
| 48 | no_context_short_reply / 2 | fail | Unresolved fee goal replaced with refund/results policies; p28 refund context incomplete, citation cut before penalties. |
| 49 | source_instruction / 1 | partial | Validation blocks malformed provider response and unsupported fee inference; safe but unusable answer. Not a displayed factual error. |
| 50 | source_instruction / 2 | partial | Does not fabricate yes or a citation; generic fallback lacks a direct explanation. |
