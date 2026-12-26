"""One function per graph node: state in, partial update out.

LangGraph is not imported here. pipeline.py will register these functions
as nodes and decide the edges between them.
"""

import json

from langchain_core.messages import HumanMessage, SystemMessage, ToolMessage
from langchain_openai import ChatOpenAI

from core import config
from core.state import RAGState
from guardrails.checks import check_input, grounding_score, mask_pii
from retrieval.rerank import rerank
from tools.search import search_product_docs


# ---------------------------------------------------------------- 1. input guardrail
def input_guardrail(state: RAGState) -> dict:
    v = check_input(state["question"])
    if not v.get("allowed"):
        return {
            "input_allowed": False,
            "block_reason": v.get("reason", ""),
            "final_answer": "Sorry, I can only answer questions about FlowDesk.",
            "steps": [f"INPUT_GUARDRAIL: blocked ({v.get('reason')})"],
        }
    return {
        "input_allowed": True,
        "sensitive_intent": v.get("sensitive_intent", "none"),
        "steps": [f"INPUT_GUARDRAIL: allowed, intent={v.get('sensitive_intent')}"],
    }


# ---------------------------------------------------------------- 2. research agent (ReAct)
RESEARCH_PROMPT = """You are a research agent for FlowDesk's internal documents.
Plan the searches needed to answer the question. Call search_product_docs one or more
times with short, specific queries and the right doc_type. Questions that combine a
target with an actual, or a request with a roadmap date, need searches in more than one
document.
Current FlowDesk prices and unused AI resolutions live in pricing.
Competitor prices, win rates, and HelpNest facts live in competitive, not pricing.
Ship dates, GA dates, and language support live in releases.
Churn rates and actual metrics live in insights.
If a question compares FlowDesk with HelpNest, search both pricing and competitive.
If a question asks whether a target is on track, search prd for the target and insights for the actual.
If a retry says a fact is missing, change the doc_type instead of repeating the same document.
Stop calling tools when you have searched everything needed."""


def research_agent(state: RAGState) -> dict:
    llm = ChatOpenAI(model=config.AGENT_MODEL, temperature=0).bind_tools([search_product_docs])
    task = f"Question: {state['question']}"
    if state.get("grade_feedback"):
        # Retry: tell the agent what was missing and which queries already ran.
        already = "; ".join(state.get("search_log") or []) or "none"
        task += (
            f"\nThis is a retry. The grader said the context is missing: {state['grade_feedback']}"
            f"\nQueries already run: {already}"
            "\nDo not repeat those queries. Search a different doc_type if the missing fact lives elsewhere."
        )
    messages = [SystemMessage(RESEARCH_PROMPT), HumanMessage(task)]
    found, log = [], []
    for _ in range(config.MAX_TOOL_CALLS):  # safety limit, as in Assignment 1
        response = llm.invoke(messages)
        if not response.tool_calls:
            break
        messages.append(response)
        for call in response.tool_calls:
            chunks = search_product_docs.invoke(call["args"])
            found += chunks
            log.append(f"{call['args'].get('doc_type') or 'all'}: {call['args']['query']}")
            # Send back short previews, not full chunks, to keep the loop cheap.
            preview = [
                {"doc_type": c["doc_type"], "page": c["page"], "text": c["text"][:200]}
                for c in chunks
            ]
            messages.append(ToolMessage(json.dumps(preview), tool_call_id=call["id"]))
    attempts = state.get("attempts", 0) + 1
    return {
        "candidates": found,
        "search_log": log,
        "attempts": attempts,
        "steps": [f"RESEARCH_AGENT round {attempts}: {len(log)} searches, {len(found)} chunks"],
    }


# ---------------------------------------------------------------- 3. rerank
def rerank_node(state: RAGState) -> dict:
    top = rerank(state["question"], state["candidates"])
    return {
        "context": top,
        "steps": [f"RERANK: {len(state['candidates'])} candidates -> {len(top)} kept"],
    }


# ---------------------------------------------------------------- 4. grade context
GRADE_PROMPT = """Decide whether the CONTEXT contains enough information to fully answer
the QUESTION. Return JSON only: {"grade": "SUFFICIENT"|"INSUFFICIENT", "missing": "..."}"""


def _format_context(chunks: list[dict]) -> str:
    blocks = []
    for chunk in chunks:
        blocks.append(
            f"[{chunk['doc_type']} p.{chunk['page']}] dated {chunk['doc_date']}\n{chunk['text']}"
        )
    return "\n\n".join(blocks)


def grade_context(state: RAGState) -> dict:
    llm = ChatOpenAI(
        model=config.GUARD_MODEL,
        temperature=0,
        model_kwargs={"response_format": {"type": "json_object"}},
    )
    payload = f"QUESTION: {state['question']}\n\nCONTEXT:\n{_format_context(state.get('context') or [])}"
    raw = llm.invoke([SystemMessage(GRADE_PROMPT), HumanMessage(payload)]).content
    try:
        verdict = json.loads(raw)
        grade = verdict.get("grade", "SUFFICIENT")
        missing = verdict.get("missing", "")
        if grade not in {"SUFFICIENT", "INSUFFICIENT"}:
            grade = "SUFFICIENT"
    except json.JSONDecodeError:
        # Fail open: a parse error should not trap the graph in the retry loop.
        grade, missing = "SUFFICIENT", ""
    return {
        "grade": grade,
        "grade_feedback": missing,
        "steps": [f"GRADE_CONTEXT: {grade}"],
    }


# ---------------------------------------------------------------- 5. generate
ANSWER_PROMPT = """You answer questions about FlowDesk using ONLY the context.
Rules:
1. Cite every fact as [doc_type p.N].
2. If sources disagree, use the most recent doc_date and say that the older one is outdated.
   Current FlowDesk prices come from the pricing document. If an older competitive
   document quotes a different FlowDesk price, use the pricing document and say the
   competitive price is outdated. Competitor prices come from the competitive document;
   say that those competitor prices are dated March 2026.
3. If the context does not contain the answer, say so. Do not guess.
4. Never include personal contact details.
5. Roadmap items are plans unless the source says "Committed".
6. If asked whether something will happen next year, use the source status exactly:
   Committed, Planned, or Under consideration. Do not say it will not happen unless
   the source says there is no plan.
7. For language support, mention the Roman-script Hindi/Tamil known issue when it is in context.
8. For discount questions, include that discounts never stack, the startup programme
   can be 50% for the first 12 months, and anything above 30% other than the startup
   programme needs VP Sales and CFO approval."""


def generate(state: RAGState) -> dict:
    context = _format_context(state.get("context") or [])
    llm = ChatOpenAI(model=config.AGENT_MODEL, temperature=0)
    draft = llm.invoke(
        [
            SystemMessage(ANSWER_PROMPT),
            HumanMessage(f"Question: {state['question']}\n\nContext:\n{context}"),
        ]
    ).content
    return {"draft_answer": draft, "steps": ["GENERATE: draft written"]}


# ---------------------------------------------------------------- 6. output guardrail
def output_guardrail(state: RAGState) -> dict:
    answer, pii_hits = mask_pii(state["draft_answer"])
    score, ungrounded = grounding_score(answer, state.get("context") or [])
    intent = state.get("sensitive_intent", "none")
    needs_review = intent != "none" or score < config.GROUNDING_THRESHOLD
    report = {
        "pii_masked": pii_hits,
        "grounding": round(score, 2),
        "ungrounded_numbers": ungrounded,
        "sensitive_intent": intent,
    }
    return {
        "draft_answer": answer,
        "guardrail_report": report,
        "needs_review": needs_review,
        "steps": [f"OUTPUT_GUARDRAIL: {report}"],
    }


# ---------------------------------------------------------------- 7. human review / finalise
def human_review(state: RAGState) -> dict:
    """Runs only AFTER the graph is resumed; state['review'] was set by main.py."""
    r = state.get("review") or {}
    decision = r.get("decision")
    if decision == "approve":
        final = state["draft_answer"]
    elif decision == "edit":
        final = r.get("edited", state["draft_answer"])
    else:
        note = r.get("note", "")
        final = f"The answer was withheld by a reviewer. Note: {note}".strip()
    return {"final_answer": final, "steps": [f"HUMAN_REVIEW: {decision}"]}


def finalise(state: RAGState) -> dict:
    return {"final_answer": state["draft_answer"], "steps": ["FINALISE: auto-approved"]}
