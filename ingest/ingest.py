"""Read each PDF page, split it into chunks, and store them in local Chroma.

Run from the repo root:
    python -m ingest.ingest
"""

import chromadb
import fitz  # PyMuPDF
from chromadb.utils.embedding_functions import OpenAIEmbeddingFunction

from core import config


def split(text: str, size: int, overlap: int) -> list[str]:
    chunks, start = [], 0
    while start < len(text):
        chunks.append(text[start : start + size])
        start += size - overlap
    return [chunk.strip() for chunk in chunks if len(chunk.strip()) > 80]


def get_collection():
    client = chromadb.PersistentClient(path=str(config.CHROMA_DIR))
    embed = OpenAIEmbeddingFunction(
        api_key=config.OPENAI_API_KEY,
        model_name=config.EMBED_MODEL,
    )
    return client.get_or_create_collection(
        config.COLLECTION,
        embedding_function=embed,
        metadata={"hnsw:space": "cosine"},
    )


def main():
    if not config.OPENAI_API_KEY:
        raise SystemExit("OPENAI_API_KEY is missing. Put it in .env or the environment.")

    collection = get_collection()
    ids, docs, metas = [], [], []

    for filename, meta in config.DOCUMENTS.items():
        pdf = fitz.open(config.DATA_DIR / filename)
        for page_no, page in enumerate(pdf, start=1):
            page_chunks = split(page.get_text(), config.CHUNK_SIZE, config.CHUNK_OVERLAP)
            for i, chunk in enumerate(page_chunks):
                ids.append(f"{meta['doc_type']}-p{page_no}-c{i}")
                docs.append(chunk)
                metas.append({**meta, "source": filename, "page": page_no})
        pdf.close()

    collection.upsert(ids=ids, documents=docs, metadatas=metas)
    print(f"Indexed {len(ids)} chunks from {len(config.DOCUMENTS)} documents into {config.CHROMA_DIR}")


if __name__ == "__main__":
    main()
