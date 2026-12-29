"""Checkpointed support graph (LangGraph-style nodes, edges, interrupt).

Implemented as an explicit state machine so Python 3.13 does not depend on a
moving LangGraph API. Checkpoints are SQLite rows keyed by run_id.
"""

from __future__ import annotations

import json
import re
import sqlite3
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

from tools.commerce import call_with_retry, create_ticket, order_lookup, process_refund

THRESHOLD = 50.0
ANGER = ("furious", "angry", "unacceptable", "lawsuit", "worst", "terrible", "never again")


NO_REFUND = re.compile(r"\b(?:do not|don't|dont|didn't|did not|never|no)\s+(?:\w+\s+){0,3}(?:refund|money back)")


class NotPending(Exception):
    """The run is not waiting for a decision."""


def _conn(path: str) -> sqlite3.Connection:
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute(
        """CREATE TABLE IF NOT EXISTS runs (
            id TEXT PRIMARY KEY, status TEXT, state TEXT, created_at TEXT, updated_at TEXT
        )"""
    )
    conn.execute(
        """CREATE TABLE IF NOT EXISTS traces (
            id INTEGER PRIMARY KEY AUTOINCREMENT, run_id TEXT, ts TEXT, node TEXT,
            tool TEXT, args TEXT, result TEXT, summary TEXT, latency_ms REAL, tokens INTEGER, cost_usd REAL
        )"""
    )
    conn.commit()
    return conn


def classify(message: str) -> dict:
    text = message.lower()
    order_ids = re.findall(r"ORD-\d{4}", message.upper())
    intent = "other"
    if any(w in text for w in ANGER) or "complain" in text:
        intent = "escalation"
    elif ("refund" in text or "money back" in text) and not NO_REFUND.search(text.replace("\u2019", "'")):
        intent = "refund"
    elif "where" in text or "status" in text or "ship" in text:
        intent = "order_status"
    return {
        "intent": intent,
        "order_id": order_ids[0] if order_ids else None,
        "reason": message.strip()[:240],
    }


def _trace(conn, run_id: str, node: str, **kwargs) -> None:
    conn.execute(
        """INSERT INTO traces (run_id, ts, node, tool, args, result, summary, latency_ms, tokens, cost_usd)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (
            run_id,
            datetime.now(timezone.utc).isoformat(),
            node,
            kwargs.get("tool"),
            json.dumps(kwargs.get("args")),
            json.dumps(kwargs.get("result")),
            kwargs.get("summary"),
            kwargs.get("latency_ms", 0),
            kwargs.get("tokens", 0),
            kwargs.get("cost_usd", 0),
        ),
    )
    conn.commit()


def _save(conn, run_id: str, status: str, state: dict) -> None:
    now = datetime.now(timezone.utc).isoformat()
    conn.execute(
        """INSERT INTO runs (id, status, state, created_at, updated_at)
           VALUES (?, ?, ?, ?, ?)
           ON CONFLICT(id) DO UPDATE SET status=excluded.status, state=excluded.state, updated_at=excluded.updated_at""",
        (run_id, status, json.dumps(state), now, now),
    )
    conn.commit()


def start_run(message: str, db_path: str = "data/ops.db") -> dict:
    """Run a new message until it finishes or needs a person."""
    run_id = str(uuid.uuid4())
    state = {"message": message, "entities": {}, "order": None, "resolution": None}
    conn = _conn(db_path)

    t0 = time.perf_counter()
    entities = classify(state["message"])
    state["entities"] = entities
    _trace(conn, run_id, "intake", summary=f"intent={entities['intent']}", latency_ms=(time.perf_counter() - t0) * 1000)

    if entities["intent"] == "escalation":
        summary = (
            f"ESCALATION for {entities.get('order_id') or 'unknown order'}: "
            f"customer tone flagged. Message: {state['message'][:300]}"
        )
        conn.commit()
        ticket = call_with_retry(create_ticket, order_id=entities.get("order_id") or "UNKNOWN", summary=summary)
        state["resolution"] = {"type": "escalation", "ticket": ticket, "internal_summary": summary}
        _trace(conn, run_id, "escalation", tool="create_ticket", args={"summary": summary}, result=ticket, summary=summary)
        _save(conn, run_id, "completed", state)
        conn.close()
        return {"run_id": run_id, "status": "completed", "state": state}

    if not entities["order_id"]:
        state["resolution"] = {"type": "need_order_id"}
        _trace(conn, run_id, "intake", summary="missing order id")
        _save(conn, run_id, "completed", state)
        conn.close()
        return {"run_id": run_id, "status": "completed", "state": state}

    t1 = time.perf_counter()
    order = call_with_retry(order_lookup, order_id=entities["order_id"])
    state["order"] = order
    _trace(
        conn,
        run_id,
        "order_lookup",
        tool="order_lookup",
        args={"order_id": entities["order_id"]},
        result=order,
        latency_ms=(time.perf_counter() - t1) * 1000,
        summary="lookup",
    )
    if not order.get("ok"):
        conn.commit()
        ticket = call_with_retry(create_ticket, order_id=entities["order_id"], summary="lookup failed twice")
        state["resolution"] = {"type": "tool_failure", "ticket": ticket}
        _save(conn, run_id, "completed", state)
        conn.close()
        return {"run_id": run_id, "status": "completed", "state": state}

    if entities["intent"] == "order_status":
        state["resolution"] = {
            "type": "status",
            "reply": f"Order {order['id']} is {order['status']}. Item: {order['item']}.",
        }
        _trace(conn, run_id, "resolution", summary=state["resolution"]["reply"])
        _save(conn, run_id, "completed", state)
        conn.close()
        return {"run_id": run_id, "status": "completed", "state": state}

    # Money moves only when the customer asked for it. Anything else goes to the team.
    if entities["intent"] != "refund":
        conn.commit()
        ticket = call_with_retry(create_ticket, order_id=order["id"], summary=f"Question about {order['id']}: {entities['reason']}")
        state["resolution"] = {"type": "handoff", "ticket": ticket}
        _trace(conn, run_id, "handoff", tool="create_ticket", args={"order_id": order["id"]}, result=ticket, summary="passed to the team")
        _save(conn, run_id, "completed", state)
        conn.close()
        return {"run_id": run_id, "status": "completed", "state": state}

    amount = float(order["total"])
    if amount >= THRESHOLD:
        state["resolution"] = {
            "type": "awaiting_approval",
            "amount": amount,
            "reason": entities["reason"],
        }
        _trace(conn, run_id, "resolution", summary=f"HITL pause refund ${amount:.2f}")
        _save(conn, run_id, "awaiting_approval", state)
        conn.close()
        return {"run_id": run_id, "status": "awaiting_approval", "state": state}

    return _refund(conn, run_id, state, amount, auto=True)


def decide_run(run_id: str, approved: bool, db_path: str = "data/ops.db") -> dict:
    """Continue a paused run from its saved state. Each run can be decided once."""
    conn = _conn(db_path)
    row = conn.execute("SELECT state FROM runs WHERE id = ?", (run_id,)).fetchone()
    if not row:
        conn.close()
        raise KeyError(run_id)
    # One UPDATE claims the run, so two people pressing Approve cannot both win.
    claimed = conn.execute("UPDATE runs SET status = 'deciding' WHERE id = ? AND status = 'awaiting_approval'", (run_id,)).rowcount
    conn.commit()
    if not claimed:
        conn.close()
        raise NotPending(run_id)
    state = json.loads(row["state"])
    _trace(conn, run_id, "decision", summary="approved" if approved else "rejected")
    if not approved:
        state["resolution"] = {"type": "rejected", "reply": "Human rejected the refund."}
        _save(conn, run_id, "completed", state)
        conn.close()
        return {"run_id": run_id, "status": "completed", "state": state}
    return _refund(conn, run_id, state, float(state["resolution"]["amount"]), auto=False)


def _refund(conn: sqlite3.Connection, run_id: str, state: dict, amount: float, auto: bool) -> dict:
    conn.commit()
    reason = state["entities"]["reason"]
    refund = call_with_retry(process_refund, order_id=state["order"]["id"], amount=amount, reason=reason)
    kind = "refund" if refund.get("ok") else "refund_failed"
    state["resolution"] = {"type": kind, "refund": refund, "auto": auto}
    _trace(conn, run_id, "resolution", tool="process_refund", args={"amount": amount}, result=refund, summary=kind)
    _save(conn, run_id, "completed", state)
    conn.close()
    return {"run_id": run_id, "status": "completed", "state": state}


def list_pending(db_path: str = "data/ops.db") -> list[dict]:
    conn = _conn(db_path)
    rows = conn.execute("SELECT id, state, updated_at FROM runs WHERE status = 'awaiting_approval'").fetchall()
    conn.close()
    return [{"run_id": r["id"], "state": json.loads(r["state"]), "updated_at": r["updated_at"]} for r in rows]


def get_trace(run_id: str, db_path: str = "data/ops.db") -> dict:
    conn = _conn(db_path)
    run = conn.execute("SELECT * FROM runs WHERE id = ?", (run_id,)).fetchone()
    traces = conn.execute("SELECT * FROM traces WHERE run_id = ? ORDER BY id", (run_id,)).fetchall()
    conn.close()
    if not run:
        return {}
    return {
        "run_id": run_id,
        "status": run["status"],
        "state": json.loads(run["state"]),
        "steps": [dict(t) for t in traces],
    }
