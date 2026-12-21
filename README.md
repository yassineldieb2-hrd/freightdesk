# FreightDesk — AI dispatch copilot for road freight

A driver writes in Polish or English: *"My truck has broken down near Łódź, four hours."*
FreightDesk understands the message and works out which deliveries are now at risk. It proposes ranked
recovery options with costs and draft messages to customers. Once a dispatcher approves an option, it is
carried out safely.

> Independent portfolio prototype. All companies, people, vehicles and numbers are **fictional**.
> No real messages are sent: notifications are **simulated** by default.

## What's inside

| Part | Tech | Status |
|---|---|---|
| REST API (Swagger at `/docs`) | FastAPI, Python 3.13 | ✅ tested |
| Database (13 tables, constraints, indexes, RLS on) | PostgreSQL (local portable; Supabase-compatible SQL) | ✅ tested |
| Decision engine (delay propagation, replacements, costs, ranking) | pure Python, deterministic | ✅ tested |
| Language understanding (PL / EN / DE) | LLM (Anthropic / OpenAI / local Ollama) + validation + rule fallback | ✅ tested (rules + Ollama) |
| Workflows A–E | n8n Cloud, also exported as JSON | ✅ imported, published and tested live |
| Notifications (email / driver app / Slack) | queued, idempotent, history kept | ⚠️ **simulated** |

## Quick start (Windows)

```powershell
.\scripts\dev.ps1 setup    # venv, deps, portable PostgreSQL, databases, demo data
.\scripts\dev.ps1 api      # http://127.0.0.1:8800/docs  (header X-API-Key = API_KEY from .env)
.\scripts\dev.ps1 test     # 51 tests
```

Optional: install [Ollama](https://ollama.com) and run `ollama pull qwen3:4b-instruct-2507-q4_K_M` for free local AI.
Otherwise set `ANTHROPIC_API_KEY`. With neither, the deterministic rules engine is used.

Run the three demo scenarios: `POST /simulate` with `{"scenario":"warehouse_delay"}`, `"breakdown"` or `"uncertain_delay"`.
See [DEMO_GUIDE.md](DEMO_GUIDE.md).

## Principles

- **The LLM only reads language.** Every scheduling and cost calculation is deterministic Python.
- **Never invent operational facts.** If no duration is stated, the system asks the driver, and nothing is calculated
  until an answer arrives. Durations the model proposes are checked against the text, and discarded if they don't appear in it.
- **Estimates are labelled as estimates.** That covers arrival forecasts, penalties and costs, in the API and in the customer drafts.
- **A human approves.** Nothing changes in the plan until a dispatcher approves an option. The approval re-validates
  availability under a row lock. A PostgreSQL exclusion constraint makes double-booking a vehicle impossible.

## Docs

- [ARCHITECTURE.md](ARCHITECTURE.md): components, data model, engine, workflows, safety
- [FRONTEND_INTEGRATION.md](FRONTEND_INTEGRATION.md): API contract for a React frontend
- [DEMO_GUIDE.md](DEMO_GUIDE.md): a 5-minute demo script
- [PROGRESS.md](PROGRESS.md): what works, what was tested, what is simulated, next steps
