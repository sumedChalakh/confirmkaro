import config
import db

TECHS = [
    ("Ravi Kumar", "9000000001", "AC & Fridge"),
    ("Amit Sharma", "9000000002", "Washing Machine"),
    ("Suresh Patel", "9000000003", "Microwave & RO"),
]

# (name, phone, address, appliance, issue, slot, tech_idx)
VISITS = [
    # 09-11 fully booked (all 3 techs)
    ("Anita Verma", "9100000001", "Sector 14, Gurgaon", "AC", "Not cooling", "09-11", 0),
    ("Rahul Mehta", "9100000002", "Sector 22, Gurgaon", "Washing Machine", "Drum stuck", "09-11", 1),
    ("Priya Nair", "9100000003", "DLF Phase 2", "Microwave", "Not heating", "09-11", 2),
    # 11-13 (3 techs)
    ("Vikram Singh", "9100000004", "Sector 45, Gurgaon", "Fridge", "Water leaking", "11-13", 0),
    ("Neha Gupta", "9100000005", "Sector 56, Gurgaon", "Washing Machine", "Loud noise", "11-13", 1),
    ("Karan Joshi", "9100000006", "Sohna Road", "RO", "Low flow", "11-13", 2),
    # 14-16 (2 techs)
    ("Meera Iyer", "9100000007", "DLF Phase 3", "AC", "Gas refill", "14-16", 0),
    ("Arjun Rao", "9100000008", "Sector 31, Gurgaon", "Washing Machine", "Drain issue", "14-16", 1),
    # 16-18 (2 techs)
    ("Sonia Kapoor", "9100000009", "Sector 50, Gurgaon", "Fridge", "Frost buildup", "16-18", 0),
    ("Deepak Yadav", "9100000010", "Golf Course Ext", "RO", "Filter change", "16-18", 2),
]

# (name, phone, address, appliance, issue, preferred_slot)
WAITLIST = [
    ("Ritu Malhotra", "9200000001", "Sector 15, Gurgaon", "AC", "Fan noise", "09-11"),
    ("Manish Tiwari", "9200000002", "Sector 29, Gurgaon", "Fridge", "Light not working", "11-13"),
    ("Kavita Das", "9200000003", "DLF Phase 4", "Microwave", "Spark inside", "14-16"),
    ("Nikhil Jain", "9200000004", "Sector 49, Gurgaon", "Washing Machine", "Won't spin", "16-18"),
]


def upsert_customer(cur, name, phone, address):
    cur.execute(
        """
        INSERT INTO customers (name, phone, address)
        VALUES (%s, %s, %s)
        ON CONFLICT (phone) DO UPDATE SET name = EXCLUDED.name, address = EXCLUDED.address
        RETURNING id
        """,
        (name, phone, address),
    )
    return cur.fetchone()[0]


def seed():
    db.init_db()
    day = config.tomorrow()

    with db.pg_conn() as conn:
        with conn.cursor() as cur:
            tech_ids = []
            for name, phone, skill in TECHS:
                cur.execute(
                    """
                    INSERT INTO technicians (name, phone, skill)
                    VALUES (%s, %s, %s)
                    ON CONFLICT (phone) DO UPDATE SET name = EXCLUDED.name, skill = EXCLUDED.skill
                    RETURNING id
                    """,
                    (name, phone, skill),
                )
                tech_ids.append(cur.fetchone()[0])

            for name, phone, address, appliance, issue, slot, t_idx in VISITS:
                cid = upsert_customer(cur, name, phone, address)
                cur.execute(
                    "SELECT id FROM visits WHERE customer_id = %s AND visit_date = %s",
                    (cid, day),
                )
                row = cur.fetchone()
                if row:
                    vid = row[0]
                else:
                    cur.execute(
                        """
                        INSERT INTO visits (customer_id, appliance, issue, visit_date, slot, status)
                        VALUES (%s, %s, %s, %s, %s, 'booked')
                        RETURNING id
                        """,
                        (cid, appliance, issue, day, slot),
                    )
                    vid = cur.fetchone()[0]

                cur.execute(
                    "SELECT id FROM schedule WHERE visit_id = %s AND visit_date = %s AND status = 'booked'",
                    (vid, day),
                )
                if not cur.fetchone():
                    cur.execute(
                        """
                        INSERT INTO schedule (visit_id, tech_id, visit_date, slot, status, reason)
                        VALUES (%s, %s, %s, %s, 'booked', 'Initial booking')
                        """,
                        (vid, tech_ids[t_idx], day, slot),
                    )

            for name, phone, address, appliance, issue, pref_slot in WAITLIST:
                cid = upsert_customer(cur, name, phone, address)
                cur.execute(
                    "SELECT id FROM waiting_list WHERE customer_id = %s",
                    (cid,),
                )
                if not cur.fetchone():
                    cur.execute(
                        """
                        INSERT INTO waiting_list (customer_id, appliance, issue, preferred_slot, status)
                        VALUES (%s, %s, %s, %s, 'waiting')
                        """,
                        (cid, appliance, issue, pref_slot),
                    )

        conn.commit()

    mdb = db.mongo_db()
    for name in ("transcripts", "extractions", "decision_logs"):
        mdb[name].delete_many({})

    print(f"Seeded 3 technicians, 10 visits for {day}, and 4 waiting-list customers.")


if __name__ == "__main__":
    seed()
