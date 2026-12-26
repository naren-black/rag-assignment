# FlowDesk Agentic RAG

Internal product assistant for the fictional FlowDesk helpdesk. A LangGraph
research agent searches five PDFs, a cross-encoder reranks the hits, guardrails
check the question and the answer, and the graph pauses for a human when the
question asks for a discount, refund, or roadmap promise.

## Setup

```bash
uv venv .venv
source .venv/bin/activate
uv pip install -r requirements.txt
echo "OPENAI_API_KEY=..." > .env
python -m ingest.ingest
```

## Ask a question

```bash
python main.py "How much does the Growth plan cost per agent?"
python main.py --auto-approve "Can we give a non-profit startup 70% off the Growth plan?"
```

`main.py` streams each finished node, then prints the steps, searches, and answer.
If the graph pauses, it asks you to approve, edit, or reject.

## MCP server

The same graph is also available as MCP tools: `ask_flowdesk` and `review_flowdesk`.

```bash
.venv/bin/python mcp_server.py
```

To inspect it:

```bash
npx @modelcontextprotocol/inspector .venv/bin/python mcp_server.py
```

The server keeps paused runs in memory, so leave it running between `ask_flowdesk`
and `review_flowdesk`.
