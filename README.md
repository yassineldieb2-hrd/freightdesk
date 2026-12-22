# FreightDesk: AI dispatch copilot for road freight

A driver writes in Polish or English: *"My truck has broken down near Łódź. The mechanic estimates four hours."*
FreightDesk reads the message, works out which deliveries are now at risk, and ranks recovery options with
their cost. A dispatcher approves one, and FreightDesk carries it out: it reserves the replacement truck,
re-times the stops and notifies customers.

[![FreightDesk incident review: Click to watch the 80-second demo](docs/screenshots/incident-review.jpg)](docs/demo/freightdesk-demo.mp4)

**[▶ Try the live demo](https://freightdesk-kappa.vercel.app)** · **[▶ 50-second explainer film (Polish)](https://freightdesk-kappa.vercel.app/film)** · [80-second screen recording](docs/demo/freightdesk-demo.mp4)

The live demo is the real React app in **demo mode**: there is no server behind it. Every answer was recorded
from the real backend running locally (PostgreSQL, deterministic planner, local AI) and is replayed in the browser,
so you can click **Simulate**, review the options and approve or reject. A "Demo mode · recorded data" badge marks it.

> Independent portfolio prototype. All companies, people, vehicles and numbers are **fictional**.
> No real messages are sent: notifications are **simulated** by default.

## How it works

1. **A driver reports a problem.** An n8n workflow receives the message by webhook and passes it to the API.
2. **AI reads the language, and only the language.** A local LLM (Ollama, Qwen3 4B) extracts the incident type,
   place and delay into a strict JSON schema. The result is checked against the original text. If no delay is
   stated, FreightDesk asks for one instead of guessing.
3. **A deterministic engine does the operations work.** It forecasts every downstream stop against driver hours,
   dock windows and SLA penalties. Then it costs and ranks the options: a replacement truck, new dock slots, or
   keeping the plan.
4. **A dispatcher decides.** Nothing changes until a human approves. Approval re-checks availability under a row
   lock, reserves the vehicle (a PostgreSQL exclusion constraint makes double-booking impossible), re-times the
   appointments and queues the customer and driver notifications.

```mermaid
flowchart LR
    D[Driver message] --> N[n8n workflow A]
    N --> API[FastAPI]
    API --> LLM[Ollama · Qwen3 4B<br/>language only]
    API --> ENG[Decision engine<br/>forecast · cost · rank]
    ENG --> DB[(PostgreSQL)]
    API --> UI[React dispatcher UI]
    UI -- approve / reject --> API
    API --> NOTIF[Notifications<br/>simulated]
```

## Screenshots

| AI triage via n8n | Ranked, costed options |
|---|---|
| ![Simulate dialog showing each processing step](docs/screenshots/ai-triage.jpg) | ![Decision sheet with four recovery options](docs/screenshots/decision-sheet.jpg) |
| **Approved: recovery route on the map** | **Mobile** |
| ![Incident marked dispatched with the recovery route drawn](docs/screenshots/recovery.jpg) | <img src="docs/screenshots/mobile.png" alt="Incident review on a phone" width="260"> |

## What's inside

| Part | Tech | Status |
|---|---|---|
| Dispatcher UI | React 19, TypeScript, Vite, Tailwind v4, GSAP, Motion | ✅ tested in browser, desktop and mobile |
| REST API (Swagger at `/docs`) | FastAPI, Python 3.13 | ✅ tested |
| Database (13 tables, constraints, indexes, RLS on) | PostgreSQL (Supabase-compatible SQL) | ✅ tested |
| Decision engine (delay propagation, replacements, costs, ranking) | pure Python, deterministic | ✅ tested |
| Language understanding (PL / EN / DE) | Ollama locally, or Anthropic / OpenAI, plus validation and a rules fallback | ✅ tested (rules + Ollama) |
| Workflows A–E | n8n Cloud, exported as JSON in [`n8n/workflows`](n8n/workflows) | ✅ tested live |
| Notifications (email / driver app / Slack) | queued, idempotent, history kept | ⚠️ **simulated** |

57 automated tests cover the engine, extraction, API, workflow and model warm-up.

## Quick start (Windows)

**Backend**

```powershell
.\scripts\dev.ps1 setup    # venv, dependencies, portable PostgreSQL, databases, demo data
.\scripts\dev.ps1 api      # http://127.0.0.1:8800/docs  (header X-API-Key = API_KEY from .env)
.\scripts\dev.ps1 test     # run the test suite
```

Copy `.env.example` to `.env` and set your own `API_KEY`. No secrets are committed.

**AI (optional, free):** install [Ollama](https://ollama.com) and run `ollama pull qwen3:4b-instruct-2507-q4_K_M`.
The API loads the model when it starts, so the first request isn't slowed by a cold start. Alternatively set
`ANTHROPIC_API_KEY`. With neither, the deterministic rules engine handles extraction.

**Frontend**

```powershell
cd frontend
npm install
npm run dev                # http://localhost:5173
```

The Vite dev server proxies `/api` to the backend and adds the API key on the server side, so the key never
reaches the browser.

**Public demo build:** `VITE_DEMO=1 npm run build` produces the static, backend-free version deployed above.
Its answers come from `frontend/public/demo/recordings.json`; regenerate them with the local stack running:
`python scripts/record_demo.py frontend/public/demo/recordings.json`. The replay logic is in
`frontend/src/lib/demo.ts`. In the "uncertain delay" scenario only the recorded estimates (60, 120, 240 min) work.

**Demo scenarios:** click **Simulate** in the UI, or call `POST /simulate` with `{"scenario": "breakdown"}`,
`"warehouse_delay"` or `"uncertain_delay"`. See [DEMO_GUIDE.md](DEMO_GUIDE.md).

## Principles

- **The LLM only reads language.** Every scheduling and cost calculation is deterministic Python.
- **Never invent operational facts.** If no duration is stated, the system asks the driver, and nothing is calculated
  until an answer arrives. Durations the model proposes are checked against the text and discarded if they don't appear in it.
- **Estimates are labelled as estimates.** That covers arrival forecasts, penalties and costs, in the API, the UI and the customer drafts.
- **A human approves.** Nothing changes in the plan until a dispatcher approves an option.

## Performance (local laptop, Qwen3 4B on Ollama)

| | Time |
|---|---|
| Full scenario through the direct API (triage, forecast, ranking) | ~13 s |
| Same, through n8n Cloud | ~17 s |
| First request after an API restart | ~13.5 s (was 25 s before model warm-up) |

Almost all of that is the local model generating its answer. A hosted model would bring it to a few seconds.

## Project structure

```
backend/app/       FastAPI app: ai/ (extraction, warm-up), engine/ (forecast, costing), services/
frontend/          React dispatcher UI (src/lib/demo.ts: recorded demo mode)
migrations/        PostgreSQL schema
n8n/workflows/     Workflows A–E (placeholders instead of URLs and keys)
tests/             pytest suite
design/            Original Stitch design export
docs/              Screenshots and demo video
```

## Docs

- [ARCHITECTURE.md](ARCHITECTURE.md): components, data model, engine, workflows, safety
- [FRONTEND_INTEGRATION.md](FRONTEND_INTEGRATION.md): API contract used by the UI
- [DEMO_GUIDE.md](DEMO_GUIDE.md): a 5-minute demo script
- [PROGRESS.md](PROGRESS.md): what works, what was tested, what is simulated

## Credits

Built by [Yassin Eldeib](https://www.linkedin.com/in/yassin-eldeib-739a28336). The UI was designed in Google Stitch.
The 3D city artwork was generated by the author with an AI image tool. Explainer film voice: ElevenLabs.
