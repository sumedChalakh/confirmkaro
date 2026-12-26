import config
import decide
import queries
from graph.day_flow import build_day_graph

# Scripted replies for all 10 visits booked for tomorrow
DAY_SCRIPT = [
    (1, ["1", "Confirm for 09-11, AC not cooling, near Apollo Hospital."]),
    (2, ["2"]),  # cancels 09-11 -> waitlist fills
    (3, ["1", "Actually, I will not be home.", "cancel"]),  # cancels 09-11 -> waitlist fills
    (4, ["1", "Come sometime after lunch, maybe.", "14-16 works, fridge leaking, near Metro."]),
    (5, ["3", "Move to 09-11 please, loud noise, near Park.", "16-18 works, washing machine loud noise, near Park."]),
    (6, ["1", "There is a burning smell from my RO!"]),
    (7, ["1", "How much will the repair cost? 14-16 works, AC gas refill, near DLF Mall."]),
    (8, ["1", "Do not call me again."]),
    (9, ["7", "7"]),
    (10, ["", ""]),
]

# Explicit waiting-list call replies (no default confirm)
WAITLIST_REPLIES = ["2", "1", "1", "1"]


def run_day():
    day = config.tomorrow()
    print(f"=== Running Day Graph for {day} ===")
    app = build_day_graph()
    out = app.invoke({
        "day": str(day),
        "call_script": DAY_SCRIPT,
        "waitlist_replies": list(WAITLIST_REPLIES),
        "day_path": [],
    })

    print(f"Day graph path: {' -> '.join(out['day_path'])}\n")
    for res in out["call_results"]:
        vid = res["visit_id"]
        print(f"Visit {vid:2} | path={' -> '.join(res['path']):38} | {res.get('decision'):11} | {res.get('reason')}")

    print("\n=== Batch Decision Actions (from LangGraph decide node) ===")
    for act in out["actions"]:
        print(" ", act)

    dups = decide.duplicate_slots(day)
    print(f"\nDuplicate booked slots: {len(dups)}")

    print(f"\n=== Final Schedule by Technician ({day}) ===")
    for tech, slot, cust, app_name, issue, status, reason in queries.tomorrow_schedule(day):
        print(f"{tech:14} | {slot} | {cust:15} | {app_name:15} | {status:9} | {reason}")

    print("\n=== Human Escalation Queue (MongoDB) ===")
    for doc in out["human_cases"]:
        print(f"visit={doc.get('visit_id')} | decision={doc.get('decision')} | reason={doc.get('reason')}")


if __name__ == "__main__":
    run_day()
