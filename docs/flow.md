# confirmkaro Agent Flow

Matches the compiled LangGraph graphs in `graph/flow.py` (per-visit call/detail flow) and `graph/day_flow.py` (full-day batch flow).

## 1. Per-Visit Graph (`graph/flow.py`)

```mermaid
flowchart TD
    Start([Start Visit Call]) --> Call[call node]

    Call -->|"do_not_call already true"| EndSkip([END: skipped_dnd])
    Call -->|"urgent safety phrase at keypad (saves DND too if present)"| Handoff[handoff node]
    Call -->|"DND phrase"| Handoff
    Call -->|"1 confirm / 3 reschedule"| Detail[detail node]
    Call -->|"2 cancel"| DecideLog[decide node: logs call outcome]
    Call -->|"wrong_key / no_answer, retries < MAX_RETRIES"| Call
    Call -->|"wrong_key / no_answer, retries >= MAX_RETRIES (no_answer holds slot)"| Handoff

    Detail -->|"save do_not_call first, then urgent"| Handoff
    Detail -->|"do_not_call (do not auto-cancel)"| Handoff
    Detail -->|"not_home (ask cancel/reschedule)"| Detail
    Detail -->|"not_home -> cancel"| DecideLog
    Detail -->|"not_home -> reschedule, no slot (tries < 1)"| Detail
    Detail -->|"not_home -> reschedule, no slot (tries >= 1)"| Handoff
    Detail -->|"not_home -> unclear"| Handoff
    Detail -->|"question (not yet answered)"| Rag[rag node]
    Detail -->|"unclear / missing slot, clarify_count < 1"| Detail
    Detail -->|"still unclear"| Handoff
    Detail -->|"slot full, slot_tries < 2"| Detail
    Detail -->|"slot full, no alternate"| Handoff
    Detail -->|"slot confirmed or moved in transaction"| DecideLog

    Rag -->|"found=true OR found=false (human ticket logged)"| Detail

    DecideLog --> EndOk([END: transcript & outcome saved])
    Handoff --> EndHuman([END: needs_human=true])
```

## 2. Full-Day Graph (`graph/day_flow.py`)

```mermaid
flowchart LR
    DStart([Start Day Run]) --> RunCalls[run_calls node: runs 10 visit graphs]
    RunCalls --> BatchDecide["decide node: calls decide.build_schedule (explicit waitlist replies only)"]
    BatchDecide -->|"human_cases non-empty"| DayHandoff[handoff node: human escalation queue]
    BatchDecide -->|"no human cases"| DEnd([END])
    DayHandoff --> DEnd
```

## Key Safety & Loop Guards

- **Retry limit (`MAX_RETRIES=2`)**: max 2 attempts per call (1 initial + 1 retry).
- **Clarification guard (`clarify_count`)**: asks at most 1 clarifying question for vague times.
- **Not-home guard (`not_home_asked`, `not_home_slot_tries`)**: asks `"cancel or reschedule?"` once, and asks for a reschedule slot at most once before escalating to a human.
- **Full-slot guard (`slot_tries`)**: offers free slots at most twice before human handoff.
- **RAG guard (`rag_done`)**: answers a question once, logs a human ticket if unknown, and always returns to `detail` for normal slot checks.
- **Urgent + DND at keypad & detail**: plain-Python keyword check always catches burning/smoke/sparks/shock and opt-out phrases even at the keypad step or if the LLM fails.
- **Waitlist confirmation**: empty/missing waitlist reply is treated as **not confirmed** (no default `"1"`), so a freed slot is never booked without explicit confirmation.
- **Error guard**: any node exception routes to `handoff` instead of crashing the run.
