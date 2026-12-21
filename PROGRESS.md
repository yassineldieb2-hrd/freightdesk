# Progress — 2026-12-21

## Works (verified)
- Schema with 13 tables (constraints, indexes, exclusion constraint, RLS), plus a repeatable reset and seed:
  8 customers, 15 drivers, 15 trucks, 30 shipments on PL/DE routes.
- API with every required endpoint plus extras, the response envelope, API-key auth and validation.
- PL/EN/DE extraction: LLM (local Ollama verified), schema validation, retry, grounding and rules fallback.
- Deterministic engine: delay propagation, cascading, driver hours, capacity, conflict checks, costs and ranking.
- Approve, reject and modify with re-validation, row locks, optimistic versions and a DB-level double-booking guard.
- Notifications: queue, idempotency keys, dispatch with retries, history.
- n8n Cloud: workflows A–E imported, published and run live. Exported JSON is in `n8n/workflows/`.

## Tested
- `pytest`: **51 passed**, against a real PostgreSQL test database with rules-based AI:
  - extraction: PL, EN, missing information, invalid JSON, schema violations, out-of-range values, provider down,
    hallucinated duration removed, missed duration restored, wrong language corrected;
  - engine: propagation, cascade, slack, driver hours, validation reasons, no replacement available, determinism;
  - workflow: the 3 scenarios, persistence, duplicate webhook, unknown sender, clarification follow-up, no-impact delay auto-resolved, approve,
    double approve, version mismatch, reject all or one option, DB exclusion constraint, vehicle taken meanwhile
    (stale), **4 simultaneous approvals → 1 winner**, two incidents competing for one vehicle;
  - API: auth, envelopes, 404/422/409, every endpoint, simulate, approve and reject, notifications, reset.
- `scripts/e2e_n8n.py`: **14/14 live checks** through n8n Cloud, the Cloudflare tunnel and the local API, with real Ollama
  extraction. Covers all 3 scenarios, duplicate delivery, approve, double approve (409), invalid action, reject and the
  clarification follow-up.

## Bugs found by testing and fixed
- English text with "Łódź." was detected as Polish (a trailing full stop defeated the place-name filter).
- Grounding restored a stated duration but left `delay_minutes` in `missing_fields`, so it wrongly asked for clarification.
- Ollama's `missing_fields:["location"]` blocked analysis, although location comes from vehicle GPS.
- n8n Cloud replaced 502 error bodies with HTML. Error responses now return JSON 422/409.

## Simulated / mocked (clearly labelled)
- **Notifications:** customer email, driver app and Slack are stored with status `sent_simulated`. Nothing is sent.
- **Vehicle GPS and driver hours:** seeded fictional values, not telematics.
- **Travel times:** straight-line distance × road factor. Not a routing API, and labelled as an estimate.
- **Costs and penalties:** fictional rates in `config.py`.
- **Driver channel:** the n8n webhook stands in for WhatsApp/SMS.

## Needs attention
- **Supabase:** not used. The free-plan project limit was reached and the existing projects were hibernating.
  `migrations/001_init.sql` is Supabase-compatible: apply it and set `DATABASE_URL`.
- **AI key:** none configured, so local Ollama is used (about 10–20 s per message on this PC). Set `ANTHROPIC_API_KEY`
  for faster, stronger extraction. No code change is needed.
- **n8n URL:** the Cloudflare quick-tunnel URL changes on each restart. Re-run `fill_n8n.py` and re-import, or use a
  fixed host. The n8n Cloud trial (14 days) has no public API, so workflows are imported through the editor.
- The API key is stored in the n8n Config node. Use n8n credentials or variables on a paid plan.

## Next steps
1. React dispatcher UI (see FRONTEND_INTEGRATION.md).
2. Deploy the API (Fly.io, Railway or similar) with Supabase, and point n8n at it. Then the tunnel can go.
3. Real routing (OSRM or HERE) and telematics positions.
4. Real channels behind feature flags (WhatsApp Business, SMTP, Slack), keeping simulated as the default.
5. Learn penalty and refusal probabilities from history instead of fixed rates.
