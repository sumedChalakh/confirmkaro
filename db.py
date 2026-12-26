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
