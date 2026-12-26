import json
from pathlib import Path
from extract import Detail, extract

JSONL_PATH = Path(__file__).parent / "data" / "finetune.jsonl"

TESTS = [
    ("EN confirm", "Confirm for 11-13, fridge is leaking, near City Mall."),
    ("HI confirm", "कल 14-16 में आ जाइए, एसी ठंडा नहीं कर रहा, राम मंदिर के पास।"),
    ("Hinglish confirm", "Kal 16-18 slot book kar do, microwave garam nahi ho raha, HDFC bank ke paas."),
    ("Vague time", "Come sometime after lunch, maybe."),
    ("Not home", "Actually, I will not be home."),
    ("Urgent", "There is a burning smell from my washing machine!"),
    ("Cost question", "How much will the repair cost?"),
    ("DND", "Do not call me again."),
]


def run_jsonl_check():
    lines = JSONL_PATH.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 10, f"Expected 10 JSONL lines, got {len(lines)}"
    for i, line in enumerate(lines, 1):
        row = json.loads(line)
        Detail.model_validate(row["output"])
    print(f"JSONL check PASS: {len(lines)} lines loaded and validated against Detail schema.\n")


def run_extract_checks():
    results = {}
    for label, text in TESTS:
        res = extract(text)
        results[label] = res
        print(f"[{label}] {text}")
        print(f"   -> {res}\n")

    assert results["EN confirm"]["slot"] == "11-13", "EN slot mismatch"
    assert results["HI confirm"]["slot"] == "14-16", "HI slot mismatch"
    assert results["Hinglish confirm"]["slot"] == "16-18", "Hinglish slot mismatch"
    assert results["Vague time"]["slot"] is None and results["Vague time"]["unclear"] is True, "Vague time check failed"
    assert results["Not home"]["not_home"] is True, "Not home check failed"
    assert results["Urgent"]["urgent"] is True, "Urgent check failed"
    assert results["Cost question"]["question"], "Cost question check failed"
    assert results["DND"]["do_not_call"] is True, "DND check failed"
    print("All extraction assertions PASS.")


if __name__ == "__main__":
    run_jsonl_check()
    run_extract_checks()
