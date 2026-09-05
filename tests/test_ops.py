from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from agents.graph import classify, start_run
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
