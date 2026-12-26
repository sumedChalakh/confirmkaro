import config
import db


def freed_slots(day):
    """Return (tech_id, slot) pairs that were cancelled and are currently free."""
    with db.pg_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT DISTINCT s.tech_id, s.slot
                FROM schedule s
                WHERE s.visit_date = %s
                  AND s.status = 'cancelled'
                  AND NOT EXISTS (
                      SELECT 1 FROM schedule b
                      WHERE b.tech_id = s.tech_id
                        AND b.visit_date = %s
                        AND b.slot = s.slot
                        AND b.status IN ('booked', 'held')
                  )
                ORDER BY s.slot, s.tech_id
                """,
                (day, day),
            )
            return cur.fetchall()


def _next_waitlist(day, slot):
    with db.pg_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT w.id, w.customer_id, c.name, w.appliance, w.issue, w.preferred_slot, c.do_not_call
                FROM waiting_list w
                JOIN customers c ON c.id = w.customer_id
                WHERE w.status = 'waiting'
                ORDER BY (w.preferred_slot = %s) DESC, w.id
                """,
                (slot,),
            )
            return cur.fetchall()


def _book_waitlist(w_id, cid, appliance, issue, day, tech_id, slot, reason):
    with db.pg_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO visits (customer_id, appliance, issue, visit_date, slot, status)
                VALUES (%s, %s, %s, %s, %s, 'confirmed')
                RETURNING id
                """,
                (cid, appliance, issue, day, slot),
            )
            vid = cur.fetchone()[0]
            cur.execute(
                """
                INSERT INTO schedule (visit_id, tech_id, visit_date, slot, status, reason)
                VALUES (%s, %s, %s, %s, 'booked', %s)
                """,
                (vid, tech_id, day, slot, reason),
            )
            cur.execute(
                "UPDATE waiting_list SET status = 'booked' WHERE id = %s",
                (w_id,),
            )
        conn.commit()
    return vid


def build_schedule(day=None, waitlist_replies=None):
    """Plain Python batch scheduler. Runs once after all 10 calls."""
    day = day or config.tomorrow()
    replies = list(waitlist_replies) if waitlist_replies is not None else []
    actions = []

    for tech_id, slot in freed_slots(day):
        candidates = _next_waitlist(day, slot)
        filled = False
        for w_id, cid, name, appliance, issue, pref, dnd in candidates:
            if dnd:
                db.save_call(None, cid, "", "", "skipped_dnd", 0)
                db.save_decision(None, cid, "skipped_dnd", f"Waitlist {name} flagged do_not_call", needs_human=False)
                continue

            reply = replies.pop(0) if replies else "1"
            if reply == "1":
                db.save_call(None, cid, "1", reply, "waitlist_confirmed", 1)
                reason = f"Waitlist {name} confirmed freed slot {slot}"
                try:
                    vid = _book_waitlist(w_id, cid, appliance, issue, day, tech_id, slot, reason)
                except Exception:
                    continue
                db.save_decision(vid, cid, "waitlist_filled", reason, needs_human=False, meta={"slot": slot, "tech_id": tech_id})
                actions.append(("waitlist_filled", name, slot, reason))
                filled = True
                break
            elif reply == "2":
                db.save_call(None, cid, "2", reply, "waitlist_declined", 1)
                with db.pg_conn() as conn:
                    with conn.cursor() as cur:
                        cur.execute("UPDATE waiting_list SET status = 'declined' WHERE id = %s", (w_id,))
                    conn.commit()
                db.save_decision(None, cid, "waitlist_declined", f"Waitlist {name} declined slot {slot}", needs_human=False)
                actions.append(("waitlist_declined", name, slot, f"Declined slot {slot}"))
            else:
                db.save_call(None, cid, "", reply, "waitlist_no_answer", 1)
                with db.pg_conn() as conn:
                    with conn.cursor() as cur:
                        cur.execute("UPDATE waiting_list SET status = 'called' WHERE id = %s", (w_id,))
                    conn.commit()
                db.save_decision(None, cid, "waitlist_no_answer", f"Waitlist {name} did not answer for {slot}", needs_human=False)

        if not filled:
            db.save_decision(None, None, "slot_open", f"No waitlist customer confirmed slot {slot} (tech {tech_id})", needs_human=False)

    return actions


def duplicate_slots(day=None):
    day = day or config.tomorrow()
    with db.pg_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT tech_id, visit_date, slot, COUNT(*)
                FROM schedule
                WHERE visit_date = %s AND status = 'booked'
                GROUP BY tech_id, visit_date, slot
                HAVING COUNT(*) > 1
                """,
                (day,),
            )
            return cur.fetchall()
