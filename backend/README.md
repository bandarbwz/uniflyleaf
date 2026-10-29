# Application backend

The initial classification-only API is implemented and verified locally and on a
protected Vercel Hobby staging deployment. See [hosting evidence](../docs/hosting-feasibility-v1.md).

- `src/university_api/service.py`: trusted v3 model loading, integrity checks and inference.
- `src/university_api/transport.py`: bounded HTTP JSON validation and responses.
- `tests/`: transport and failure-handling checks.
- `vercel/`: templates copied into a minimal deployment directory by
  `work/prepare-hosting-bundle.py`. Do not deploy this template directory directly.

All code comments and documentation are in English. The API does not yet answer
from the handbook; `answer` remains null. Authentication, persistence, quotas,
feedback and full chat behavior are still planned. Keep all frontend work last.
