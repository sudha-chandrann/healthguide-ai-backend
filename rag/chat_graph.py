from langgraph.graph import END, START, StateGraph

from .graph import (
    QAState,
    abstain_node,
    context_node,
    generate_node,
    retrieve_node,
    validate_node,
)
from .llm import CHAT_PROMPT, ROUTER_PROMPT, get_chat_llm, get_router_llm
import logging

logger = logging.getLogger(__name__)

ROLES = {"user": "human", "assistant": "ai"}


class ChatState(QAState, total=False):
    message: str
    history: list
    kind: str


def past(state):
    return [(ROLES[role], text[:1500]) for role, text in state["history"]]

def route_node(state):
    try:
        route = get_router_llm().invoke(
            [("system", ROUTER_PROMPT), *past(state), ("human", state["message"])]
        )
    except Exception:
        logger.warning("Routing failed; searching the documents", exc_info=True)
        route = None

    if route is None:
        # Safer path: treat as a health question. Keep the previous question
        # so that follow-ups such as "how is it treated?" still make sense.
        asked = [text for role, text in state["history"] if role == "user"]
        question = "\n".join(asked[-1:] + [state["message"]])
        return {"kind": "health", "question": question}

    question = route.standalone_question.strip() or state["message"] # type: ignore
    return {"kind": route.kind, "question": question} # type: ignore

def general_node(state):
    reply = get_chat_llm().invoke(
        [("system", CHAT_PROMPT), *past(state), ("human", state["message"])]
    )
    return {"answer": reply.text, "citations": [], "answered": True}


def build_chat_graph():
    graph = StateGraph(ChatState)
    graph.add_node("route", route_node)
    graph.add_node("general", general_node)
    graph.add_node("retrieve", retrieve_node)
    graph.add_node("build_context", context_node)
    graph.add_node("generate", generate_node)
    graph.add_node("validate", validate_node)
    graph.add_node("abstain", abstain_node)

    graph.add_edge(START, "route")
    graph.add_conditional_edges(
        "route",
        lambda s: "general" if s["kind"] == "general" else "retrieve",
        ["general", "retrieve"],
    )
    graph.add_conditional_edges(
        "retrieve",
        lambda s: "build_context" if s["chunks"] else "abstain",
        ["build_context", "abstain"],
    )
    graph.add_conditional_edges(
        "build_context",
        lambda s: "generate" if s["sources"] else "abstain",
        ["generate", "abstain"],
    )
    graph.add_edge("generate", "validate")
    for name in ("general", "validate", "abstain"):
        graph.add_edge(name, END)
    return graph.compile()


chat_graph = build_chat_graph()