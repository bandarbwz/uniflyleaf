# Local handbook chat API

From the project directory run `zsh ./start-chat-api.command`. The default address is `http://127.0.0.1:8082`. Use the terminal with the exported Groq key for turns that need the language model.

Send JSON to `POST /api/chat`. Start a conversation with `{"question":"What is the assessment fee?"}`. Copy the returned `conversation_id` into the next request alongside `"question":"special consideration"`. The response identifies the same conversation, answers the follow-up and supplies the reviewed quotation from PDF page 35. Each source includes its document filename, page and quotation.

HTTP 200 carries a conversational outcome in `status`: answer, clarification or unsupported. The client displays `text` and any source records. A provider failure returns HTTP 503 with `status: unavailable`, `error: answer_unavailable`, an empty source list and the conversation ID. Keep that ID for a later turn. An unexpected processing failure returns HTTP 500. Invalid input returns 400, an unknown or expired ID returns 404, and oversized bodies return 413. GET /health reports liveness.

The local server processes one turn at a time. Session state lives in memory, expires after 30 minutes of inactivity and is cleared on restart. Up to 64 conversations can be active. A request that would exceed this limit receives HTTP 503. A pending local quota wait can delay subsequent requests.
