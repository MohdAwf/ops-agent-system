from __future__ import annotations

from datetime import datetime, timezone

from mock_backend.db import connect, init_db

_DB = "data/ops.db"
MAX_TOOL_ATTEMPTS = 2


def set_db(path: str) -> None:
    global _DB
    _DB = path
    init_db(_DB)


def order_lookup(order_id: str) -> dict:
    init_db(_DB)
    conn = connect(_DB)
    row = conn.execute("SELECT * FROM orders WHERE id = ?", (order_id,)).fetchone()
    conn.close()
    if not row:
        return {"ok": False, "error": "order_not_found", "order_id": order_id}
    return {"ok": True, **dict(row)}


def process_refund(order_id: str, amount: float, reason: str) -> dict:
    init_db(_DB)
    conn = connect(_DB)
    row = conn.execute("SELECT * FROM orders WHERE id = ?", (order_id,)).fetchone()
    if not row:
        conn.close()
        return {"ok": False, "error": "order_not_found"}
    # The condition is part of the UPDATE, so two calls at once refund only once.
    done = conn.execute("UPDATE orders SET refunded = 1, status = 'refunded' WHERE id = ? AND refunded = 0", (order_id,)).rowcount
    conn.commit()
    conn.close()
    if not done:
        return {"ok": False, "error": "already_refunded"}
    return {"ok": True, "order_id": order_id, "amount": amount, "reason": reason}


def create_ticket(order_id: str, summary: str) -> dict:
    init_db(_DB)
    conn = connect(_DB)
    conn.execute(
        "INSERT INTO tickets (order_id, summary, created_at) VALUES (?, ?, ?)",
        (order_id, summary, datetime.now(timezone.utc).isoformat()),
    )
    conn.commit()
    ticket_id = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
    conn.close()
    return {"ok": True, "ticket_id": ticket_id, "order_id": order_id}


def call_with_retry(fn, **kwargs) -> dict:
    last = {"ok": False, "error": "unknown"}
    for _ in range(MAX_TOOL_ATTEMPTS):
        last = fn(**kwargs)
        if last.get("ok"):
            return last
    last["escalated"] = True
    return last
