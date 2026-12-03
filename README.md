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

Uni Flyleaf was developed as a team project. This repository contains the Pilot application source, database migrations, selected tests, and demo screenshots. It excludes university documents, student accounts, and the archived course-assignment corpus.


## Run the Pilot frontend

Use Node.js and npm. Run these commands from the repository root.

```sh
npm ci --prefix web/chat
npm run build:pilot --prefix web/chat
python3 -m http.server 8199 --bind 127.0.0.1 --directory web
```

Open `http://127.0.0.1:8199/landing/` for the landing page. The authenticated workspaces require a configured Supabase project and backend. They do not ship with sample logins or production data.

For the hosted backend, use Python 3.12, `requirements-render.txt`, `work/prepare-hybrid-v3.py`, and `python -m university_api.serve_chat --pilot-only` with `PYTHONPATH=backend/src`. Private publications and provider configuration must come from your own deployment. Use `supabase/migrations/` with a test project to rehearse schema changes. Never commit server secrets or private source files.
