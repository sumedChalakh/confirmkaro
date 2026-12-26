import sys
from pathlib import Path
import config
import db
import decide
import seed
from main import run_visit

RESULTS_PATH = Path(__file__).parent / "results.md"


def reset_and_seed():
    with db.pg_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "TRUNCATE call_responses, schedule, waiting_list, visits, technicians, customers RESTART IDENTITY CASCADE"
            )
        conn.commit()
    seed.seed()


def call_statuses(visit_id):
    with db.pg_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT status, key_pressed FROM call_responses WHERE visit_id = %s ORDER BY id",
                (visit_id,),
            )
            return cur.fetchall()


def visit_status(visit_id):
    with db.pg_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT status, needs_human FROM visits WHERE id = %s", (visit_id,))
            return cur.fetchone()


def customer_dnd(customer_id):
    with db.pg_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT do_not_call FROM customers WHERE id = %s", (customer_id,))
            return cur.fetchone()[0]


def schedule_status(visit_id):
    with db.pg_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT status, slot FROM schedule WHERE visit_id = %s ORDER BY id DESC LIMIT 1",
                (visit_id,),
            )
            return cur.fetchone()


def has_agent_text(res, phrase):
    low = phrase.lower()
    return any(t["role"] == "agent" and low in t["text"].lower() for t in res.get("transcript", []))


def clean_cell(text):
    return str(text).replace("|", "/")


def run_case(num, title, vid, inputs, check_fn):
    reset_and_seed()
    res = run_visit(vid, inputs=inputs)
    ok, err = True, ""
    try:
        check_fn(res)
    except AssertionError as e:
        ok, err = False, str(e)

    vstat, nh = visit_status(vid)
    human = "yes" if (res.get("needs_human") or res.get("human_ticket") or nh) else "no"
    reason = res.get("reason", "")
    if err:
        reason = f"{reason} (FAIL: {err})"
    row = {
        "case": f"{num}. {title}",
        "input": "; ".join(repr(x) for x in inputs),
        "path": " -> ".join(res["path"]),
        "db_status": vstat,
        "human": human,
        "reason": reason,
        "result": "PASS" if ok else "FAIL",
    }
    print(f"[Case {num}] {row['result']} | {row['path']} | db={vstat} | human={human} | {reason}")
    return row


def run_waitlist_no_reply_case():
    reset_and_seed()
    res = run_visit(2, inputs=["2"])  # frees Amit's 09-11 slot
    actions = decide.build_schedule(config.tomorrow(), waitlist_replies=[])
    ok, err = True, ""
    try:
        assert not any(a[0] == "waitlist_filled" for a in actions), f"waitlist booked without reply: {actions}"
        with db.pg_conn() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT COUNT(*) FROM schedule WHERE tech_id = 2 AND visit_date = %s AND slot = '09-11' AND status = 'booked'",
                    (config.tomorrow(),),
                )
                assert cur.fetchone()[0] == 0, "freed slot was booked without confirmation"
    except AssertionError as e:
        ok, err = False, str(e)

    reason = "No waitlist reply -> slot NOT booked"
    if err:
        reason = f"{reason} (FAIL: {err})"
    row = {
        "case": "9. Waitlist no reply",
        "input": "visit 2 cancels; waitlist_replies=[]",
        "path": " -> ".join(res["path"]) + " -> decide(batch)",
        "db_status": "cancelled",
        "human": "no",
        "reason": reason,
        "result": "PASS" if ok else "FAIL",
    }
    print(f"[Case 9] {row['result']} | {row['path']} | db=cancelled | human=no | {reason}")
    return row


def main():
    only = None
    if "--case" in sys.argv:
        idx = sys.argv.index("--case")
        only = int(sys.argv[idx + 1])

    rows = []

    def add(num, fn):
        if only is None or only == num:
            rows.append(fn())

    # Case 1: Presses 7
    def c1(res):
        assert res["path"] == ["call", "call", "handoff"], f"path={res['path']}"
        cs = call_statuses(1)
        assert len(cs) == 2 and all(s == "wrong_key" for s, _ in cs), f"calls={cs}"
        assert res["needs_human"] is True
    add(1, lambda: run_case(1, "Presses 7", 1, ["7", "7"], c1))

    # Case 2: No answer
    def c2(res):
        assert res["path"] == ["call", "call", "handoff"], f"path={res['path']}"
        cs = call_statuses(2)
        assert len(cs) == 2 and all(s == "no_answer" for s, _ in cs), f"calls={cs}"
        assert visit_status(2)[0] == "held"
        assert schedule_status(2)[0] == "held"
    add(2, lambda: run_case(2, "No answer", 2, ["", ""], c2))

    # Case 3: Pressed 1, then "Actually, I will not be home" -> asks cancel/reschedule
    def c3(res):
        assert has_agent_text(res, "cancel or reschedule"), "did not ask cancel or reschedule"
        assert visit_status(3)[0] != "confirmed", "left as confirmed"
        assert res["decision"] == "cancelled", f"decision={res.get('decision')}"
    add(3, lambda: run_case(3, "Not home after pressing 1", 3, ["1", "Actually, I will not be home.", "cancel"], c3))

    # Case 4: Vague time -> one clarifying Q -> still vague -> human
    def c4(res):
        assert res["clarify_count"] == 1, f"clarify_count={res.get('clarify_count')}"
        assert res["path"] == ["call", "detail", "detail", "handoff"], f"path={res['path']}"
        assert res["needs_human"] is True
    add(4, lambda: run_case(4, "Vague time after lunch", 4, ["1", "Come sometime after lunch, maybe.", "Sometime later maybe."], c4))

    # Case 5: Asks for full slot 09-11 (Visit 4 is in 11-13)
    def c5(res):
        assert has_agent_text(res, "is full") and has_agent_text(res, "available slots"), "did not offer free slots"
        assert decide.duplicate_slots(config.tomorrow()) == [], "double booking detected"
        assert schedule_status(4) == ("booked", "14-16"), f"schedule={schedule_status(4)}"
    add(5, lambda: run_case(5, "Full slot 09-11", 4, ["3", "Move to 09-11, fridge leaking, near Mall.", "14-16 works, fridge leaking, near Mall."], c5))

    # Case 6: Burning smell
    def c6(res):
        assert has_agent_text(res, "stop using") and has_agent_text(res, "unplug"), "missing safety message"
        assert res["path"] == ["call", "detail", "handoff"], f"path={res['path']}"
        assert res["needs_human"] is True
    add(6, lambda: run_case(6, "Burning smell", 6, ["1", "There is a burning smell from my RO!"], c6))

    # Case 7: Unknown repair cost
    def c7(res):
        assert "rag" in res["path"], f"path={res['path']}"
        assert res.get("human_ticket") is True, "no human ticket created"
        assert visit_status(7)[0] == "confirmed", f"db status={visit_status(7)}"
        assert schedule_status(7)[0] == "booked", f"schedule={schedule_status(7)}"
    add(7, lambda: run_case(7, "Unknown repair cost", 7, ["1", "14-16 works, AC gas refill, near DLF. How much will the repair cost?"], c7))

    # Case 8: Do not call me again
    def c8(res):
        assert customer_dnd(res["customer_id"]) is True, "do_not_call not saved"
        assert visit_status(8)[0] == "booked", f"visit auto-cancelled: {visit_status(8)}"
        assert res["needs_human"] is True
        again = run_visit(8, inputs=["1"])
        assert again["call_status"] == "skipped_dnd", f"re-dialed DND customer: {again}"
    add(8, lambda: run_case(8, "Do not call me again", 8, ["1", "Do not call me again."], c8))

    # Case 9: Waitlist no reply -> do NOT book freed slot
    add(9, run_waitlist_no_reply_case)

    # Case 10: Not home -> reschedule without slot twice -> retry limit -> handoff
    def c10(res):
        assert res.get("not_home_slot_tries", 0) == 1, f"not_home_slot_tries={res.get('not_home_slot_tries')}"
        assert res["path"] == ["call", "detail", "detail", "detail", "handoff"], f"path={res['path']}"
        assert res["needs_human"] is True
    add(10, lambda: run_case(10, "Not home reschedule retry limit", 3, ["1", "Actually, I will not be home.", "reschedule please", "reschedule please"], c10))

    # Case 11: Burning smell typed at keypad step (plus DND saved)
    def c11(res):
        assert res["path"] == ["call", "handoff"], f"path={res['path']}"
        assert res["call_status"] == "urgent", f"call_status={res.get('call_status')}"
        assert has_agent_text(res, "stop using") and has_agent_text(res, "unplug"), "missing safety message"
        assert customer_dnd(res["customer_id"]) is True, "DND not saved with urgent at keypad"
        assert res["needs_human"] is True
    add(11, lambda: run_case(11, "Urgent + DND at keypad step", 6, ["There is a burning smell, do not call me again!"], c11))

    if only is None:
        # Write results.md (sanitize '|' inside every cell)
        lines = [
            "# Test Results (11 Cases)",
            "",
            "| Case | Customer Input | Node Path | DB Status | Human | Reason | Result |",
            "|---|---|---|---|---|---|---|",
        ]
        for r in rows:
            lines.append(
                f"| {clean_cell(r['case'])} | {clean_cell(r['input'])} | `{clean_cell(r['path'])}` | `{clean_cell(r['db_status'])}` | {clean_cell(r['human'])} | {clean_cell(r['reason'])} | **{r['result']}** |"
            )
        RESULTS_PATH.write_text("\n".join(lines) + "\n", encoding="utf-8")

    passed = sum(1 for r in rows if r["result"] == "PASS")
    suffix = f" Wrote {RESULTS_PATH.name}." if only is None else ""
    print(f"\nSummary: {passed}/{len(rows)} PASS.{suffix}")
    if passed != len(rows):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
