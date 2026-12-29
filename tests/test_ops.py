from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from agents.graph import NotPending, classify, decide_run, get_trace, start_run
from mock_backend.db import init_db
from tools.commerce import order_lookup, process_refund, set_db


@pytest.fixture()
def db(tmp_path):
    path = str(tmp_path / "ops.db")
    set_db(path)
    init_db(path)
    return path


def test_lookup_known_order(db):
    row = order_lookup("ORD-1001")
    assert row["ok"] is True
    assert row["total"] == 18.0


def test_lookup_missing(db):
    assert order_lookup("ORD-0000")["ok"] is False


def test_refund_once(db):
    first = process_refund("ORD-1006", 12.0, "too small")
    second = process_refund("ORD-1006", 12.0, "again")
    assert first["ok"] is True
    assert second["ok"] is False


def test_classify_refund():
    assert classify("Please refund ORD-1001")["intent"] == "refund"


def test_classify_status():
    assert classify("Where is ORD-1002? shipping status")["intent"] == "order_status"


def test_classify_escalation():
    assert classify("This is unacceptable and I am furious about ORD-1003")["intent"] == "escalation"


def test_small_refund_auto(db):
    out = start_run("I want a refund for ORD-1001, mug chipped.", db)
    assert out["status"] == "completed"
    assert out["state"]["resolution"]["type"] == "refund"
    assert out["state"]["resolution"]["auto"] is True


def test_large_refund_pauses(db):
    out = start_run("Refund ORD-1003 please, chair broken.", db)
    assert out["status"] == "awaiting_approval"
    assert out["state"]["resolution"]["amount"] == 189.0


def test_escalation_creates_ticket(db):
    out = start_run("I am furious, this is the worst service, lawsuit incoming about ORD-1017", db)
    assert out["status"] == "completed"
    assert out["state"]["resolution"]["type"] == "escalation"


def test_api_submit():
    from api.app import app

    client = TestClient(app)
    res = client.post("/runs", json={"message": "Where is ORD-1011 status?"})
    assert res.status_code == 200
    assert res.json()["state"]["resolution"]["type"] == "status"


def test_health():
    from api.app import app

    assert TestClient(app).get("/health").json()["ok"] is True


@pytest.mark.parametrize("message", ["Thanks, ORD-1001 is a lovely mug!", "I do not want a refund for ORD-1001", "Please don't give me a refund, ORD-1001 is fine"])
def test_no_refund_unless_asked(db, message):
    out = start_run(message, db_path=db)
    assert out["state"]["resolution"]["type"] == "handoff"
    assert order_lookup("ORD-1001")["refunded"] == 0


def test_approval_continues_from_saved_state(db):
    paused = start_run("Refund ORD-1003", db_path=db)
    out = decide_run(paused["run_id"], True, db_path=db)  # a new connection, as after a restart
    assert out["state"]["resolution"]["type"] == "refund"
    assert order_lookup("ORD-1003")["refunded"] == 1
    nodes = [s["node"] for s in get_trace(paused["run_id"], db)["steps"]]
    assert nodes.count("intake") == 1 and nodes.count("order_lookup") == 1


def test_rejected_refund_cannot_be_approved_later(db):
    run_id = start_run("Refund ORD-1003", db_path=db)["run_id"]
    assert decide_run(run_id, False, db_path=db)["state"]["resolution"]["type"] == "rejected"
    with pytest.raises(NotPending):
        decide_run(run_id, True, db_path=db)
    assert order_lookup("ORD-1003")["refunded"] == 0


def test_only_one_decision_counts(db):
    run_id = start_run("Refund ORD-1003", db_path=db)["run_id"]
    decide_run(run_id, True, db_path=db)
    with pytest.raises(NotPending):
        decide_run(run_id, True, db_path=db)


def test_api_refuses_a_second_decision():
    from api.app import app

    client = TestClient(app)
    run = client.post("/runs", json={"message": "Refund ORD-1003"}).json()
    url = f"/runs/{run['run_id']}/decision"
    assert client.post(url, json={"approved": False}).status_code == 200
    assert client.post(url, json={"approved": True}).status_code == 409
