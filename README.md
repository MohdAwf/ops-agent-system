# Ops Agent System

A support agent that refunds small orders by itself, waits for a person on large ones, and passes angry messages to the team.

![A $189 refund paused in the approval queue, with its saved state](docs/screenshot.png)

## How it works

```mermaid
stateDiagram-v2
  [*] --> Intake
  Intake --> Escalation: complaint
  Intake --> Lookup: has an order number
  Intake --> [*]: asks for the order number
  Lookup --> Resolution: order found
  Lookup --> Escalation: tool failed twice
  Resolution --> Person: refund of $50 or more
  Resolution --> [*]: refund under $50, or a status reply
  Resolution --> Handoff: not asking for a refund
  Handoff --> [*]: ticket for the team
  Person --> Resolution: approve or reject
  Escalation --> [*]
```

**A refund moves money, so approval is a stop in the graph, not an instruction in a prompt.** The full state is saved in SQLite before the refund tool can run. Approving loads that state and goes straight to the refund, even after a restart. Each paused refund can be decided once: a rejected one cannot be approved later, and two people pressing Approve cannot refund twice.

The graph is written out in plain Python in the style of LangGraph: named nodes, conditional edges, checkpoints.

## Run it

```bash
git clone https://github.com/MohdAwf/ops-agent-system.git
cd ops-agent-system
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
pytest
python scripts/walkthrough.py                # three sample runs
uvicorn api.app:app --port 8090              # http://localhost:8090
```

## Limits

- Messages are sorted by fixed rules, so the demo and its 18 tests need no key. A model can replace that one function.
- There is no real payment provider and no sign-in on the approval page.
- Customers and orders are made up.

**Built with:** Python, FastAPI, SQLite, pytest, Docker

## Contact

The code is mine and all rights are reserved ([LICENSE](LICENSE)). Want to use it, or have something like it to build? Open to discuss: mohamedawfofficial@gmail.com

By [Mohamed Awf Bobber](https://mohdawf.github.io)
