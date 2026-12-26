"""MCP wrapper around the FlowDesk LangGraph.

The graph still does the work. This server only exposes two tools:
ask_flowdesk starts a run, and review_flowdesk resumes a paused run.

Inspect locally:
    npx @modelcontextprotocol/inspector .venv/bin/python mcp_server.py
"""

import uuid

from mcp.server.mcpserver import MCPServer

from graph.pipeline import build_graph

mcp = MCPServer("flowdesk-rag")
graph = build_graph()


def _cfg(thread_id: str) -> dict:
    return {"configurable": {"thread_id": thread_id}}


def _snapshot(thread_id: str) -> dict:
    state = graph.get_state(_cfg(thread_id))
    values = state.values
    paused = state.next == ("human_review",)
    result = {
        "thread_id": thread_id,
        "status": "needs_review" if paused else "complete",
        "steps": values.get("steps", []),
        "searches": values.get("search_log", []),
        "guardrail_report": values.get("guardrail_report"),
        "sensitive_intent": values.get("sensitive_intent"),
    }
    if paused:
        result["draft_answer"] = values.get("draft_answer")
    else:
        result["final_answer"] = values.get("final_answer")
    return result


@mcp.tool()
def ask_flowdesk(question: str) -> dict:
    """Ask the FlowDesk assistant a product question.

    Returns a thread_id. If status is needs_review, call review_flowdesk
    with that thread_id before the answer is final.
    """
    thread_id = str(uuid.uuid4())
    graph.invoke(
        {
            "question": question,
            "attempts": 0,
            "candidates": [],
            "search_log": [],
            "steps": [],
        },
        _cfg(thread_id),
    )
    return _snapshot(thread_id)


@mcp.tool()
def review_flowdesk(
    thread_id: str,
    decision: str,
    note: str = "",
    edited: str = "",
) -> dict:
    """Resume a paused FlowDesk run.

    decision must be approve, edit, or reject. edited is required for edit.
    """
    decision = decision.strip().lower()
    if decision not in {"approve", "edit", "reject"}:
        return {"error": "decision must be approve, edit, or reject"}

    state = graph.get_state(_cfg(thread_id))
    if state.next != ("human_review",):
        return {"error": "this thread is not waiting for human review", "thread_id": thread_id}

    review = {"decision": decision, "note": note}
    if decision == "edit":
        if not edited.strip():
            return {"error": "edited is required when decision is edit"}
        review["edited"] = edited

    graph.update_state(_cfg(thread_id), {"review": review})
    graph.invoke(None, _cfg(thread_id))
    return _snapshot(thread_id)


def main() -> None:
    mcp.run()


if __name__ == "__main__":
    main()
