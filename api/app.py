from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from slowapi.util import get_remote_address

from agents.graph import NotPending, decide_run, get_trace, list_pending, start_run
from mock_backend.db import init_db
from tools.commerce import set_db

ROOT = Path(__file__).resolve().parents[1]
DB = str(ROOT / "data" / "ops.db")
set_db(DB)
init_db(DB)

limiter = Limiter(key_func=get_remote_address)
app = FastAPI(title="Ops Agent System")
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:8090", "http://127.0.0.1:8090"],
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type"],
)
app.mount("/static", StaticFiles(directory=ROOT / "frontend"), name="static")


class SubmitBody(BaseModel):
    message: str = Field(..., min_length=1, max_length=4000)


class DecisionBody(BaseModel):
    approved: bool


@app.get("/", response_class=HTMLResponse)
def home():
    return (ROOT / "frontend" / "index.html").read_text(encoding="utf-8")


@app.get("/health")
def health():
    return {"ok": True, "demo_mode": True}


@app.post("/runs")
@limiter.limit("30/minute")
def submit(request: Request, body: SubmitBody):
    return start_run(body.message, db_path=DB)


@app.get("/approvals")
def approvals():
    return list_pending(DB)


@app.post("/runs/{run_id}/decision")
def decide(run_id: str, body: DecisionBody):
    try:
        return decide_run(run_id, body.approved, db_path=DB)
    except KeyError:
        raise HTTPException(404, "run not found") from None
    except NotPending:
        raise HTTPException(409, "this run is not waiting for a decision") from None


@app.get("/runs/{run_id}")
def inspect(run_id: str):
    data = get_trace(run_id, DB)
    if not data:
        raise HTTPException(404, "run not found")
    return data
