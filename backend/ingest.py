"""One-time ingestion: read knowledge/ -> chunk -> embed -> Chroma.

Run this once, and again whenever the files in knowledge/ change:

    python ingest.py

It rebuilds the persistent Chroma collection from scratch so a rebuild reflects
the current documents exactly. The actual chunk/embed/store logic lives in
rag.py and is shared with the live /upload endpoint.
"""

import glob
import os

import rag

KNOWLEDGE_DIR = os.path.join(os.path.dirname(__file__), "knowledge")


def main():
    if not os.path.isdir(KNOWLEDGE_DIR):
        raise SystemExit(f"knowledge/ directory not found at {KNOWLEDGE_DIR}")

    paths = []
    for pattern in ("*.md", "*.txt", "*.pdf"):
        paths.extend(glob.glob(os.path.join(KNOWLEDGE_DIR, pattern)))

    if not paths:
        raise SystemExit(
            f"No .md/.txt/.pdf files found in {KNOWLEDGE_DIR}. Add a document and retry."
        )

    # Rebuild from scratch so re-running reflects the current documents exactly.
    try:
        rag._chroma.delete_collection(rag.COLLECTION_NAME)
    except Exception:
        pass

    total_chunks = 0
    for path in sorted(paths):
        source = os.path.basename(path)
        with open(path, "rb") as f:
            data = f.read()
        text = rag.extract_text(source, data)
        n = rag.add_document(source, text)
        if n == 0:
            print(f"  skipped {source} (no extractable text)")
            continue
        total_chunks += n
        print(f"  indexed {source}: {n} chunks")

    print(f"\nDone. {total_chunks} chunks from {len(paths)} file(s) -> {rag.CHROMA_PATH}")


if __name__ == "__main__":
    main()
