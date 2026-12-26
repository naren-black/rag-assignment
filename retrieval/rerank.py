"""Cross-encoder reranking of the research agent's candidate chunks.

Embedding search scores the question and each chunk separately, which is
fast enough for recall. The cross-encoder reads the user's question and
the chunk together, so it is slower and is run only on this shortlist.
Always pass the original user question, not the agent's rewritten queries.
"""

from sentence_transformers import CrossEncoder

from core import config

_model = None


def get_model() -> CrossEncoder:
    global _model
    if _model is None:  # load once; the model is about 90 MB
        _model = CrossEncoder(config.RERANK_MODEL)
    return _model


def dedupe(chunks: list[dict]) -> list[dict]:
    """Keep the first occurrence of each chunk id."""
    seen = set()
    unique = []
    for chunk in chunks:
        if chunk["id"] in seen:
            continue
        seen.add(chunk["id"])
        unique.append(chunk)
    return unique


def rerank(question: str, chunks: list[dict], top_k: int = config.RERANK_TOP_K) -> list[dict]:
    chunks = dedupe(chunks)
    if not chunks:
        return []

    # Rank by the embedding score so a later printout can show how far
    # each chunk moved after the cross-encoder reordered the shortlist.
    by_embedding = sorted(chunks, key=lambda c: c["score"], reverse=True)
    ranked = []
    for embed_rank, chunk in enumerate(by_embedding, start=1):
        ranked.append({**chunk, "embed_rank": embed_rank})

    if not config.USE_RERANKER:
        # Baseline for Question D1: keep the highest embedding scores.
        return ranked[:top_k]

    pairs = [[question, chunk["text"]] for chunk in ranked]
    scores = get_model().predict(pairs)

    rescored = []
    for chunk, score in zip(ranked, scores):
        rescored.append({**chunk, "rerank_score": float(score)})
    rescored.sort(key=lambda c: c["rerank_score"], reverse=True)
    return rescored[:top_k]
