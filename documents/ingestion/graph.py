import logging

from langgraph.graph import END, START, StateGraph

from . import nodes

logger = logging.getLogger(__name__)

STAGES = [
    nodes.load_pdf,
    nodes.extract_text,
    nodes.clean_text,
    nodes.split_text,
    nodes.embed_chunks,
    nodes.store_chunks,
    nodes.mark_completed,
]


def safe(stage):
    def run(state):
        try:
            return stage(state)
        except nodes.IngestionError as exc:
            return {"error": str(exc)}
        except Exception:
            logger.exception("Stage %s failed", stage.__name__)
            return {"error": f"Processing failed at stage: {stage.__name__}."}

    return run


def route(state):
    return "failed" if state.get("error") else "ok"


def build_graph():
    graph = StateGraph(nodes.IngestionState)
    for stage in STAGES:
        graph.add_node(stage.__name__, safe(stage))
    graph.add_node("mark_failed", nodes.mark_failed)

    names = [stage.__name__ for stage in STAGES]
    graph.add_edge(START, names[0])
    for current, following in zip(names, names[1:] + [END]):
        graph.add_conditional_edges(
            current, route, {"ok": following, "failed": "mark_failed"}
        )
    graph.add_edge("mark_failed", END)
    return graph.compile()


ingestion_graph = build_graph()