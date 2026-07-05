"""FastAPI app: WebSocket chat, mention detection, and agent dispatch.

Storage is in-memory for v1 (a dict of channel -> list[message]). Agents are
just special users: when a human message mentions @researcher/@coder/@hr, the
server saves and broadcasts the human message immediately, then spawns each
mentioned agent as a background task so the slow LLM call never blocks chat.
"""

import asyncio
import os
import re
from datetime import datetime, timezone

from fastapi import FastAPI, File, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

import rag
from agents import AGENTS, run_agent

app = FastAPI()

# Frontend runs on a different origin (Vite dev server); allow it.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# Hardcoded channels for v1 (matches the frontend sidebar).
CHANNELS = ["general", "dev", "people"]

# In-memory stores. messages: channel -> list of message dicts.
messages: dict[str, list[dict]] = {c: [] for c in CHANNELS}
connections: dict[str, set[WebSocket]] = {c: set() for c in CHANNELS}

# Mention regex built from the agent list, e.g. @(researcher|coder|hr).
AGENT_NAMES = list(AGENTS.keys())
MENTION_RE = re.compile(r"@(" + "|".join(map(re.escape, AGENT_NAMES)) + r")", re.IGNORECASE)

HISTORY_REPLAY = 15

# Uploaded documents are saved here so a later `python ingest.py` keeps them.
KNOWLEDGE_DIR = os.path.join(os.path.dirname(__file__), "knowledge")
ALLOWED_EXT = {".md", ".txt", ".pdf"}


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def make_message(channel: str, author: str, content: str, is_agent: bool) -> dict:
    return {
        "type": "message",
        "channel": channel,
        "author": author,
        "content": content,
        "is_agent": is_agent,
        "ts": now_iso(),
    }


async def broadcast(channel: str, payload: dict) -> None:
    """Send a payload to every live socket on a channel; prune dead ones."""
    dead = []
    for ws in list(connections.get(channel, ())):
        try:
            await ws.send_json(payload)
        except Exception:
            dead.append(ws)
    for ws in dead:
        connections[channel].discard(ws)


async def handle_agent(channel: str, agent_name: str) -> None:
    """Run one mentioned agent and broadcast its reply as a normal message."""
    # Typing indicator while the LLM works.
    await broadcast(
        channel, {"type": "typing", "channel": channel, "author": agent_name}
    )

    conversation = messages[channel][-HISTORY_REPLAY:]
    try:
        reply = await run_agent(agent_name, conversation, channel)
    except Exception as exc:
        reply = f"⚠️ {agent_name} hit an error: {exc}"

    msg = make_message(channel, agent_name, reply, is_agent=True)
    messages[channel].append(msg)
    await broadcast(channel, msg)


@app.get("/")
async def root():
    return {"status": "ok", "channels": CHANNELS, "agents": AGENT_NAMES}


@app.get("/documents")
async def documents():
    """List the documents currently indexed in the knowledge base."""
    return {"documents": rag.list_documents()}


@app.post("/upload")
async def upload(file: UploadFile = File(...)):
    """Accept a .md/.txt/.pdf file, index it into the KB, and persist it.

    The chunks are added to the same Chroma collection the HR agent searches,
    so an uploaded document is retrievable by @hr immediately.
    """
    filename = os.path.basename(file.filename or "upload")
    ext = os.path.splitext(filename)[1].lower()
    if ext not in ALLOWED_EXT:
        return JSONResponse(
            status_code=400,
            content={"error": f"Unsupported file type '{ext}'. Use .md, .txt, or .pdf."},
        )

    data = await file.read()
    if not data:
        return JSONResponse(status_code=400, content={"error": "The file is empty."})

    # Persist the raw file so a future `python ingest.py` rebuild keeps it.
    os.makedirs(KNOWLEDGE_DIR, exist_ok=True)
    with open(os.path.join(KNOWLEDGE_DIR, filename), "wb") as f:
        f.write(data)

    # Text extraction + embedding are blocking/CPU + network; keep the loop free.
    def _index() -> int:
        text = rag.extract_text(filename, data)
        return rag.add_document(filename, text)

    try:
        n_chunks = await asyncio.to_thread(_index)
    except Exception as exc:
        return JSONResponse(status_code=500, content={"error": f"Indexing failed: {exc}"})

    if n_chunks == 0:
        return JSONResponse(
            status_code=400,
            content={"error": "No extractable text found in the file."},
        )

    return {"filename": filename, "chunks": n_chunks}


@app.websocket("/ws/{channel}")
async def websocket_endpoint(websocket: WebSocket, channel: str, user: str = "anon"):
    await websocket.accept()

    # Support arbitrary channels defensively, though the UI uses the three above.
    messages.setdefault(channel, [])
    connections.setdefault(channel, set())
    connections[channel].add(websocket)

    # Replay recent history to the newly connected client.
    for m in messages[channel][-HISTORY_REPLAY:]:
        await websocket.send_json(m)

    try:
        while True:
            data = await websocket.receive_json()
            content = (data.get("content") or "").strip()
            if not content:
                continue

            human_msg = make_message(channel, user, content, is_agent=False)
            messages[channel].append(human_msg)
            await broadcast(channel, human_msg)

            # Fire each distinct mentioned agent as a background task.
            mentioned = {m.lower() for m in MENTION_RE.findall(content)}
            for agent_name in mentioned:
                asyncio.create_task(handle_agent(channel, agent_name))
    except WebSocketDisconnect:
        pass
    except Exception:
        pass
    finally:
        connections[channel].discard(websocket)
