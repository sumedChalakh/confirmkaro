import pandas as pd
import streamlit as st
import config
import db
import queries

st.set_page_config(page_title="confirmkaro Dashboard", layout="wide")


def load_visits(day):
    with db.pg_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT v.id, c.id, c.name, v.appliance, v.slot, v.status, v.needs_human, c.do_not_call
                FROM visits v
                JOIN customers c ON c.id = v.customer_id
                WHERE v.visit_date = %s
                ORDER BY v.id
                """,
                (day,),
            )
            return cur.fetchall()


def load_techs():
    with db.pg_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT name FROM technicians WHERE active = TRUE ORDER BY id")
            return [r[0] for r in cur.fetchall()]


def load_dups(day):
    with db.pg_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT COUNT(*) FROM (
                    SELECT tech_id, visit_date, slot
                    FROM schedule
                    WHERE visit_date = %s AND status = 'booked'
                    GROUP BY tech_id, visit_date, slot
                    HAVING COUNT(*) > 1
                ) d
                """,
                (day,),
            )
            return cur.fetchone()[0]


def load_calls():
    with db.pg_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT cr.id, cr.visit_id, c.name, cr.key_pressed, cr.reply_text, cr.status, cr.retry_no, cr.created_at
                FROM call_responses cr
                JOIN customers c ON c.id = cr.customer_id
                ORDER BY cr.id
                """
            )
            return cur.fetchall()


def load_mongo_for_visit(visit_id):
    mdb = db.mongo_db()
    tr = list(mdb["transcripts"].find({"visit_id": visit_id}, {"_id": 0}))
    ex = list(mdb["extractions"].find({"visit_id": visit_id}, {"_id": 0}))
    return tr, ex


def is_urgent(doc):
    reason = str(doc.get("reason", "")).lower()
    return any(w in reason for w in ("urgent", "burning", "smoke", "spark", "shock"))


def style_cell(val):
    if "(booked)" in val:
        return "background-color: #d4edda; color: #155724;"
    if "(held)" in val:
        return "background-color: #fff3cd; color: #856404;"
    return "background-color: #f8f9fa; color: #6c757d;"


def main():
    day = config.tomorrow()
    st.title(f"confirmkaro — Tomorrow's Schedule ({day})")
    st.caption("Read-only view of PostgreSQL and MongoDB data. No LLM calls, no writes.")

    try:
        visits = load_visits(day)
        sched = queries.tomorrow_schedule(day)
        techs = load_techs()
        dups = load_dups(day)
        calls = load_calls()
        cases = queries.human_cases()
    except Exception as err:
        st.error(f"Could not read databases: {err}")
        return

    cust_by_visit = {v[0]: v[2] for v in visits}
    total = len(visits)
    confirmed = sum(1 for v in visits if v[5] == "confirmed")
    rescheduled = sum(1 for v in visits if v[5] == "reschedule")
    cancelled = sum(1 for v in visits if v[5] == "cancelled")
    human_count = len({c.get("visit_id") for c in cases if c.get("visit_id") is not None})

    c1, c2, c3, c4, c5, c6 = st.columns(6)
    c1.metric("Total visits", total)
    c2.metric("Confirmed", confirmed)
    c3.metric("Rescheduled", rescheduled)
    c4.metric("Cancelled", cancelled)
    c5.metric("Sent to human", human_count)
    c6.metric("Duplicate bookings", dups)

    tab_sched, tab_human, tab_conv, tab_calls = st.tabs(
        ["Schedule", "Human queue", "Conversations", "Call log"]
    )

    with tab_sched:
        if not techs or not config.SLOTS:
            st.info("No technicians or slots found.")
        else:
            grid = {slot: {t: "" for t in techs} for slot in config.SLOTS}
            cancelled_rows = []
            for tech, slot, cust, app_name, issue, status, reason in sched:
                if status in ("booked", "held"):
                    if tech in grid.get(slot, {}):
                        grid[slot][tech] = f"{cust} ({status})"
                elif status == "cancelled":
                    cancelled_rows.append({
                        "Technician": tech,
                        "Slot": slot,
                        "Customer": cust,
                        "Appliance": app_name,
                        "Reason": reason,
                    })

            df = pd.DataFrame(grid, index=techs)
            df.index.name = "Technician"
            st.dataframe(df.style.map(style_cell), width="stretch")

            st.subheader("Cancelled rows")
            if cancelled_rows:
                st.dataframe(pd.DataFrame(cancelled_rows), width="stretch", hide_index=True)
            else:
                st.info("No cancelled rows for tomorrow.")

    with tab_human:
        if not cases:
            st.info("No cases sent to a human yet.")
        else:
            ordered = sorted(cases, key=lambda d: (0 if is_urgent(d) else 1, d.get("visit_id") or 0))
            rows = []
            for doc in ordered:
                vid = doc.get("visit_id")
                rows.append({
                    "Visit": vid,
                    "Customer": cust_by_visit.get(vid, "Unknown"),
                    "Urgent": "YES" if is_urgent(doc) else "no",
                    "Decision": doc.get("decision", ""),
                    "Reason": doc.get("reason", ""),
                })
            st.dataframe(pd.DataFrame(rows), width="stretch", hide_index=True)

    with tab_conv:
        if not visits:
            st.info("No visits found.")
        else:
            opts = {f"Visit {v[0]} — {v[2]} ({v[5]})": v[0] for v in visits}
            label = st.selectbox("Pick a visit", list(opts.keys()))
            vid = opts[label]
            transcripts, extractions = load_mongo_for_visit(vid)

            left, right = st.columns(2)
            with left:
                st.subheader("Transcript")
                if not transcripts:
                    st.info("No transcript saved for this visit.")
                else:
                    for doc in transcripts:
                        for turn in doc.get("turns", []):
                            role = "assistant" if turn.get("role") == "agent" else "user"
                            with st.chat_message(role):
                                st.write(turn.get("text", ""))
            with right:
                st.subheader("Extracted JSON")
                if not extractions:
                    st.info("No extracted JSON saved for this visit.")
                else:
                    for doc in extractions:
                        st.json(doc.get("data", {}))

    with tab_calls:
        if not calls:
            st.info("No call responses recorded yet.")
        else:
            call_df = pd.DataFrame(
                calls,
                columns=["ID", "Visit", "Customer", "Key", "Reply", "Status", "Retry", "Created at"],
            )
            st.dataframe(call_df, width="stretch", hide_index=True)


if __name__ == "__main__":
    main()
