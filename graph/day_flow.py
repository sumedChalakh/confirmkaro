import time
from typing import TypedDict
from langgraph.graph import StateGraph, END
import config
import decide
import queries
from main import run_visit


class DayState(TypedDict, total=False):
    day: str
    call_script: list[tuple[int, list[str]]]
    waitlist_replies: list[str]
    call_results: list[dict]
    actions: list[tuple]
    human_cases: list[dict]
    day_path: list[str]


def run_calls_node(state: DayState):
    results = []
    script = state.get("call_script", [])
    for idx, (vid, inputs) in enumerate(script):
        if idx > 0 and config.DAY_CALL_DELAY > 0:
            time.sleep(config.DAY_CALL_DELAY)
        res = run_visit(vid, inputs=inputs)
        results.append(res)
    return {
        "call_results": results,
        "day_path": list(state.get("day_path", [])) + ["run_calls"],
    }


def batch_decide_node(state: DayState):
    day = config.tomorrow()
    actions = decide.build_schedule(day, waitlist_replies=state.get("waitlist_replies", []))
    cases = queries.human_cases()
    return {
        "actions": actions,
        "human_cases": cases,
        "day_path": list(state.get("day_path", [])) + ["decide"],
    }


def day_handoff_node(state: DayState):
    return {
        "human_cases": queries.human_cases(),
        "day_path": list(state.get("day_path", [])) + ["handoff"],
    }


def _after_decide(state: DayState) -> str:
    return "handoff" if state.get("human_cases") else END


def build_day_graph():
    g = StateGraph(DayState)
    g.add_node("run_calls", run_calls_node)
    g.add_node("decide", batch_decide_node)
    g.add_node("handoff", day_handoff_node)

    g.set_entry_point("run_calls")
    g.add_edge("run_calls", "decide")
    g.add_conditional_edges("decide", _after_decide, {"handoff": "handoff", END: END})
    g.add_edge("handoff", END)
    return g.compile()
