# Student account features

The client sends a Supabase access token in the Authorization bearer header. The Python API accepts JSON. Supabase policies enforce ownership when accessing the tables directly as well.

| Method and endpoint | Body | Result |
| --- | --- | --- |
| GET /api/profile | Empty | Name, optional base64 photo and university |
| POST /api/profile | Required name. Optional photo and university | Updated profile. Omit the photo to keep it, send null to remove it. |
| POST /api/feedback | conversation_id and note | Receipt for feedback on the entire conversation |
| POST /api/university-requests | name and base64 handbook | Request ID and pending_review status |

The launch university is City University Malaysia. Profile photos accept JPEG or PNG up to 512 KiB and four million pixels. Notes accept up to 2,000 characters. A handbook upload accepts an unencrypted PDF with at least one page up to 5 MiB. A student signs in before submitting from the landing page. Postgres stores the file with its request in a single insert. The pilot retains the existing admission ceiling of 100 requests and 100 MiB of handbooks. Staff review requests separately before onboarding a university.

The frontend places the feedback action above the open conversation and the university request action on the landing page. The profile editor displays name, optional photo and university. The daily allowance is available separately through GET /api/quota.
