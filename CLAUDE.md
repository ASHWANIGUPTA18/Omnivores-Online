# Omnivores

A Discord/WhatsApp-style team chat app where three AI agents are participants
you summon with an `@`-mention. People chat in channels; when a message contains
`@researcher`, `@coder`, or `@hr`, that agent reads the recent conversation, does
its work, and posts a reply back into the channel like any other member.

This file is the build brief and the source of truth. Read it fully before
writing code.

---

## Core concept (read this twice)

- **Agents are just special users.** Each agent has `is_agent = true`. An agent's
  reply is an ordinary message in the same store, broadcast over the same
  WebSocket as a human message. There is **no separate "bot" code path**.
- **`@`-mention is the only trigger.** A message mentioning an agent fires that
  agent. Plain messages never invoke an agent.
- **Agents are independent.** No agent-to-agent communication in this version.
  Each mention is handled on its own.
- **Tiny scale: 3-4 concurrent users.** Do NOT add queues, Redis, microservices,
  Docker orchestration, or auth. A single backend process is correct. Resist
  the urge to over-engineer.

---

## Tech stack

| Layer    | Choice                                              |
|----------|-----------------------------------------------------|
| Backend  | Python 3.11+, FastAPI, native WebSockets            |
| LLM      | OpenAI API via the `openai` Python SDK (`gpt-4o`)   |
| Frontend | React + Vite, plain browser `WebSocket` (no socket.io) |
| Storage  | In-memory for v1 (a `dict`). Postgres is a later step. |
| Retrieval (RAG) | Chroma (local, persists to disk) + OpenAI `text-embedding-3-small`. pgvector is the later upgrade. |

---

## Project structure (target)

```
omnivores/
  backend/
    main.py          # FastAPI app, WebSocket, mention detection, dispatch
    agents.py        # agent configs + OpenAI function-calling loop
    rag.py           # retrieval: embed query, search Chroma, return chunks
    ingest.py        # one-time: read docs -> chunk -> embed -> Chroma
    knowledge/       # source documents to index (handbook.md, policies.pdf, ...)
    chroma_db/       # the persisted vector index (gitignored)
    requirements.txt
    .env             # OPENAI_API_KEY=... (gitignored)
  frontend/
    index.html
    package.json
    vite.config.js
    src/
      main.jsx
      App.jsx
      components/
        ChannelList.jsx
        MessageList.jsx
        MessageInput.jsx
      api.js         # WebSocket connection helper
  CLAUDE.md
  .gitignore
```

> **The two backend files already exist** (`backend/main.py` and
> `backend/agents.py`) and are provided. Use them as-is. Your main job is to
> create the frontend and wire everything together. If a backend file is
> missing, build it to match the contract below.

---

## Backend contract

The frontend only needs to know this — treat it as fixed.

### WebSocket endpoint

```
ws://localhost:8000/ws/{channel}?user={username}
```

On connect, the server replays the last ~15 messages of that channel.

### Client → server

```json
{ "content": "hey @researcher what's new in rust async?" }
```

### Server → client

A chat message (human or agent):

```json
{
  "type": "message",
  "channel": "general",
  "author": "alice",
  "content": "...",
  "is_agent": false,
  "ts": "2026-06-28T12:00:00Z"
}
```

A typing indicator (sent while an agent is working):

```json
{ "type": "typing", "channel": "general", "author": "researcher" }
```

### Mention detection (already implemented in `main.py`)

Regex `@(researcher|coder|hr)` (case-insensitive), built from the agent list.
On a human message the server: (1) saves + broadcasts it immediately, then
(2) spawns each mentioned agent as a background `asyncio.create_task` so the slow
LLM call never blocks the chat.

### The three agents (in `agents.py`)

| Agent        | Mention       | Tool it uses                                   |
|--------------|---------------|------------------------------------------------|
| Researcher   | `@researcher` | `web_search` (stub — wire a real API)          |
| Coder        | `@coder`      | `run_python` (must be sandboxed later)         |
| HR           | `@hr`         | `search_knowledge_base` (RAG over `knowledge/`) |

> HR's old hardcoded `lookup_policy` dict is **replaced** by RAG: it now answers
> from the real documents in `knowledge/`. See the Retrieval section below.

---

## Retrieval (RAG) — how agents ground answers in documents

RAG is **not a new subsystem** — it is one more tool in the same function-calling
loop the agents already use. When `@hr` is asked a policy question, the model
decides to call `search_knowledge_base`, gets back the most relevant document
chunks, and writes its answer from them instead of guessing.

There are two phases (see the diagram concept: offline ingestion, then query-time
retrieval).

### Phase 1 — ingestion (`ingest.py`, run once / when docs change)

1. Read every file in `knowledge/` (support `.md`, `.txt`, `.pdf` via `pypdf`).
2. Split each document into ~500-token chunks with ~50-token overlap. Chunk
   quality matters — don't split mid-sentence where avoidable.
3. Embed each chunk with OpenAI `text-embedding-3-small`.
4. Store chunk text + embedding + source filename in a persistent Chroma
   collection at `backend/chroma_db/`.

Run it with: `python ingest.py`

### Phase 2 — retrieval (`rag.py`, called at query time)

Expose one function:

```python
def search_knowledge_base(query: str, k: int = 4) -> str:
    # embed `query`, query the Chroma collection for the top-k chunks,
    # return them as a single string with source labels, e.g.:
    #   "[handbook.md] Employees accrue 20 leave days per year...\n\n[benefits.pdf] ..."
```

### Wiring it into `agents.py`

- Add `search_knowledge_base` to `TOOL_IMPLEMENTATIONS`.
- Add its function schema to the HR agent's `tools` (params: `query` string).
- Remove the `lookup_policy` tool and the `_POLICIES` dict from the HR agent.
- Update HR's system prompt to: "Use `search_knowledge_base` to ground every
  policy answer in the company documents; if nothing relevant is found, say so
  rather than inventing a policy."

### Notes

- RAG only helps for questions answerable **from the indexed documents**. It does
  not improve the researcher's live web questions — leave researcher on web search.
- The Chroma index persists to disk, so you only re-ingest when documents change.
- Seed `knowledge/` with at least one real file (e.g. a short `handbook.md`) so
  the HR agent has something to retrieve during testing.

---

## Frontend spec — the basic UI

Keep it clean and minimal. A simple two-pane layout is enough.

### Layout
- **Left sidebar:** a channel list. Hardcode three channels for v1:
  `general`, `dev`, `people`. Clicking one switches channels (close the old
  WebSocket, open a new one for the selected channel).
- **Main pane:** the message list (scrolls, newest at bottom) above a message
  input box pinned to the bottom.

### On first load
- Prompt once for a display name (a simple modal or `prompt()`); store it in
  React state. Use it as the `user` query param on the WebSocket.

### Messages
- Render each message with author, content, and a short timestamp.
- **Style agent messages distinctly** from human ones — give each agent a
  colored name/avatar badge (e.g. researcher = teal, coder = purple, hr = amber)
  and a small "AI" tag, so it's obvious at a glance who's a bot.
- Render newlines and fenced code blocks reasonably (the coder agent returns
  markdown-style code fences — a minimal renderer or a `<pre>` is fine).

### Typing indicator
- When a `{"type":"typing"}` event arrives, show "researcher is typing…" under
  the message list. Clear it when that agent's next message arrives.

### Input
- Text box + send button. Enter sends; Shift+Enter makes a newline.
- On send, push `{ "content": <text> }` over the WebSocket and clear the box.
- **Nice-to-have (optional):** when the user types `@`, show a small dropdown of
  the three agent names to autocomplete the mention. Skip if it adds friction.

### Connection handling
- One WebSocket per active channel. Reconnect automatically if it drops.
- Put the connection logic in `src/api.js` so components stay clean.

### Styling
- Plain CSS or a tiny utility setup — your call. No heavy UI library needed.
- Readable, spacious, dark-mode-friendly. Don't spend long on polish; this is v1.

---

## Acceptance criteria (verify before declaring done)

1. `uvicorn main:app --reload` runs the backend with no errors.
2. `npm run dev` runs the frontend; opening it prompts for a name.
3. Two browser tabs with different names in the same channel see each other's
   messages in real time.
4. Sending `@coder write fizzbuzz` shows a typing indicator, then a coder reply
   appears as an agent-styled message within ~30s.
5. `@researcher` and `@hr` likewise produce styled agent replies.
6. Switching channels in the sidebar loads that channel's history and isolates
   its messages.
7. After `python ingest.py`, asking `@hr` a question answered in a file under
   `knowledge/` returns an answer grounded in that file (cites/uses its content),
   and asking about something absent makes HR say it has no policy on it.

---

## Out of scope for v1 (do not build)

Authentication, persistent storage of chat messages, server/guild creation UI,
roles/permissions, agent-to-agent collaboration, file uploads, voice, message
editing/deletion, deployment config. Note them as TODOs; don't implement.
(The RAG vector index persisting to disk is fine — that's the document index,
not the chat history.)

---

## Running it

```bash
# backend
cd backend
pip install -r requirements.txt
echo "OPENAI_API_KEY=sk-..." > .env
python ingest.py            # one-time: build the RAG index from knowledge/
uvicorn main:app --reload

# frontend (new terminal)
cd frontend
npm install
npm run dev
```

`requirements.txt` should contain: `fastapi`, `uvicorn[standard]`, `openai`,
`python-dotenv`, `chromadb`, `pypdf`.

---

## Kickoff prompt (paste this to Claude Code to start)

> Read CLAUDE.md fully first. The backend (`backend/main.py`, `backend/agents.py`)
> already exists — use it as-is. Build the RAG layer described in the Retrieval
> section: create `ingest.py`, `rag.py`, a `knowledge/` folder with one sample
> `handbook.md`, and wire `search_knowledge_base` into the HR agent (replacing its
> old `lookup_policy` dict). Then scaffold the React + Vite frontend described in
> the spec so I can chat in channels and summon the `@researcher`, `@coder`, and
> `@hr` agents, with agent messages styled distinctly and a typing indicator.
> Create `requirements.txt`, a `.gitignore` (ignore `.env` and `chroma_db/`), and
> load `OPENAI_API_KEY` from a `.env`. When done, give me the exact commands to
> run ingestion, backend, and frontend, and confirm each acceptance criterion.
