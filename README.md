# confirmkaro

Text-simulated AI agent system that calls customers to confirm tomorrow's home appliance repair visits, collects problem/landmark/slot details in English, Hindi, or Hinglish, answers FAQ/price questions with RAG, escalates unsafe or unclear cases to a human, and builds tomorrow's technician schedule without double booking. Uses mock data only.

## Tech Stack

- Python 3.11+
- LangGraph & LangChain (`langchain-groq`, `langchain-community`)
- FAISS + `sentence-transformers` (local multilingual embeddings)
- LangSmith (tracing)
- PostgreSQL 16 & MongoDB 7 (via Docker Compose)

## Project Structure

- `config.py` — loads keys, model names, DB URLs, slots, and `MAX_RETRIES` from `.env`
- `docker-compose.yml` — Postgres 16 and MongoDB 7 containers
- `schema.sql` — PostgreSQL schema + partial unique index `uq_schedule_booked_slot`
- `db.py` — PostgreSQL and MongoDB helpers (including transactional `move_slot`)
- `seed.py` — idempotent seed: 3 technicians, 10 visits for tomorrow (`09-11` fully booked), 4 waiting-list customers; clears the 3 Mongo collections
- `queries.py` — SQL schedule query and MongoDB human-cases query
- `data/faq.md`, `data/prices.md` — FAQ and inspection-charge knowledge base (no final repair cost)
- `rag.py` — question-chunked FAISS retriever + `ChatGroq` structured output `{found, answer, source}`
- `extract.py` — Pydantic `Detail` schema + `ChatGroq` structured extraction + keyword safety/DND backup + 429 retry
- `data/finetune.jsonl` — 10 sample English/Hindi/Hinglish reply → JSON examples (no training)
- `graph/state.py`, `graph/nodes.py`, `graph/flow.py` — per-visit LangGraph state, nodes (`call`, `detail`, `rag`, `decide`, `handoff`), and conditional routing
- `graph/day_flow.py` — day-level LangGraph (`run_calls -> decide -> handoff`) that calls `decide.build_schedule` after all 10 visits
- `main.py` — scripted demo, `--interactive`, `--trace-ok`, and `--trace-fail`
- `decide.py` — plain Python batch scheduler filling freed slots from the waiting list only after explicit confirmation (no default confirm)
- `run_day.py` — runs `graph/day_flow.py` with explicit waiting-list replies
- `run_tests.py`, `results.md` — automated 11 test cases (the 8 required cases + waitlist no-reply, not-home reschedule retry limit, and urgent+DND at keypad step)
- `docs/flow.md` — Mermaid diagram of the graph
- `docs/integration.md` — one-page booking platform integration design

## Windows Setup & Run Commands

```powershell
# 1. Create .env from template and fill in your keys
Copy-Item .env.example .env
```

In `.env`, set:
- `GROQ_API_KEY` — your Groq API key
- `GROQ_MODEL` — e.g. `openai/gpt-oss-20b`
- `LANGSMITH_API_KEY` — your LangSmith key
- `LANGSMITH_ENDPOINT` — e.g. `https://aws.api.smith.langchain.com` (set this if your LangSmith workspace uses the AWS endpoint; otherwise omit or use default)
- `LLM_MAX_RETRIES`, `LLM_MAX_WAIT`, `DAY_CALL_DELAY` — rate-limit retry settings and delay between visits in `run_day.py`
- `PG_PORT` / `PG_URL` — default `5432`; if another local Postgres uses `5432`, set both to `5433`

```powershell
# 2. Start PostgreSQL and MongoDB
docker compose up -d

# 3. Install Python dependencies
pip install -r requirements.txt

# 4. Seed mock data (safe to re-run; clears Mongo collections)
python seed.py

# 5. Run individual component checks
python test_rag.py
python test_extract.py

# 6. Run the full day (10 calls + batch schedule + waitlist fill)
python run_day.py

# 7. View tomorrow's schedule (SQL) and human cases (MongoDB)
python queries.py

# 8. Run all 11 automated test cases (writes results.md)
python run_tests.py

# 9. Generate LangSmith traces (success & graceful failure)
python main.py --trace-ok
python main.py --trace-fail

# 10. Optional interactive call simulation
python main.py --interactive

# 11. Launch read-only Streamlit dashboard
streamlit run dashboard.py
```

### Verify Double-Booking Protection

```powershell
python seed.py
python -c "import config, db; db.book_slot(1, 1, config.tomorrow(), '09-11', 'dup test')"
```

Expected: `psycopg.errors.UniqueViolation` on `uq_schedule_booked_slot`.

## Why PostgreSQL vs MongoDB

| Database | Stores | Why |
|---|---|---|
| **PostgreSQL** | `customers` (with `do_not_call`), `technicians`, `visits`, `waiting_list`, `call_responses`, `schedule` | Structured relational data needing foreign keys, transactions, joins, and a hard uniqueness constraint to block double booking. |
| **MongoDB** | `transcripts`, `extractions`, `decision_logs` | Variable, semi-structured JSON documents (conversation turns, extracted fields, human tickets, and metadata) that fit naturally without rigid migrations. |

## PostgreSQL Schema & Double-Booking Prevention

Tables in `schema.sql`:
- `customers` (`id`, `name`, `phone`, `address`, `do_not_call`, `created_at`)
- `technicians` (`id`, `name`, `phone`, `skill`, `active`)
- `visits` (`id`, `customer_id`, `appliance`, `issue`, `visit_date`, `slot`, `landmark`, `status`, `needs_human`, `created_at`)
- `waiting_list` (`id`, `customer_id`, `appliance`, `issue`, `preferred_slot`, `status`, `created_at`)
- `call_responses` (`id`, `visit_id`, `customer_id`, `key_pressed`, `reply_text`, `status`, `retry_no`, `created_at`)
- `schedule` (`id`, `visit_id`, `tech_id`, `visit_date`, `slot`, `status`, `reason`, `created_at`)

Double booking is prevented at the database level with a **partial unique index**:

```sql
CREATE UNIQUE INDEX IF NOT EXISTS uq_schedule_booked_slot
ON schedule (tech_id, visit_date, slot)
WHERE status = 'booked';
```

Cancelled rows keep their history while allowing the freed `(tech_id, visit_date, slot)` to be reused for a rescheduled or waiting-list booking.

## Key Queries (`queries.py`)

**Tomorrow's schedule by technician (PostgreSQL):**

```sql
SELECT t.name, s.slot, c.name, v.appliance, v.issue, s.status, s.reason
FROM schedule s
JOIN technicians t ON t.id = s.tech_id
JOIN visits v ON v.id = s.visit_id
JOIN customers c ON c.id = v.customer_id
WHERE s.visit_date = %s
ORDER BY t.id, s.slot;
```

**Cases sent to a human (MongoDB):**

```python
db.mongo_db()["decision_logs"].find({"needs_human": True}, {"_id": 0})
```

Example saved document in `decision_logs`:

```json
{
  "visit_id": 6,
  "customer_id": 6,
  "decision": "handoff",
  "reason": "Urgent safety issue (burning/smoke/sparks/shock)",
  "needs_human": true,
  "meta": {}
}
```

## Notes & Known Limits

- Text simulation only; live telephony (Twilio/Exotel) and speech-to-text/TTS are planned (see `docs/integration.md`).
- `MAX_RETRIES=2` counts total call attempts (1 initial + 1 retry).
- `HuggingFaceEmbeddings` from `langchain_community` logs a deprecation warning but runs cleanly.
- `data/finetune.jsonl` contains 10 sample training pairs only; no fine-tuning is performed.
