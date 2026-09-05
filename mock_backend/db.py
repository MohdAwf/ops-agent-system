from __future__ import annotations

import sqlite3
from pathlib import Path

SEED_ORDERS = [
    {"id": "ORD-1001", "customer": "Alex Rivera", "email": "alex@example.test", "item": "Ceramic mug", "total": 18.00, "status": "delivered"},
    {"id": "ORD-1002", "customer": "Blake Chen", "email": "blake@example.test", "item": "Desk lamp", "total": 42.50, "status": "shipped"},
    {"id": "ORD-1003", "customer": "Casey Ng", "email": "casey@example.test", "item": "Office chair", "total": 189.00, "status": "delivered"},
    {"id": "ORD-1004", "customer": "Devon Shah", "email": "devon@example.test", "item": "USB hub", "total": 24.00, "status": "processing"},
    {"id": "ORD-1005", "customer": "Ellis Park", "email": "ellis@example.test", "item": "Monitor arm", "total": 67.00, "status": "delivered"},
    {"id": "ORD-1006", "customer": "Fin Lee", "email": "fin@example.test", "item": "Notebook set", "total": 12.00, "status": "delivered"},
    {"id": "ORD-1007", "customer": "Gray Ortiz", "email": "gray@example.test", "item": "Headphones", "total": 79.00, "status": "returned"},
    {"id": "ORD-1008", "customer": "Harper Diaz", "email": "harper@example.test", "item": "Standing mat", "total": 55.00, "status": "delivered"},
    {"id": "ORD-1009", "customer": "Indigo Brooks", "email": "indigo@example.test", "item": "Keyboard", "total": 95.00, "status": "shipped"},
    {"id": "ORD-1010", "customer": "Jules Amin", "email": "jules@example.test", "item": "Webcam", "total": 49.00, "status": "delivered"},
    {"id": "ORD-1011", "customer": "Kai Morgan", "email": "kai@example.test", "item": "Mouse", "total": 22.00, "status": "delivered"},
    {"id": "ORD-1012", "customer": "Logan Price", "email": "logan@example.test", "item": "Laptop stand", "total": 38.00, "status": "processing"},
    {"id": "ORD-1013", "customer": "Morgan Adeyemi", "email": "morgan@example.test", "item": "Wool throw", "total": 64.00, "status": "delivered"},
    {"id": "ORD-1014", "customer": "Noor Hassan", "email": "noor@example.test", "item": "Pour-over kettle", "total": 48.00, "status": "delivered"},
    {"id": "ORD-1015", "customer": "Oakley Singh", "email": "oakley@example.test", "item": "Plant pot", "total": 16.00, "status": "cancelled"},
    {"id": "ORD-1016", "customer": "Parker Quinn", "email": "parker@example.test", "item": "Linen shirt", "total": 58.00, "status": "delivered"},
    {"id": "ORD-1017", "customer": "Quinn Patel", "email": "quinn@example.test", "item": "Running shoes", "total": 120.00, "status": "shipped"},
    {"id": "ORD-1018", "customer": "Reese Kim", "email": "reese@example.test", "item": "Water bottle", "total": 14.00, "status": "delivered"},
    {"id": "ORD-1019", "customer": "Sage Alvarez", "email": "sage@example.test", "item": "Backpack", "total": 88.00, "status": "delivered"},
    {"id": "ORD-1020", "customer": "Tatum Cole", "email": "tatum@example.test", "item": "Cast-iron skillet", "total": 72.00, "status": "delivered"},
]


def connect(path: str | Path) -> sqlite3.Connection:
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    return conn


def init_db(path: str | Path) -> None:
    conn = connect(path)
    conn.execute(
        """CREATE TABLE IF NOT EXISTS orders (
            id TEXT PRIMARY KEY, customer TEXT, email TEXT, item TEXT,
            total REAL, status TEXT, refunded INTEGER DEFAULT 0
        )"""
    )
    conn.execute(
        """CREATE TABLE IF NOT EXISTS tickets (
            id INTEGER PRIMARY KEY AUTOINCREMENT, order_id TEXT, summary TEXT, created_at TEXT
        )"""
    )
    if conn.execute("SELECT COUNT(*) FROM orders").fetchone()[0] == 0:
        conn.executemany(
            "INSERT INTO orders (id, customer, email, item, total, status) VALUES (:id,:customer,:email,:item,:total,:status)",
            SEED_ORDERS,
        )
    conn.commit()
    conn.close()
