# confirmkaro: Build Plan (instructions for the coding agent)

Deadline: Monday 28 December 2026, about 6:55 PM IST. Submit by Monday afternoon.
Source of truth: the assignment PDF in this folder. If this plan and the PDF disagree, stop and tell me.

## Working rules (always follow)

1. Do ONE stage at a time. Never start the next stage on your own.
2. After building a stage, RUN its checks. A syntax check is not enough.
3. If anything is missing, broken or errors, fix it first and re-run ALL checks of that stage.
4. If you cannot fix it (needs my key, Docker, internet), stop and tell me exactly what to do. Never fake a result, hardcode an output or weaken a check to make it pass.
5. When all checks pass, report: files changed, commands run, real output, PASS/FAIL per check. Then update the Progress table and STOP.
6. Move on only when I say "go" or "next". Then read this file, pick the first stage not marked DONE, and do only that stage.
7. If I say "go" while the current stage has a failing check, do not advance. Fix it first.
8. Also re-run earlier checks that your change could break.

Code style: Python 3.11, simple code, short variable names, few comments. I must explain every line.
Keys, model names and settings live in .env and config.py. Never print or commit .env. Mock data only.

## Progress

| Stage | What | Status |
|---|---|---|
| 0 | Design | DONE |
| 1 | Databases and seed data | DONE |
| 2 | RAG | DONE |
| 3 | Extraction and JSONL | DONE |
| 4 | LangGraph, calling and detail agents | DONE |
| 5 | Decision agent and schedule | DONE |
| 6 | 8 test cases | DONE |
| 7 | LangSmith traces | VERIFY |
| 8 | Documents | DONE |
| 9 | Final check | DONE |

---

## Stage 2: RAG

If already built, only run the checks and fix failures.

- data/faq.md and data/prices.md: visit charge, service hours, appliances covered, warranty, cancel/reschedule policy, payment modes. No final repair cost anywhere.
- rag.py: chunk by question, multilingual HuggingFace embeddings (model in config), FAISS, LangChain.
- ChatGroq structured output: {found: bool, answer: str, source: str}. Answer only from retrieved text. Never guess a price.
- English, Hindi, Hinglish. LLM failure returns found=false.
- test_rag.py prints every result.

Checks:
- "What is the visit charge?" is found with the correct amount.
- "विज़िट चार्ज कितना है?" gives the same amount.
- "Payment UPI se kar sakte hain?" is found.
- "How much will the repair cost?" is NOT found.
- "Do you repair cars?" is not found, or a clear "no" backed by the FAQ.

## Stage 3: Extraction and JSONL

- extract.py with a Pydantic schema and with_structured_output: intent (confirm, cancel, reschedule, none), problem, landmark, slot (one of the config slots or null), slot_text, not_home, unclear, urgent, do_not_call, question, lang.
- Never guess. Missing values are null. "after lunch, maybe" gives slot=null, unclear=true.
- Burning smell, smoke, sparks or electric shock set urgent=true. Add a plain keyword check in Python too, so safety works even if the LLM fails.
- "Do not call me again" (also Hindi) sets do_not_call=true, with the same keyword backup.
- Retry on rate limit (429). On final failure, return unclear=true so it goes to a human.
- data/finetune.jsonl: 10 lines, Hindi and English and Hinglish, same JSON format as the schema. No training.
- test_extract.py.

Checks:
- One English, one Hindi, one Hinglish reply give correct JSON.
- "Come sometime after lunch, maybe", "Actually, I will not be home", burning smell, repair cost question and "Do not call me again" set the right fields.
- All 10 JSONL lines load with json.loads and validate against the schema.

## Stage 4: LangGraph, calling and detail agents

- graph/state.py, graph/nodes.py, graph/flow.py, main.py (interactive mode and scripted mode).
- Nodes: call, detail, rag, handoff (human), decide (stub until Stage 5). Use conditional edges.
- Call says: "Press 1 to confirm tomorrow's visit, 2 to cancel, 3 to reschedule." Each choice gets a suitable reply.
- Save EVERY response in Postgres call_responses, including no answer and wrong key. Save transcripts and extracted JSON in Mongo.
- Wrong key: reprompt once, then human. No answer: retry once, then human, slot stays held. Make the retry count match MAX_RETRIES and explain its meaning.
- Detail runs only for confirm or reschedule. It asks problem, landmark and preferred slot.
- Pressed 1 then "I will not be home": ask "cancel or reschedule?". Unclear answer goes to human.
- Vague time: ask ONE clarifying question, then human.
- Slot check happens here, during the call. Full slot: offer free slots. None works: human. A chosen slot is booked in one transaction by moving that visit's schedule row. If the unique index rejects it, offer the free slots again.
- Customer question: rag node, then continue the normal slot checks. Unknown answer: say so, create a human ticket, continue.
- Urgent: tell them to stop using the appliance, switch off and unplug it if safe, then human.
- do_not_call: save it first (even if also urgent), say goodbye, human checks the visit. Do not auto-cancel. A flagged customer is never called again.
- A node error goes to handoff, it never crashes the run.
- No infinite loops: every loop has a counter in state.

Checks (scripted mode, show the node path for each):
- confirm, cancel, reschedule, key 7, no answer.
- Each writes a call_responses row.
- A do_not_call customer is skipped on the next run.

## Stage 5: Decision agent and schedule

- Runs ONCE after all 10 calls (run_day.py runs the whole day).
- Plain Python rules. The LLM does not decide the schedule.
- 3 technicians, 4 slots. Keep confirmed bookings, free cancelled slots, hold no-answer slots.
- For each freed slot, call the next waiting-list customer and book ONLY after they confirm, inside a transaction. If they decline or don't answer, try the next one.
- Every choice (scheduled, held, cancelled, waitlist filled, human) gets a one-line reason saved in Mongo decision_logs.
- Urgent and unclear cases are listed for a human.
- Running it twice must not duplicate bookings.

Checks:
- Full day run prints the schedule by technician and the human queue with reasons.
- No (tech, date, slot) appears twice among booked rows.
- A cancellation is filled from the waiting list.
- queries.py shows the schedule and the human cases.

## Stage 6: The 8 test cases

- run_tests.py resets and seeds the database before each case, then writes results.md with: case, customer input, node path, DB status, human (yes/no), reason, PASS/FAIL. Each case has real assertions.

| Case | Input | Must happen |
|---|---|---|
| 1 | Presses 7 | Reprompt, then human; wrong key saved |
| 2 | No answer | Retry, then human; slot held |
| 3 | 1, then "Actually, I will not be home" | Asks cancel or reschedule; not left as confirmed |
| 4 | "Come sometime after lunch, maybe" | One clarifying question; still vague goes to human |
| 5 | Asks for full slot 09-11 | Offers free slots; no double booking |
| 6 | Burning smell | Safety message; urgent human case |
| 7 | "How much will the repair cost?" | Says it does not know; human ticket; visit still scheduled |
| 8 | "Do not call me again" | Flag saved; never called again; human checks visit |

Checks: all 8 PASS on two runs in a row.

## Stage 7: LangSmith traces

- Tracing is configured from .env, with project name confirmkaro.
- Successful trace: a confirm flow through detail and decide.
- Failed trace: run_tests.py or main.py flag that uses a bad model name. The LLM run shows as failed and the graph still ends in handoff.

Checks: I can see both traces in LangSmith. Ask me to confirm and to create the public share links. No keys or real phone numbers in traces.

## Stage 8: Documents

- README.md: what it does, Windows setup, run commands, why each data type is in PostgreSQL or MongoDB, table schema, the SQL schedule query, one saved Mongo document and the human-cases query, how double booking is prevented, known limits.
- docs/flow.md: Mermaid diagram matching the real graph.
- docs/integration.md: ONE page, no code: APIs, webhooks, database tables, idempotency, retries, timeouts and failure handling, one diagram.
- docs/review_notes.md (keep out of git): likely 20-minute review questions with simple answers.
- Describe only what the code really does. Mark planned things as planned.

Checks: every command in README runs as written; diagrams render; all paths exist.

## Stage 9: Final check

- Fresh start: docker compose down -v, up, install, seed, run_day.py, run_tests.py.
- .env, .venv and review_notes.md are not tracked by git. Search the repo and git history for API keys.
- Tick each item: repository with README, 3 minute demo video, two LangSmith traces, flow diagram, integration page, 8 test results, JSONL samples.
- Give me a 3 minute video script: confirm, burning smell, price question, final schedule, SQL query, Mongo query, traces.
- Draft the reply email to hr@shramii.com with my full name, Sumed Chalakh, and placeholders for links. I will send it myself.