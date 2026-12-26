"""Shared state passed from one graph node to the next.

Each chunk dict looks like:
{"id", "text", "doc_type", "doc_date", "page", "score"}
"""

import operator
from typing import Annotated, Any, TypedDict


class RAGState(TypedDict):
    # --- input ---
    question: str

    # --- input guardrail ---
    input_allowed: bool
    block_reason: str
    sensitive_intent: str  # "none" | "discount" | "refund" | "roadmap_commitment"

    # --- research loop ---
    # operator.add appends across retry rounds instead of replacing the first round.
    candidates: Annotated[list[dict], operator.add]
    search_log: Annotated[list[str], operator.add]
    attempts: int
    # Rerank replaces the shortlist each round, so context is not appended.
    context: list[dict]
    grade: str  # "SUFFICIENT" | "INSUFFICIENT"
    grade_feedback: str

    # --- answer ---
    draft_answer: str
    guardrail_report: dict[str, Any]
    needs_review: bool

    # --- human review ---
    review: dict[str, str]  # {"decision": "approve"|"edit"|"reject", "note": ..., "edited": ...}
    final_answer: str

    # --- audit trail ---
    steps: Annotated[list[str], operator.add]
