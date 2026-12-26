"""Wire the nodes into a LangGraph with a retry loop and a human-review interrupt."""

from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, StateGraph

from agents.nodes import (
    finalise,
    generate,
    grade_context,
    human_review,
    input_guardrail,
    output_guardrail,
    rerank_node,
    research_agent,
)
from core import config
from core.state import RAGState


def after_input(state: RAGState) -> str:
    return "allowed" if state["input_allowed"] else "blocked"


def after_grade(state: RAGState) -> str:
    # Retry only while the grader is unsatisfied AND we still have rounds left.
    # Without the attempts check the graph can loop until GraphRecursionError.
    if state["grade"] == "INSUFFICIENT" and state["attempts"] < config.MAX_RESEARCH_ROUNDS:
        return "retry"
    return "answer"


def after_output(state: RAGState) -> str:
    return "needs_review" if state["needs_review"] else "passed"


def build_graph():
    g = StateGraph(RAGState)
    for name, fn in [
        ("input_guardrail", input_guardrail),
        ("research_agent", research_agent),
        ("rerank", rerank_node),
        ("grade_context", grade_context),
        ("generate", generate),
        ("output_guardrail", output_guardrail),
        ("human_review", human_review),
        ("finalise", finalise),
    ]:
        g.add_node(name, fn)

    g.add_edge(START, "input_guardrail")
    g.add_conditional_edges(
        "input_guardrail",
        after_input,
        {"allowed": "research_agent", "blocked": END},
    )
    g.add_edge("research_agent", "rerank")
    g.add_edge("rerank", "grade_context")
    g.add_conditional_edges(
        "grade_context",
        after_grade,
        {"retry": "research_agent", "answer": "generate"},
    )
    g.add_edge("generate", "output_guardrail")
    g.add_conditional_edges(
        "output_guardrail",
        after_output,
        {"passed": "finalise", "needs_review": "human_review"},
    )
    g.add_edge("finalise", END)
    g.add_edge("human_review", END)

    return g.compile(
        checkpointer=MemorySaver(),
        interrupt_before=["human_review"],
    )
