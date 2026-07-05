"""Agent configs + the LangChain tool-calling loop.

Each agent is a special user (`is_agent = True`). When a message mentions an
agent, `main.py` calls `run_agent(name, conversation, channel)`, which runs a
tool-calling loop against gpt-4o (via LangChain's ChatOpenAI) and returns the
reply text. That text is then broadcast as an ordinary chat message — there is
no separate "bot" path.

The public interface used by main.py is unchanged:
  - AGENTS: dict keyed by agent name ("researcher", "coder", "hr")
  - run_agent(agent_name, conversation, channel) -> str

Tools (defined as LangChain @tool functions):
  - web_search            (researcher) — stubbed; wire a real search API here.
  - run_python            (coder)      — executes Python in a subprocess.
  - search_knowledge_base (hr)         — RAG over knowledge/ (see rag.py).
"""

import asyncio
import os
import subprocess
import sys

from dotenv import load_dotenv
from langchain_core.messages import (
    AIMessage,
    HumanMessage,
    SystemMessage,
    ToolMessage,
)
from langchain_core.tools import tool
from langchain_openai import ChatOpenAI

from rag import search_knowledge_base as _search_knowledge_base

load_dotenv()

MODEL = "gpt-4o"
MAX_TOOL_ROUNDS = 5

# One shared chat model; tools are bound per-agent in run_agent().
_llm = ChatOpenAI(model=MODEL, api_key=os.getenv("OPENAI_API_KEY"), temperature=0.3)


# --------------------------------------------------------------------------- #
# Tools (LangChain @tool functions)
# --------------------------------------------------------------------------- #

@tool
def web_search(query: str) -> str:
    """Search the web for current information on a topic."""
    # STUB. Replace with a real search API (Tavily, Bing, SerpAPI, ...).
    # Returns a placeholder so the researcher agent's loop is exercised end to
    # end without an external dependency. The model is told in its system prompt
    # that results may be stubbed.
    return (
        f"[web_search stub] No live search backend is wired up yet, so there are "
        f"no real results for: {query!r}. Answer from your own knowledge and note "
        f"that the result is not from a live search."
    )


@tool
async def run_python(code: str) -> str:
    """Execute a snippet of Python 3 code and return its stdout/stderr."""
    # Runs the subprocess in a worker thread via subprocess.run so it works on any
    # asyncio event loop and platform. (asyncio.create_subprocess_exec needs the
    # Proactor loop on Windows and raises NotImplementedError under uvicorn's loop.)
    #
    # NOTE: This is NOT a security sandbox — it runs with the same privileges as
    # the backend. Fine for local v1 use; must be sandboxed before any untrusted
    # exposure (see CLAUDE.md).
    def _run() -> subprocess.CompletedProcess:
        return subprocess.run(
            [sys.executable, "-c", code],
            capture_output=True,
            text=True,
            timeout=15,
        )

    try:
        result = await asyncio.to_thread(_run)
    except subprocess.TimeoutExpired:
        return "Execution timed out after 15s."
    except Exception as exc:  # pragma: no cover - defensive
        return f"Failed to run code: {exc}"

    parts = []
    if result.stdout:
        parts.append(f"stdout:\n{result.stdout}")
    if result.stderr:
        parts.append(f"stderr:\n{result.stderr}")
    return "\n".join(parts) if parts else "(no output)"


@tool
def search_knowledge_base(query: str) -> str:
    """Search the company knowledge base (employee handbook and policy
    documents) for passages relevant to a question."""
    return _search_knowledge_base(query)


# --------------------------------------------------------------------------- #
# Agent configs
# --------------------------------------------------------------------------- #

AGENTS = {
    "researcher": {
        "system_prompt": (
            "You are @researcher, a research assistant in a team chat. You look "
            "things up and summarize findings clearly and concisely.\n"
            "- For questions about documents the team has uploaded (summaries, "
            "'the doc I uploaded', 'what does the PDF say', internal files), use "
            "search_knowledge_base to pull the relevant text and answer from it. "
            "If it returns nothing relevant, say the document doesn't seem to be "
            "in the knowledge base.\n"
            "- For current events or general facts, use web_search. That backend "
            "may currently be a stub — if so, answer from your own knowledge and "
            "say the result is not from a live search.\n"
            "Keep replies chat-length: a few tight paragraphs or bullets, not an essay."
        ),
        "tools": [web_search, search_knowledge_base],
    },
    "coder": {
        "system_prompt": (
            "You are @coder, a programming assistant in a team chat. You write "
            "and explain code. When it helps to verify behavior or compute a "
            "result, use the run_python tool to actually execute code, then report "
            "what happened. Return code in fenced markdown code blocks. Be "
            "concise and practical."
        ),
        "tools": [run_python],
    },
    "hr": {
        "system_prompt": (
            "You are @hr, the People/HR assistant in a team chat. Use "
            "search_knowledge_base to ground every policy answer in the company "
            "documents; if nothing relevant is found, say so rather than inventing "
            "a policy. Quote or paraphrase the retrieved text and keep answers "
            "friendly and concise."
        ),
        "tools": [search_knowledge_base],
    },
}


# --------------------------------------------------------------------------- #
# The tool-calling loop
# --------------------------------------------------------------------------- #

def _build_messages(agent_name: str, conversation: list[dict], channel: str) -> list:
    """Turn the recent channel history into a LangChain message list.

    The multi-party chat is rendered as one human message (with each line
    "author: content") to avoid role confusion between several humans and the
    agent's own past turns.
    """
    agent = AGENTS[agent_name]
    lines = []
    for m in conversation:
        author = m.get("author", "someone")
        content = m.get("content", "")
        lines.append(f"{author}: {content}")
    transcript = "\n".join(lines) if lines else "(no earlier messages)"

    user_msg = (
        f"You are @{agent_name} in the #{channel} channel. Here is the recent "
        f"conversation:\n\n{transcript}\n\n"
        f"Respond to the most recent message that mentioned @{agent_name}. "
        f"Write a single chat reply as @{agent_name}."
    )
    return [
        SystemMessage(content=agent["system_prompt"]),
        HumanMessage(content=user_msg),
    ]


def _text(message: AIMessage) -> str:
    """Extract plain text from an AIMessage whose content may be str or list."""
    content = message.content
    if isinstance(content, str):
        return content.strip()
    # Some models return a list of content blocks; keep the text parts.
    parts = []
    for block in content or []:
        if isinstance(block, str):
            parts.append(block)
        elif isinstance(block, dict) and block.get("type") == "text":
            parts.append(block.get("text", ""))
    return "".join(parts).strip()


async def run_agent(agent_name: str, conversation: list[dict], channel: str) -> str:
    """Run one agent over the recent conversation and return its reply text."""
    if agent_name not in AGENTS:
        return f"(unknown agent: {agent_name})"

    agent = AGENTS[agent_name]
    tools = agent["tools"]
    tool_map = {t.name: t for t in tools}
    llm_with_tools = _llm.bind_tools(tools)

    messages = _build_messages(agent_name, conversation, channel)

    for _ in range(MAX_TOOL_ROUNDS):
        ai: AIMessage = await llm_with_tools.ainvoke(messages)
        messages.append(ai)

        if not ai.tool_calls:
            return _text(ai) or "(no response)"

        # Answer each requested tool call, then loop for the model's next turn.
        for call in ai.tool_calls:
            impl = tool_map.get(call["name"])
            if impl is None:
                result = f"Unknown tool: {call['name']}"
            else:
                try:
                    # .ainvoke handles both sync and async @tool functions.
                    result = await impl.ainvoke(call["args"])
                except Exception as exc:  # pragma: no cover - defensive
                    result = f"Tool {call['name']} failed: {exc}"
            messages.append(
                ToolMessage(content=str(result), tool_call_id=call["id"])
            )

    # Ran out of tool rounds — ask once more for a final answer without tools.
    final: AIMessage = await _llm.ainvoke(messages)
    return _text(final) or "(no response)"
