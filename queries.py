import config
import db


def tomorrow_schedule(visit_date=None):
    day = visit_date or config.tomorrow()
    sql = """
        SELECT t.name, s.slot, c.name, v.appliance, v.issue, s.status, s.reason
        FROM schedule s
        JOIN technicians t ON t.id = s.tech_id
        JOIN visits v ON v.id = s.visit_id
        JOIN customers c ON c.id = v.customer_id
        WHERE s.visit_date = %s
        ORDER BY t.id, s.slot
    """
    with db.pg_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(sql, (day,))
            return cur.fetchall()


def human_cases():
    col = db.mongo_db()["decision_logs"]
    return list(col.find({"needs_human": True}, {"_id": 0}))


if __name__ == "__main__":
    print(f"--- Tomorrow's Schedule ({config.tomorrow()}) ---")
    for tech, slot, cust, app, issue, status, reason in tomorrow_schedule():
        print(f"{tech:14} | {slot} | {cust:14} | {app:15} | {status:9} | {reason}")

    print("\n--- Cases Sent to Human (MongoDB) ---")
    cases = human_cases()
    if not cases:
        print("(none yet)")
    for doc in cases:
        print(doc)
