from pathlib import Path
import psycopg
from pymongo import MongoClient
import config

SCHEMA_PATH = Path(__file__).parent / "schema.sql"


def pg_conn():
    return psycopg.connect(config.PG_URL)


def init_db():
    sql = SCHEMA_PATH.read_text(encoding="utf-8")
    with pg_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(sql)
        conn.commit()


def mongo_db():
    client = MongoClient(config.MONGO_URL)
    return client[config.MONGO_DB]


def save_call(visit_id, customer_id, key_pressed, reply_text, status, retry_no=0):
    with pg_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO call_responses (visit_id, customer_id, key_pressed, reply_text, status, retry_no)
                VALUES (%s, %s, %s, %s, %s, %s)
                RETURNING id
                """,
                (visit_id, customer_id, key_pressed, reply_text, status, retry_no),
            )
            row_id = cur.fetchone()[0]
        conn.commit()
    return row_id


def set_dnd(customer_id, value=True):
    with pg_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "UPDATE customers SET do_not_call = %s WHERE id = %s",
                (value, customer_id),
            )
        conn.commit()


def book_slot(visit_id, tech_id, visit_date, slot, reason=""):
    with pg_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO schedule (visit_id, tech_id, visit_date, slot, status, reason)
                VALUES (%s, %s, %s, %s, 'booked', %s)
                RETURNING id
                """,
                (visit_id, tech_id, visit_date, slot, reason),
            )
            sched_id = cur.fetchone()[0]
        conn.commit()
    return sched_id


def get_free_slots(visit_date, slots=None):
    all_slots = slots or config.SLOTS
    with pg_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT COUNT(*) FROM technicians WHERE active = TRUE")
            tech_count = cur.fetchone()[0]
            cur.execute(
                """
                SELECT slot, COUNT(*)
                FROM schedule
                WHERE visit_date = %s AND status = 'booked'
                GROUP BY slot
                """,
                (visit_date,),
            )
            taken = dict(cur.fetchall())
    return [s for s in all_slots if taken.get(s, 0) < tech_count]


def save_transcript(visit_id, customer_id, turns):
    col = mongo_db()["transcripts"]
    return col.insert_one({
        "visit_id": visit_id,
        "customer_id": customer_id,
        "turns": turns,
    }).inserted_id


def save_extraction(visit_id, customer_id, data):
    col = mongo_db()["extractions"]
    return col.insert_one({
        "visit_id": visit_id,
        "customer_id": customer_id,
        "data": data,
    }).inserted_id


def save_decision(visit_id, customer_id, decision, reason, needs_human=False, meta=None):
    col = mongo_db()["decision_logs"]
    return col.insert_one({
        "visit_id": visit_id,
        "customer_id": customer_id,
        "decision": decision,
        "reason": reason,
        "needs_human": needs_human,
        "meta": meta or {},
    }).inserted_id


def get_visit(visit_id):
    with pg_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT v.id, v.customer_id, c.name, v.visit_date, v.slot, c.do_not_call, v.status
                FROM visits v
                JOIN customers c ON c.id = v.customer_id
                WHERE v.id = %s
                """,
                (visit_id,),
            )
            row = cur.fetchone()
    if not row:
        return None
    return {
        "visit_id": row[0],
        "customer_id": row[1],
        "customer_name": row[2],
        "visit_date": row[3],
        "slot": row[4],
        "do_not_call": row[5],
        "status": row[6],
    }


def update_visit(visit_id, status=None, needs_human=None, problem=None, landmark=None, slot=None):
    sets, vals = [], []
    if status is not None:
        sets.append("status = %s")
        vals.append(status)
    if needs_human is not None:
        sets.append("needs_human = %s")
        vals.append(needs_human)
    if problem is not None:
        sets.append("issue = %s")
        vals.append(problem)
    if landmark is not None:
        sets.append("landmark = %s")
        vals.append(landmark)
    if slot is not None:
        sets.append("slot = %s")
        vals.append(slot)
    if not sets:
        return
    vals.append(visit_id)
    with pg_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(f"UPDATE visits SET {', '.join(sets)} WHERE id = %s", tuple(vals))
        conn.commit()


def set_schedule_status(visit_id, visit_date, status, reason=""):
    with pg_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                UPDATE schedule
                SET status = %s, reason = %s
                WHERE visit_id = %s AND visit_date = %s AND status IN ('booked', 'held')
                """,
                (status, reason, visit_id, visit_date),
            )
        conn.commit()


def move_slot(visit_id, visit_date, new_slot, reason="Rescheduled"):
    """Move a visit's booked schedule row to a free tech in new_slot inside one transaction."""
    with pg_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT id FROM technicians t
                WHERE t.active = TRUE
                  AND NOT EXISTS (
                      SELECT 1 FROM schedule s
                      WHERE s.tech_id = t.id AND s.visit_date = %s AND s.slot = %s AND s.status = 'booked'
                  )
                ORDER BY t.id
                LIMIT 1
                """,
                (visit_date, new_slot),
            )
            tech = cur.fetchone()
            if not tech:
                return None
            tech_id = tech[0]
            cur.execute(
                """
                UPDATE schedule
                SET status = 'cancelled', reason = 'Moved to ' || %s
                WHERE visit_id = %s AND visit_date = %s AND status IN ('booked', 'held')
                """,
                (new_slot, visit_id, visit_date),
            )
            cur.execute(
                """
                INSERT INTO schedule (visit_id, tech_id, visit_date, slot, status, reason)
                VALUES (%s, %s, %s, %s, 'booked', %s)
                RETURNING id
                """,
                (visit_id, tech_id, visit_date, new_slot, reason),
            )
            sched_id = cur.fetchone()[0]
            cur.execute(
                "UPDATE visits SET slot = %s, status = 'reschedule' WHERE id = %s",
                (new_slot, visit_id),
            )
        conn.commit()
    return sched_id

