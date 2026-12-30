import re
from typing import TypedDict

from langgraph.graph import END, START, StateGraph

from .context import build_context
from .llm import SYSTEM_PROMPT, get_llm
from .retriever import retrieve

ABSTAIN = "I don't have sufficient evidence in the uploaded documents to answer that."


class QAState(TypedDict, total=False):
    question: str
    chunks: list
    context: str
    sources: list
    result: object
    answer: str
    citations: list
    answered: bool


def retrieve_node(state):
    return {"chunks": retrieve(state["question"])}


def context_node(state):
    context, sources = build_context(state["chunks"])
    return {"context": context, "sources": sources}


def generate_node(state):
    message = f"CONTEXT:\n{state['context']}\n\nQUESTION:\n{state['question']}"
    result = get_llm().invoke([("system", SYSTEM_PROMPT), ("human", message)])
    return {"result": result}


def abstain_node(state):
    return {"answered": False, "answer": ABSTAIN, "citations": []}


def validate_node(state):
    result = state["result"]
    if result is None or not result.sufficient:
        return abstain_node(state)

    known = {source["label"]: source for source in state["sources"]}
    brackets = " ".join(re.findall(r"\[([^\]]*)\]", result.answer))
    inline = set(re.findall(r"S\d+", brackets))
    used = inline | {label.strip("[] ") for label in result.citations}
    if not inline or not used <= set(known):
        return abstain_node(state)

    clean_answer = re.sub(r"[ \t]*\[[^\]]*S\d+[^\]]*\]", "", result.answer)
    return {
        "answered": True,
        "answer": clean_answer,
        "citations": [known[label] for label in known if label in used],
    }


def build_graph():
    graph = StateGraph(QAState)
    graph.add_node("retrieve", retrieve_node)
    graph.add_node("build_context", context_node)
    graph.add_node("generate", generate_node)
    graph.add_node("validate", validate_node)
    graph.add_node("abstain", abstain_node)

    graph.add_edge(START, "retrieve")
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
    graph.add_edge("validate", END)
    graph.add_edge("abstain", END)
    return graph.compile()


qa_graph = build_graph()