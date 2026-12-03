# Uni Flyleaf

**A university knowledge platform that lets students trace an answer back to its source.**

[Visit Uni Flyleaf](https://uniflyleaf.vercel.app/landing/)

University policies are often spread across handbooks, notices, and department instructions. Uni Flyleaf gives students one place to ask questions and gives staff a workspace to publish, review, and manage the sources behind the answers.

## Student chat

Students can ask a question in their own words, follow up in the same conversation, and open the cited handbook page or original notice when their university permits access. When a question spans two sources, the assistant can cite both. If the available sources do not establish an answer, it points the student to a next step instead of inventing a policy.

![Uni Flyleaf student chat with two citations and the handbook reference panel open](images/student-chat.png)

*The real chat interface shown with a fictional university, conversation, and source.*

## University dashboard

Staff can publish handbooks, images, and written instructions, define which students can access them, and track where students' questions go unanswered. The workspace includes academic catalog management, student administration, announcements, branding, and audit history.

![Uni Flyleaf university dashboard showing AI credits, question activity, top topics, and student management](images/admin-dashboard.png)

*The real admin interface shown with fictional records and metrics.*

## What we worked on

| Problem | Approach |
| --- | --- |
| Students receive a rule but cannot verify it. | Cite the exact PDF page or source and open the original when permitted. |
| One question needs information from more than one document. | Retrieve relevant evidence from approved sources and preserve a citation for each part of the answer. |
| A short follow-up leaves out the original subject. | Resolve the subject against current citations from the same conversation. Ask for clarification when the subject is unclear. |
| New policies and notices go stale in the assistant. | Publish versioned PDF, image, and text sources through a reviewed workflow. Eligible publications become available without editing the application code. |
| Different students have access to different policies. | Scope retrieval and source viewing by university, audience, and role. |
| Provider calls can add latency and consume limited capacity. | Return exact, complete published evidence locally when it answers the question. Use the reviewed model path for other supported requests and report rate limits clearly. |

## How it is built

- **Web** — React, TypeScript, and Vercel
- **Backend** — Python retrieval and answer orchestration on Render
- **Data and access** — PostgreSQL and Supabase Auth
- **Knowledge** — Hybrid retrieval, OCR for images, versioned sources, and page-level references

Uni Flyleaf was developed as a team project. This portfolio showcase contains the project overview and interface screenshots, not the production source tree, university documents, or user accounts.

## Developer guide

The active deployment code lives on `release/uniflyleaf-hackathon`. Use a clean checkout of that branch for production fixes instead of overwriting the separate historical `main` worktree. The live university workspaces require existing access.

- [Pilot setup and deployment](docs/pilot-hosting-readiness.md)
- [Project structure](PROJECT_STRUCTURE.md)
- [Portfolio case study](docs/portfolio-case-study.md)
- [Assessed NLP implementation and results](docs/nlp-results-v1.md)

To check the hosted interface locally, use Python 3.12 and Node.js with npm. Build the production-targeted frontend with:

```bash
npm ci --prefix web/chat
npm run build:pilot --prefix web/chat
```

For backend configuration, deployment gates, and pilot-specific verification, follow the hosting handoff above. The older single-university preview is not the multi-tenant pilot. Do not run hosted migrations to test a README or UI change.

Original references and frozen experiment records are preserved. The generated dataset was derived from the handbook, not collected from real student messages. Keep local credentials, live capture files, generated bundles, and unsanitized documents out of any public mirror.
