# confirmkaro Agent Flow

Matches the compiled LangGraph in `graph/flow.py` + `graph/nodes.py`, plus the batch scheduler in `decide.py`.

```mermaid
flowchart TD
    Start([Start Visit Call]) --> Call[call node]

    Call -->|"do_not_call already true"| EndSkip([END: skipped_dnd])
    Call -->|"DND phrase"| Handoff[handoff node]
    Call -->|"1 confirm / 3 reschedule"| Detail[detail node]
    Call -->|"2 cancel"| DecideStub[decide node]
    Call -->|"wrong_key / no_answer, retries < MAX_RETRIES"| Call
    Call -->|"wrong_key / no_answer, retries >= MAX_RETRIES (no_answer holds slot)"| Handoff

    Detail -->|"save do_not_call first, then urgent"| Handoff
    Detail -->|"do_not_call (do not auto-cancel)"| Handoff
    Detail -->|"not_home (ask cancel/reschedule)"| Detail
    Detail -->|"not_home -> cancel"| DecideStub
    Detail -->|"not_home -> unclear"| Handoff
    Detail -->|"question (not yet answered)"| Rag[rag node]
    Detail -->|"unclear / missing slot, clarify_count < 1"| Detail
    Detail -->|"still unclear"| Handoff
    Detail -->|"slot full, slot_tries < 2"| Detail
    Detail -->|"slot full, no alternate"| Handoff
    Detail -->|"slot confirmed or moved in transaction"| DecideStub

    Rag -->|"found=true OR found=false (human ticket logged)"| Detail

    DecideStub --> EndOk([END: log transcript & decision])
    Handoff --> EndHuman([END: needs_human=true])

    EndOk --> Batch["decide.py (runs ONCE after all 10 calls)"]
    Batch --> Waitlist["Call next waiting-list customer for each freed slot"]
    Waitlist --> Final[(Final Postgres schedule + Mongo decision_logs)]
```

## Key Safety & Loop Guards

- **Retry limit (`MAX_RETRIES=2`)**: max 2 attempts per call (1 initial + 1 retry).
- **Clarification guard (`clarify_count`)**: asks at most 1 clarifying question for vague times.
- **Not-home guard (`not_home_asked`)**: asks `"cancel or reschedule?"` once.
- **Full-slot guard (`slot_tries`)**: offers free slots at most twice before human handoff.
- **RAG guard (`rag_done`)**: answers a question once, logs a human ticket if unknown, and always returns to `detail` for normal slot checks.
- **Error guard**: any node exception routes to `handoff` instead of crashing the run.
