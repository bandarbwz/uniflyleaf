# Candidate v2 live smoke review

Decision: **not accepted**. Three conversations / four turns were captured; this is not a complete comparison. Three outputs were unavailable and one was an answer. Status counts are not accuracy.

- `gpa_ambiguity`, turn 1: unnecessary university/portal clarification; City is already the fixed product context. Retrieved evidence omitted the calculation rule. Reviewer rejected the draft.
- `gpa_ambiguity`, turn 2: user clarified calculation; the system asked for grading/credit rules rather than retrieving page 10. Scholarship/transcript/credit-definition material reached the model. Reviewer rejected the draft.
- `gpa_location`: unrelated hostel and conduct excerpts reached the model; a bounded abstention was rejected as not addressing the goal, producing a generic unavailable response.
- `add_drop`: correct page-34 material was supplied, but the response conflated withdrawal with add/drop, asserted an unsupported conflict with the deadline definition, leaked internal source IDs and included a policy statement outside the cited-claims list. The model reviewer nevertheless approved it. Pages 7 and 34 must distinguish the two processes; the documented withdrawal conflict concerns pages 7 versus 11/13 instead.

The repeated waits arose from the conservative multi-call pipeline. No claim is made that more review calls improve correctness. The full candidate capture should not be continued unchanged. Preserve this sample and implement the next proposal only after approval.

The JSON companion pins the private raw capture hash. Raw traces and credentials are not published. Review is assistant-assisted, not independent human acceptance.
