# UniFlyleaf | Source-grounded university student support

UniFlyleaf is a university-facing knowledge platform with a student assistant and an administrative workspace. It was developed as a team natural-language processing project and extended into a university pilot. Treat the student assistant as a source-navigation aid, not as the final authority on a university decision.

## The problem

Students need to find current rules spread across handbooks, instructions, and visual notices. Universities need to update those rules and control which cohorts can see them without changing the application code for each publication.

## What was built

- A student workspace with private conversations, follow-up handling, source citations, and access to the original PDF page or notice image where permitted.
- A university workspace for knowledge management, academic scope, student management, announcements, branding, questions analytics and audit history. Its actions are role-gated.
- A Python retrieval backend and a browser interface built with React, TypeScript, and JavaScript. Supabase provides authentication, PostgreSQL, and scope enforcement. The frontend is hosted on Vercel and the backend on Render.
- A publication workflow for PDF, image and text resources, including reviewed OCR, conflict checks, versioning and auditable publication. Published content enters the eligible knowledge corpus without a code rollout.
- An assessed NLP baseline using grouped train/test separation, TF-IDF, and linear classifiers, separate from the source-grounded production assistant.

## Evaluation

The saved assessed TF-IDF baseline correctly classified 166 of 214 held-out inquiries across 18 categories (77.57% accuracy, 76.38% macro F1). Both metrics measure **inquiry classification**, not the accuracy of answers produced by the assistant. The evaluation split uses whole semantic groups to reduce leakage. Later experiments on that observed split are exploratory.

In a November 30, 2026 pilot check, the live assistant retained context for an authorized image-based contact lookup and a handbook follow-up about credit load. The credit-load follow-up cited PDF page 7. Some other questions did not produce a verified answer. The project makes no claim of universal coverage, a production uptime SLA, or independent answer accuracy.

## Suggested CV copy

**UniFlyleaf | University student support and knowledge platform**

*Python, TypeScript, React, PostgreSQL, Supabase, Vercel, Render*

- Co-developed a university knowledge platform that gives students source-cited answers and lets staff publish handbooks, notices, and instructions with cohort-based access controls.
- Implemented hybrid retrieval, conversation follow-ups, and a source viewer that opens authorized PDF pages and original notice images.
- Evaluated an 18-category NLP baseline with a grouped 214-question holdout, achieving 77.57% classification accuracy and 76.38% macro F1.

Use only bullets reflecting your actual contributions. Demo with a student account or a recorded walkthrough. Do not publish owner credentials, student evidence, or private university documents in a CV or public repository.

- [Product landing page](https://uniflyleaf.vercel.app/landing/)
- [Assessed NLP evaluation](nlp-results-v1.md)
