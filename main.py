import sys
import config
import db
from graph.flow import build_graph


def run_visit(visit_id: int, inputs=None, interactive: bool = False):
    v = db.get_visit(visit_id)
    if not v:
        raise ValueError(f"Visit {visit_id} not found")
    app = build_graph()
    state = {
        "visit_id": v["visit_id"],
        "customer_id": v["customer_id"],
        "customer_name": v["customer_name"],
        "visit_date": str(v["visit_date"]),
        "current_slot": v["slot"],
        "do_not_call": v["do_not_call"],
        "inputs": list(inputs or []),
        "interactive": interactive,
        "retries": 0,
        "clarify_count": 0,
        "not_home_asked": False,
        "not_home_slot_tries": 0,
        "slot_tries": 0,
        "rag_done": False,
        "path": [],
        "transcript": [],
    }
    return app.invoke(state)


def demo_scripted():
    cases = [
        ("confirm", 1, ["1", "Confirm for 09-11, AC not cooling, near Apollo."]),
        ("cancel", 2, ["2"]),
        ("reschedule", 3, ["3", "Move to 14-16, microwave not heating, near Mall."]),
        ("key 7", 4, ["7", "7"]),
        ("no answer", 5, ["", ""]),
    ]
    print("--- Scripted Stage 4 Demo ---")
    for label, vid, inp in cases:
        res = run_visit(vid, inputs=inp)
        print(f"[{label:10}] path={' -> '.join(res['path'])} | decision={res.get('decision')} | reason={res.get('reason')}")

    # Verify call_responses rows written for all 5
    with db.pg_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT visit_id, status, key_pressed, retry_no FROM call_responses ORDER BY id")
            rows = cur.fetchall()
    print(f"\ncall_responses rows ({len(rows)}):")
    for r in rows:
        print(" ", r)

    # Verify do_not_call customer is skipped on next run
    v6 = db.get_visit(6)
    db.set_dnd(v6["customer_id"], True)
    res_dnd = run_visit(6, inputs=["1"])
    print(f"\n[dnd skip  ] path={' -> '.join(res_dnd['path'])} | decision={res_dnd.get('decision')} | reason={res_dnd.get('reason')}")


if __name__ == "__main__":
    if "--interactive" in sys.argv:
        vid = int(input("Visit ID: "))
        res = run_visit(vid, interactive=True)
        for m in res["transcript"]:
            print(f"{m['role']}: {m['text']}")
        print(f"\nDone | path={' -> '.join(res['path'])} | decision={res.get('decision')} | reason={res.get('reason')}")
    elif "--trace-ok" in sys.argv:
        res = run_visit(1, inputs=["1", "Confirm for 09-11, AC not cooling, near Apollo Hospital."])
        print(f"[trace-ok  ] path={' -> '.join(res['path'])} | decision={res.get('decision')} | reason={res.get('reason')}")
    elif "--trace-fail" in sys.argv:
        config.GROQ_MODEL = "invalid-model-for-langsmith-trace"
        res = run_visit(4, inputs=["1", "Confirm for 11-13, fridge leaking, near Mall.", "11-13"])
        print(f"[trace-fail] path={' -> '.join(res['path'])} | decision={res.get('decision')} | reason={res.get('reason')}")
    else:
        demo_scripted()
