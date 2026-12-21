# Architecture

```
 Driver (WhatsApp/SMS/app)                                Dispatcher (Swagger / future React UI)
          │ webhook                                                │ approve / reject / modify
          ▼                                                        ▼
 ┌──────── n8n Cloud ─────────────────────────────────────────────────────────────┐
 │ A Intake ──► B Impact ──► C Recovery ──► E Notifications ◄── D Human approval │
 └───────┬────────────┬───────────┬──────────────┬─────────────────┬─────────────┘
         │ HTTPS + X-API-Key (Cloudflare tunnel to the local API in the demo)
         ▼
 ┌──────── FastAPI backend ───────────────────────────────────────────────────────┐
 │ ai/        extractor (LLM → JSON → pydantic → grounding) + rules fallback      │
 │ engine/    geo · scheduling (forecast_route) · recovery (options, cost, rank)  │
 │ services/  incidents (intake, impact, recommend, approve, reject)              │
 │            notifications (queue, dispatch, simulated/live) · messaging (PL/EN/DE)│
 └───────┬────────────────────────────────────────────────────────────────────────┘
         ▼
     PostgreSQL (local portable server; schema is Supabase-compatible)
```

## Data model (`migrations/001_init.sql`)

| Table | Purpose |
|---|---|
| customers | SLA tier (standard/priority/critical), late penalty €/h, language, contact |
| drivers | phone (identifies sender), status, driving minutes today, limit, shift |
| vehicles | registration, type, capacity kg/pallets, position, status, €/km |
| shipments | reference, customer, vehicle, weight, pallets, status, `version` |
| delivery_appointments | pickup/delivery windows, scheduled/estimated times, status |
| driver_messages | raw inbound text; **`external_id` unique** (webhook idempotency) |
| incidents | extracted facts, certainty, clarification question, impact JSON, `version` |
| recovery_recommendations | ranked options, feasibility + reasons, cost breakdown, plan, explanation, drafts |
| approval_decisions | approved / modified / rejected, by whom, why |
| vehicle_reservations | **`EXCLUDE USING gist (vehicle_id WITH =, period WITH &&)`**: no double booking |
| notifications | channel, audience, body, status, attempts; **`idempotency_key` unique** |
| activity_logs | audit trail of every state change |
| demo_state | frozen "now" so the demo is repeatable |

All tables use CHECK constraints on enums and have foreign keys and indexes on lookup columns. RLS is enabled with no
policies, so the database is closed to Supabase's anon/auth roles and only the backend's service connection can reach it.

## Language understanding (`backend/app/ai`)

1. The provider chain is Anthropic → OpenAI → local Ollama (whichever is configured), then deterministic rules.
2. The model must return JSON matching the `Extraction` schema. Invalid output gets one retry. A network error moves straight to the next provider.
3. **Grounding** (`ground()`) makes the output agree with the message:
   - A duration the model proposes that is not in the text is discarded.
   - A duration that is in the text but was missed is restored.
   - Phrases like "nobody knows" or "nie wiadomo" force `null`.
   - A location that isn't in the message is dropped.
   - Language comes from rule detection, with place names ignored.
4. If `delay_minutes` is null, the incident becomes `needs_clarification` and a question in the driver's language is queued.
   The driver's next message is merged into the same incident.

## Decision engine (`backend/app/engine`), deterministic

- **Travel model:** haversine distance × 1.25 road factor at 68 km/h. It is an estimate, and the API says so.
- **`forecast_route`:** walks the remaining stops from the time the vehicle is free.
  `estimated = max(arrival, scheduled)` and `late = estimated − window_end`. Each stop is `on_time`, `at_risk` (more
  than 50 % of its buffer used) or `missed`. Delays cascade down the route, and slack absorbs part of them.
- **Options:**
  - `absorb_delay`: keep the plan.
  - `reschedule_appointments`: an admin fee plus the risk the customer refuses, by SLA tier.
  - `reassign_shipment`: for each threatened shipment alone, and for all of them together, on every candidate vehicle.
- **Validation for each candidate:** capacity (kg and pallets), vehicle status, driver on duty, schedule overlap with
  existing work and reservations, and EU 561/2006 daily driving limit and shift end.
- **Cost (€, fictional rates in config):** dispatch fee + km × €/km + driver time + transshipment + remaining penalties,
  minus a credit for km the broken-down truck no longer drives.
- **Ranking:** feasible options first, then by score = cost + SLA-weighted late minutes (2 / 4 / 8 € per min).
  Up to two infeasible options are still shown, with their reasons.
- **Explanations** are generated from templates, not by the LLM.

## Approval (`services/incidents.approve`)

1. `SELECT … FOR UPDATE` on the incident. The status must be `awaiting_approval`, and the optional `expected_version` is checked.
2. Lock the recommendation, then the vehicle row. **Re-run `option_reassign` against current data.** If the option is no
   longer feasible, it is marked `stale` and the call returns 409 `option_unavailable`.
3. Insert into `vehicle_reservations`. If the exclusion constraint fires, the call returns 409 `vehicle_double_booked`.
4. Move the shipments, update the estimated appointment times, mark a broken-down vehicle `broken_down`, and record the decision.
   Customer emails, driver instructions and a Slack message are queued, all in one transaction.

Tested with 4 threads approving the same incident at once: exactly 1 succeeds. A second incident trying to take the
same vehicle at an overlapping time is refused.

## n8n workflows (`n8n/workflows/*.json`, generated by `n8n/build_workflows.py`)

| | Webhook path | Does |
|---|---|---|
| A | `freightdesk-driver-message` | validate payload → `POST /incidents` → duplicate? / needs clarification? / call B |
| B | `freightdesk-impact` | `POST /incidents/{id}/impact` → no impact: done; else call C |
| C | `freightdesk-recommend` | `POST /incidents/{id}/recommendations` → dispatcher summary → call E |
| D | `freightdesk-approval` | validate `{incident_id, action: approve\|reject\|modify, decided_by, …}` → approve/reject → call E |
| E | `freightdesk-notify` | `POST /notifications/dispatch` → history → optional Slack post (only if a webhook is set) |

Every HTTP node retries 3 times, 2 s apart. Its error output returns a structured JSON error: 422, or 409 for
conflicts, never 5xx, because n8n Cloud's edge replaces 5xx bodies with HTML. Duplicate prevention lives in the database,
so it holds even if n8n retries. Placeholders (`__FREIGHTDESK_API_BASE__`, `__FREIGHTDESK_API_KEY__`, …) keep the exported
JSON free of secrets. `scripts/fill_n8n.py` writes filled copies to the gitignored `.tools/filled/`.

## Security

- Secrets live only in `.env` (gitignored). `.env.example` has no values.
- `X-API-Key` is required on everything except `/health`, compared in constant time.
- CORS is limited to localhost dev origins. SQL is parameterised everywhere.
- Notifications default to `simulated`. `live` affects only Slack, and only when a webhook URL is configured.
