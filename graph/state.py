from typing import TypedDict


class State(TypedDict, total=False):
    visit_id: int
    customer_id: int
    customer_name: str
    visit_date: str
    current_slot: str
    do_not_call: bool
    inputs: list[str]
    interactive: bool
    call_status: str
    retries: int
    clarify_count: int
    not_home_asked: bool
    not_home_slot_tries: int
    slot_tries: int
    rag_done: bool
    pending_question: str
    details: dict
    rag_result: dict
    free_slots: list[str]
    needs_human: bool
    human_ticket: bool
    decision: str
    reason: str
    prompt_override: str
    next_node: str
    path: list[str]
    transcript: list[dict]
    error: str
