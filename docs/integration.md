# Booking Platform Integration Design (1 Page)

This document shows how **confirmkaro** plugs into an existing home-appliance booking platform. No code changes are required in the booking UI; the agent runs as a separate confirmation service.

```mermaid
flowchart LR
    BP[Booking Platform] -->|"POST /v1/confirmations/batch (tomorrow's visits)"| API[ConfirmKaro API]
    API --> Q[Job Queue]
    Q --> W[LangGraph Worker]
    W -->|"Outbound Call / Webhook"| TEL[Telephony: Twilio / Exotel]
    TEL -->|"POST /webhooks/call-events (DTMF / transcript)"| API
    W --> PG[(PostgreSQL)]
    W --> MG[(MongoDB)]
    W -->|"POST /webhooks/booking-updates (confirmed / cancelled / rescheduled / handoff)"| BP
    W -->|"Urgent / Ticket Alert"| OPS[Human Ops Desk]
```

## 1. APIs & Webhooks

- **Booking Platform → ConfirmKaro**
  - `POST /v1/confirmations/batch` — submits tomorrow's visit IDs, customer contact, appliance, slot, and `do_not_call` flag.
  - `GET /v1/confirmations/{visit_id}` — returns current call status, assigned technician/slot, and handoff reason.
  - `POST /v1/dnd` — syncs opt-out changes from the platform immediately.
- **Telephony → ConfirmKaro (Webhooks)**
  - `POST /webhooks/call-events` — receives DTMF keypresses (`1`/`2`/`3`/`7`), call status (`no-answer`, `completed`), and ASR transcript chunks.
- **ConfirmKaro → Booking Platform (Webhooks)**
  - `POST /webhooks/booking-updates` — pushes final outcome (`confirmed`, `cancelled`, `rescheduled`, `held`, `waitlist_filled`, `handoff`) with a one-line reason and human-ticket flag.

## 2. Shared Database Ownership

- **PostgreSQL (system of record for scheduling)**: `customers` (including `do_not_call`), `technicians`, `visits`, `waiting_list`, `call_responses`, `schedule`. A partial unique index on `schedule(tech_id, visit_date, slot) WHERE status = 'booked'` prevents double booking even if two workers act simultaneously.
- **MongoDB (audit & conversation store)**: `transcripts`, `extractions`, and `decision_logs`. Ops desk reads `decision_logs` where `needs_human = true`.

## 3. Idempotency, Retries & Timeouts

- **Idempotency keys**: Every outbound batch request, telephony webhook, and booking-update webhook carries an `idempotency_key` (e.g., `visit_id + visit_date + event_type + attempt_no`). Duplicate webhooks return `200 OK` without repeating DB writes or re-dialing.
- **Retries**:
  - Telephony: `MAX_RETRIES=2` total attempts (1 initial + 1 retry) for `no-answer` or invalid keypress. After that, the slot stays `held` and escalates to a human.
  - LLM (Groq) / RAG: exponential backoff on HTTP `429` or transient errors (max 3 tries).
  - Outbound webhooks: retry with exponential backoff up to 5 times before placing in a dead-letter queue (DLQ).
- **Timeouts**:
  - Call answer timeout: 25 seconds per attempt.
  - LLM extraction timeout: 8 seconds; on timeout, falls back to keyword safety checks (`urgent`, `do_not_call`) + `unclear=true` → human handoff.

## 4. Failure Handling

- **Double-booking race**: Caught by Postgres `uq_schedule_booked_slot`; the worker rolls back and re-offers currently free slots.
- **LLM outage**: Plain Python keyword checks still catch burning smell/smoke/sparks/shock (`urgent`) and opt-out phrases (`do_not_call`). All other cases escalate to the human ops desk without crashing.
- **RAG miss or outage**: Returns `found=false`, creates a human ticket for the question, and still lets confirmed visits finish scheduling.
- **Webhook delivery failure**: Stored in DLQ and alerted to ops so the booking platform can reconcile from `GET /v1/confirmations/{visit_id}`.
- **DND & urgent enforcement**: Checked at **both** the keypad step and the detail step before any LLM call; once `do_not_call=true` is persisted, the customer is never dialed again (regular or waiting-list). Waiting-list customers are booked only on explicit confirmation (`1`); no reply leaves the slot unbooked.
- **Batch scheduling in LangGraph**: `graph/day_flow.py` runs `run_calls -> decide -> handoff` so the decision agent runs inside the graph after all 10 calls finish.
