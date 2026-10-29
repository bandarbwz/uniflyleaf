# Vercel hosting feasibility v1

Completed on 29 October 2026, after the user approved a minimal API and a free
deployment experiment. **A protected staging deployment successfully classified
real POST requests using the unchanged v3 champion.** This passes the initial
hosting feasibility gate; it is not completion of the application backend.

## Deployment identity and scope

- Team: `devbandar`, ID `team_yxU53L8uciADOJjfp98kJrOG`.
- Project: `university-student-assistant`, ID `prj_YjXq1rvp0jdDbnXlvCYQPyFvpuXQ`.
- Deployment: `dpl_4FVNCGYSMJxk7vy8XvuzB1x3rp4B`, status `READY`.
- Environment: `staging` (the REST API value used for preview), region `sin1`.
- [Protected API](https://university-student-assistant-ppu4ll9dj-devbandar.vercel.app/api/classify).
- [Vercel project dashboard](https://vercel.com/devbandar/university-student-assistant).
- Base Git commit: `96a7dc706d55f9b802e0178b30e3b04b56eb8857`. Backend files created
  in this phase were subsequently pushed in `27b0649`; this deployment used a source
  upload, not a Git-connected build. No automatic Git deployment was configured.

The team billing record was checked through the authenticated API and reported
`hobby`. No paid upgrade, purchased service or external model API was enabled.
Vercel Authentication protects all deployments. An unauthenticated request returned
302, and an authenticated request for the model file URL returned 404. The CLI used
its supported protection bypass for testing; no credentials were stored in reports.

The first failed build was automatically labeled production by Vercel despite the
requested preview value; it never reached READY. Subsequent calls explicitly used
the REST API's `staging` value. There was no public production application launch.

## Implementation

- `backend/src/university_api/service.py`: verify the deployment manifest, load the
  trusted saved champion, reuse it, serialize inference, clear question caches and
  report process timing/peak RSS. No fitting or retraining occurs.
- `backend/src/university_api/transport.py`: bounded JSON input, field/type checks,
  HTTP errors, no-store responses and redacted failure logging. GET is liveness only;
  it explicitly does not prove model readiness. POST performs real classification.
- `backend/vercel/api/classify.py`: a named `handler` class for Vercel's Python route.
- `backend/vercel/`: CPU-only dependency/configuration templates and build-time
  resource restoration. Only `public/robots.txt` is exposed as a static file.
- `work/prepare-hosting-bundle.py`: explicit runtime allowlist, model/source checksum
  checks, compressed model transport and a manifest for the pinned encoder/NLTK assets.

Only the runtime code, model, metadata and required public language resources were
packaged. The original references, handbook, CSVs, test data, environments and credentials
were not uploaded in the deployment bundle. Downloads happen during the build;
inference loads local resources with Hugging Face offline mode enabled.

The raw training-selected LinearSVC remains the champion. Its SHA-256 is
`5c004a57d898c86d2a72bad8980a258e1212e26de2f0a0350911ed5a9b91da2f`.
Model predictions remain classification-only, with `answer: null`, no source citations,
and no claimed probability for raw SVM decisions. No classification accuracy was improved
or re-estimated in this hosting experiment.

## Build findings and fixes

1. Exposing `handler` as an alias was not detected. A named handler subclass fixed
   function discovery.
2. The first Linux dependency resolution included GPU libraries. The uncompressed
   bundle reached 5,476.15 MB and failed. Pinning the CPU-only PyTorch 2.15.0 build
   reduced the observed pre-bytecode bundle to 2,202.98 MB.
3. A custom build command initially imported an installed binary dependency through
   NLTK and failed under the build interpreter. The resource-restoration script now
   uses Python's standard library, downloads only required assets and verifies hashes.
4. The CPU package still exceeded the standard 500 MB Python limit. Setting
   `VERCEL_SUPPORT_LARGE_FUNCTIONS=1` **for preview only** enabled the documented
   Large Functions beta; the build logs confirmed activation and the deployment
   completed on the existing Hobby plan. This beta dependency must remain visible.

The runtime dependency set pins the main NLP libraries and the Linux CPU Torch build.
Transitive dependencies are not yet a complete Linux lock file. The original training
environments and their frozen dependency locks remain unchanged.

## Verification results

All **56 tests** passed after final code changes; Ruff checks and formatting passed.
The local HTTP server used the actual packaged model and matched direct predictions.
The remote checks used authenticated `vercel curl` against the exact staging URL.

| Remote request | HTTP | Actual outcome |
| --- | ---: | --- |
| Student-pass renewal question | 200 | Visa / Student Pass |
| Tuition payment question | 200 | Fees & Payment |
| Hostel visitor question | 200 | Hostel |
| Blank question | 400 | Rejected before inference |
| Unexpected JSON field | 400 | Rejected before inference |

For the recorded remote sequence, the request initializing the model took 8,076 ms
inside the adapter; the next two took 20.946 and 20.348 ms. Peak process RSS was
638.2 MiB. End-to-end CLI times were about 11.37 s, 1.23 s and 1.60 s respectively.
CLI timing includes command startup, authentication and network overhead. Adapter
timing excludes platform/process startup; peak RSS is not the platform memory allocation.
These few observations are not p95 latency, capacity evidence or a production cold-start
benchmark. Instances can restart, so initialization can happen again.

Evidence: [local HTTP check](../outputs/hosting/feasibility-v1/local-http-smoke.json),
[remote HTTP checks](../outputs/hosting/feasibility-v1/remote-http-smoke.json),
[plan/access checks](../outputs/hosting/feasibility-v1/access-check.json), and
[deployment record](../outputs/hosting/feasibility-v1/deployment.json).

## Reproduction and operation

From the repository root, with v3 artifacts and local NLTK resources present:

```bash
.venv-semantic/bin/python work/prepare-hosting-bundle.py
.venv-semantic/bin/python -B -m pytest -q -p no:cacheprovider backend/tests ml/tests
```

The packager creates `.cache/hosting-upload-v1` and refuses to overwrite existing
evidence. Use `--output` with a new directory for a separately approved rerun. It
copies the final templates, gzips the existing model and verifies the original source
hashes; it does not train. The frozen successful upload and later formatted repository
templates may differ in formatting, not intended behavior.

For a future authorized deployment, link that generated directory to the exact team
and project above, keep preview protection enabled, keep the preview-only Large
Functions setting, and deploy a preview. Do not deploy the whole research repository.
Use the saved endpoint for verification without redeploying unnecessarily:

```bash
.cache/vercel-cli/node_modules/.bin/vercel curl \
  https://university-student-assistant-ppu4ll9dj-devbandar.vercel.app/api/classify \
  --scope devbandar -- --request POST --header 'Content-Type: application/json' \
  --data '{"question":"How do I renew my student pass?"}'
```

Vercel CLI 65.4.0 was installed under ignored `.cache/vercel-cli`. Authenticate with
`vercel login` when necessary; never paste authentication tokens into source files.

## Remaining backend work

Build and independently test handbook retrieval and supported answers with page
citations, clarification and abstention. Then implement accounts, persistence,
authorization, conversation APIs, quotas, settings and feedback. Complete answer-quality,
privacy, failure and backend acceptance checks before frontend work or public release.

Hobby has usage limits. This experiment establishes that this classifier can run on
the current free plan, not unlimited free traffic, an uptime guarantee, or suitability
for public use. No production accounts, database, app-level quotas or handbook-answering
flow exists yet. The preview protection is not a replacement for future user authentication.

## Platform references checked

- [Python runtime](https://vercel.com/docs/functions/runtimes/python).
- [Python file-based handlers](https://vercel.com/docs/functions/runtimes/python/api-directory).
- [Function limits and Large Functions](https://vercel.com/docs/functions/limitations).
- [Build configuration](https://vercel.com/docs/builds/configure-a-build).

Used the Vercel Functions, deployment, protected-access and verification skills for
this phase. The user authorized implementation and the hosting experiment before work.
