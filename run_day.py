import config
import db
import decide
import queries
from main import run_visit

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


def run_day():
    day = config.tomorrow()
    print(f"=== Running 10 calls for {day} ===")
    for vid, inputs in DAY_SCRIPT:
        res = run_visit(vid, inputs=inputs)
        print(f"Visit {vid:2} | path={' -> '.join(res['path']):30} | {res.get('decision'):11} | {res.get('reason')}")

    print("\n=== Batch Decision Agent (filling freed slots from waiting list) ===")
    actions = decide.build_schedule(day, waitlist_replies=["2", "1", "1"])
    for act in actions:
        print(" ", act)

    dups = decide.duplicate_slots(day)
    print(f"\nDuplicate booked slots: {len(dups)}")

    print(f"\n=== Final Schedule by Technician ({day}) ===")
    for tech, slot, cust, app, issue, status, reason in queries.tomorrow_schedule(day):
        print(f"{tech:14} | {slot} | {cust:15} | {app:15} | {status:9} | {reason}")

    print("\n=== Human Escalation Queue (MongoDB) ===")
    for doc in queries.human_cases():
        print(f"visit={doc.get('visit_id')} | decision={doc.get('decision')} | reason={doc.get('reason')}")


if __name__ == "__main__":
    run_day()
