"""Three real mock runs for the README."""

from pathlib import Path

from agents.graph import get_trace, resume_run, start_run
from mock_backend.db import init_db
from tools.commerce import set_db


def main() -> None:
    db = str(Path("data") / "walkthrough.db")
    Path(db).unlink(missing_ok=True)
    set_db(db)
    init_db(db)
    cases = [
        ("small", "Please refund ORD-1001, the mug arrived chipped."),
        ("large", "I need a refund for ORD-1003, the chair is unusable."),
        ("escalation", "This is unacceptable. I am furious about ORD-1017 and want a manager."),
    ]
    for name, msg in cases:
        out = start_run(msg, db)
        if out["status"] == "awaiting_approval":
            out = resume_run(out["run_id"], None, approved=True, db_path=db)
        trace = get_trace(out["run_id"], db)
        print("===", name, out["status"], "===")
        print("resolution:", out["state"].get("resolution"))
        print("nodes:", [s["node"] for s in trace["steps"]])


if __name__ == "__main__":
    main()
