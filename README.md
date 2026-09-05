# Ops Agent System

A multi-agent e-commerce support pipeline: classify the ticket, look up a seeded order, auto-refund under $50, pause for a human when the refund is $50+, and escalate angry complaints to an internal summary.

The graph is a LangGraph-style state machine (named nodes, conditional edges, SQLite checkpoints) implemented explicitly so it stays stable on Python 3.13. Mock LLM classification is deterministic from the message so the demo and tests run without API keys.

Customer names in the seed database are synthetic.

## Architecture

```mermaid
stateDiagram-v2
  [*] --> Intake
  Intake --> Escalation: anger / complaint
  Intake --> Lookup: has order id
  Intake --> [*]: missing order id
  Lookup --> Resolution: found
  Lookup --> Escalation: tool failed twice
  Resolution --> HITL: refund >= $50
  Resolution --> [*]: auto refund or status reply
  HITL --> Resolution: approve / reject
  Escalation --> [*]
```

Human-in-the-loop matters because `process_refund` is a side-effecting tool. Checkpointing writes the full state before that tool runs; Approve reloads the row and continues. That is the interview story: risky actions are interrupts, not prompts that "usually" behave.

## Walkthrough (real mock runs)

Run `python scripts/walkthrough.py`. Typical traces:

1. **Small refund** — `Please refund ORD-1001…` → intake=refund → lookup $18 → auto `process_refund` → completed.
2. **Large refund** — `Refund ORD-1003…` → intake=refund → lookup $189 → status `awaiting_approval` → human Approve → `process_refund`.
3. **Escalation** — furious message about ORD-1017 → intake=escalation → `create_ticket` with an internal summary, no customer-facing "we refunded you".

## Setup

```bash
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
uvicorn api.app:app --reload --port 8090
```

Open http://localhost:8090

## Known limitations

- No real payment gateway or SSO on the approval UI
- No SLA timers or paging
- Classification is a mocked/deterministic extractor unless you wire an LLM later
