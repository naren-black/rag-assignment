"""Retrieval exposed as a tool the research agent can call.

The LLM sees only the tool name, argument types, and docstring. The
docstring is how it chooses a doc_type, including the warning that the
competitive document is dated March 2026.
"""

from typing import Literal, Optional

from langchain_core.tools import tool

from core import config
from ingest.ingest import get_collection

_collection = get_collection()

DocType = Literal["prd", "pricing", "releases", "competitive", "insights"]


@tool
def search_product_docs(query: str, doc_type: Optional[DocType] = None) -> list[dict]:
    """Search FlowDesk's internal product documents.

    query: a short, specific search query (rewrite the user's question; do not paste it).
    doc_type: restrict to one document. prd = features/requirements/targets,
        pricing = plans/prices/discounts, releases = versions/dates/roadmap,
        competitive = competitors/win rates (dated March 2026, may be outdated),
        insights = customers/ARR/NPS/churn/feature requests. Leave empty to search all.
    """
    where = {"doc_type": doc_type} if doc_type else None
    res = _collection.query(
        query_texts=[query],
        n_results=config.SEARCH_TOP_K,
        where=where,
    )

    chunks = []
    ids = res["ids"][0]
    documents = res["documents"][0]
    metadatas = res["metadatas"][0]
    distances = res["distances"][0]
    for chunk_id, text, meta, distance in zip(ids, documents, metadatas, distances):
        chunks.append(
            {
                "id": chunk_id,
                "text": text,
                "doc_type": meta["doc_type"],
                "doc_date": meta["doc_date"],
                "page": meta["page"],
                "score": 1 - distance,
            }
        )
    return chunks
