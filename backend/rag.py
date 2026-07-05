"""Retrieval layer + shared ingestion helpers for the knowledge base.

Query time:
  - search_knowledge_base(query, k) -> labelled top-k chunks (the HR agent tool).

Ingestion (shared by ingest.py and the /upload endpoint in main.py):
  - extract_text(filename, data) -> plain text from .md/.txt/.pdf bytes
  - chunk_text(text)             -> ~500-token chunks with overlap
  - add_document(source, text)   -> (re)embed a doc into the collection
  - list_documents()             -> [{source, chunks}] currently indexed
"""

import io
import os

import chromadb
from dotenv import load_dotenv
from openai import OpenAI
from pypdf import PdfReader

load_dotenv()

CHROMA_PATH = os.path.join(os.path.dirname(__file__), "chroma_db")
COLLECTION_NAME = "knowledge"
EMBED_MODEL = "text-embedding-3-small"

# ~500-token chunks with ~50-token overlap, approximated with words
# (~1.3 tokens/word) so we don't need a tokenizer dependency.
CHUNK_WORDS = 380
OVERLAP_WORDS = 40

_openai = OpenAI(api_key=os.getenv("OPENAI_API_KEY"))
_chroma = chromadb.PersistentClient(path=CHROMA_PATH)


def get_collection():
    """Return the (get-or-create) Chroma collection used for the KB."""
    return _chroma.get_or_create_collection(name=COLLECTION_NAME)


# --------------------------------------------------------------- embeddings --

def embed(text: str) -> list[float]:
    """Embed a single string with OpenAI `text-embedding-3-small`."""
    return _openai.embeddings.create(model=EMBED_MODEL, input=text).data[0].embedding


def embed_batch(texts: list[str]) -> list[list[float]]:
    """Embed many chunks in one API call."""
    resp = _openai.embeddings.create(model=EMBED_MODEL, input=texts)
    return [item.embedding for item in resp.data]


# ------------------------------------------------------------- text + chunk --

def extract_text(filename: str, data: bytes) -> str:
    """Extract plain text from raw file bytes based on the extension."""
    ext = os.path.splitext(filename)[1].lower()
    if ext == ".pdf":
        reader = PdfReader(io.BytesIO(data))
        return "\n".join((page.extract_text() or "") for page in reader.pages)
    return data.decode("utf-8", errors="ignore")


def chunk_text(text: str) -> list[str]:
    """Split text into ~CHUNK_WORDS chunks with OVERLAP_WORDS overlap.

    Packs whole paragraphs first, only word-splitting a paragraph larger than
    the chunk budget, so we avoid cutting mid-sentence where possible.
    """
    paragraphs = [p.strip() for p in text.split("\n\n") if p.strip()]
    chunks: list[str] = []
    current: list[str] = []
    current_len = 0

    def flush():
        nonlocal current, current_len
        if current:
            chunks.append(" ".join(current).strip())
            current = []
            current_len = 0

    for para in paragraphs:
        words = para.split()
        if len(words) > CHUNK_WORDS:
            flush()
            start = 0
            while start < len(words):
                end = start + CHUNK_WORDS
                chunks.append(" ".join(words[start:end]).strip())
                start = end - OVERLAP_WORDS
            continue

        if current_len + len(words) > CHUNK_WORDS:
            flush()
        current.extend(words)
        current_len += len(words)

    flush()
    return [c for c in chunks if c]


# ---------------------------------------------------------------- ingestion --

def add_document(source: str, text: str) -> int:
    """Chunk, embed, and store a document under `source`, returning #chunks.

    Re-adding the same source replaces its previous chunks, so uploading an
    updated file cleanly overwrites the old version.
    """
    collection = get_collection()
    try:
        collection.delete(where={"source": source})
    except Exception:
        pass

    chunks = chunk_text(text)
    if not chunks:
        return 0

    embeddings = embed_batch(chunks)
    ids = [f"{source}::{i}" for i in range(len(chunks))]
    metadatas = [{"source": source, "chunk": i} for i in range(len(chunks))]
    collection.add(
        ids=ids, documents=chunks, embeddings=embeddings, metadatas=metadatas
    )
    return len(chunks)


def list_documents() -> list[dict]:
    """Return [{source, chunks}] for everything currently in the collection."""
    collection = get_collection()
    if collection.count() == 0:
        return []
    got = collection.get(include=["metadatas"])
    counts: dict[str, int] = {}
    for meta in got.get("metadatas", []):
        src = (meta or {}).get("source", "unknown")
        counts[src] = counts.get(src, 0) + 1
    return [{"source": s, "chunks": c} for s, c in sorted(counts.items())]


# ----------------------------------------------------------------- retrieval --

def search_knowledge_base(query: str, k: int = 4) -> str:
    """Embed `query`, return the top-k KB chunks as one labelled string.

    Example return:
        "[handbook.md] Employees accrue 20 leave days per year...\n\n[benefits.pdf] ..."
    """
    collection = get_collection()
    if collection.count() == 0:
        return (
            "The knowledge base is empty. No documents have been indexed yet "
            "(run `python ingest.py` or upload a document)."
        )

    n_results = min(k, collection.count())
    results = collection.query(query_embeddings=[embed(query)], n_results=n_results)

    docs = results.get("documents", [[]])[0]
    metas = results.get("metadatas", [[]])[0]
    if not docs:
        return "No relevant documents were found in the knowledge base."

    chunks = []
    for doc, meta in zip(docs, metas):
        source = (meta or {}).get("source", "unknown")
        chunks.append(f"[{source}] {doc}")
    return "\n\n".join(chunks)
