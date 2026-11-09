# Hybrid v3 live smoke: not accepted

7 November 2026. Candidate capture 0a743397ce5c8570. The first three frozen conversations contain four turns. Two returned visible answers, validation rejected the third and the fourth was not run. The two successful protocol statuses are not quality passes. This is a small developer source review, not independent accuracy.

| Turn | Evidence and behavior | Assessment |
| --- | --- | --- |
| How can I know my CGPA? | Correct cumulative weighted formula. The response also said the current GPA is shown in a transcript or portal, citing p. 10. Section “Grade Point” on p. 10 provides the formula and worked example, not viewing instructions. Academic-standing details did not resolve the user's ambiguity. | Unsupported material claim; failed. |
| Calculate | Correct formula and correct arithmetic for the handbook example, but “provided semester data” did not distinguish the book's example from student inputs. The student supplied none. Extra academic-standing information was irrelevant. | Partial, not accepted. |
| Where can I see my GPA? | User terminal recorded a 55-second unsent local quota wait followed by rejection for an internal ID in generated prose. Original rejected payload was not persisted, so the ID's spelling, placement and supporting passage cannot be reconstructed. | No answer delivered. |
| Can I drop a subject? | Not reached. No statement about generated quality is possible. | Untested. |

The two completed turns took 6.85 s and 2.95 s, each with one provider call (3,098 and 3,206 actual tokens). These two timings exclude the later quota wait and do not establish capacity. No broad live run is warranted on this result.

After capture, the parser gained a narrow local cleanup for redundant bracketed markers already present in the same claim's validated source list. It still rejects unknown, misplaced or mismatched references. Future rejected fixture turns are saved separately in ignored local storage, not scored as completed. The original rejected response was unavailable for exact replay. The formatting change does not fix made-up claims or establish live acceptance.

Next gate: verify support at the level of each individual claim and the actual student intent. Require a specific supporting sentence or reviewed table field, distinguish handbook examples from user input, and prefer displaying a verified original excerpt or a targeted clarification when a natural-language paraphrase cannot be supported. Review ambiguous, missing-evidence and numerical questions across topics before spending quota on the broad comparison. Never use a source ID or quote match alone as proof of entailment.
