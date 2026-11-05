# Local Groq connection setup

The user reports replacing the exposed keys and exporting the new key in their own terminal. Never reuse keys pasted into chat. This process cannot access variables exported in another terminal.

From the project directory, in the same terminal holding the exported key, run:

```zsh
zsh ./test-groq.command
```

The launcher reads `GROQ_API_KEY` from the environment, makes one small completion request and prints only a safe status. It does not store the key, display provider bodies or retry. No additional package installation is required. The default model is `openai/gpt-oss-120b`; actual account access must be verified. Keep the account on Free; this client does not inspect billing or guarantee that an upgraded account cannot incur charges.

A successful connection only proves that the key/model can complete this request. It does not validate the handbook RAG. The local passage endpoint and old handbook terminal remain unchanged. Next work is grounded conversation integration, query formulation, context handling and acceptance evaluation, including the unresolved exam-payment retrieval regression.

The transport restricts message count, input length, output tokens, response size and timeout; it rejects redirects and incomplete output. Offline mocked tests are not a live provider evaluation. No live call was made by the agent because the key is in the user's terminal. No key file, deployment or GitHub push is part of this setup step.

Official references checked 4 November 2026: [Groq API compatibility](https://console.groq.com/docs/openai), [models](https://console.groq.com/docs/models).

## First live attempt

The user reported HTTP 403 on the first run; no successful live completion is established. The original generic message incorrectly implied a known account/model cause. The client now identifies itself with an explicit application User-Agent and distinguishes documented organization/project model blocks using allowlisted codes. Unknown error content is never printed. Re-run the same launcher in the key-bearing terminal. This change is a diagnostic/compatibility correction, not proof that access is fixed.
