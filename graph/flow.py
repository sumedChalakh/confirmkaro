from langgraph.graph import StateGraph, END
from graph.state import State
from graph.nodes import call_node, detail_node, rag_node, decide_node, handoff_node


def _route(state: State) -> str:
    nxt = state.get("next_node", "end")
    return END if nxt == "end" else nxt


def build_graph():
    g = StateGraph(State)
    g.add_node("call", call_node)
    g.add_node("detail", detail_node)
    g.add_node("rag", rag_node)
    g.add_node("decide", decide_node)
    g.add_node("handoff", handoff_node)

    g.set_entry_point("call")
    for name in ("call", "detail", "rag", "decide", "handoff"):
        g.add_conditional_edges(
            name,
            _route,
            {
                "call": "call",
                "detail": "detail",
                "rag": "rag",
                "decide": "decide",
                "handoff": "handoff",
                END: END,
            },
        )
    return g.compile()
