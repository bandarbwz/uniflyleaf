# Reviewed handbook knowledge v1

The JSON bundle preserves all 59 extracted pages and 26 explicitly reviewed cards.
Only the cards are eligible for runtime answers. The classification CSV has no
answer field and is not used as an answer source.

- `handbook-v1.json`: source identity, normalized page text, reviewed response text,
  retrieval examples, audience, limitation status and exact quotation offsets.
- `manifest.json`: bundle/source hashes and counts.
- Builder: `../../../work/build-handbook-v1.py`.
- Implementation and limits: `../../../docs/handbook-answering-v1.md`.

Review means comparison by the implementation agent with the supplied source; it
does not mean university approval or independent human review. Current policy
applicability is unverified. Do not silently update the source, patch extracted
policy text, or treat extraction of all pages as complete answer coverage.

The source document and v3 training/evaluation datasets remain immutable. The
source filename and PDF page must accompany any selected response. Announcements
are excluded from this version pending applicability review.
