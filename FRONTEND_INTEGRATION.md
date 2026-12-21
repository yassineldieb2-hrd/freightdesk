# Frontend integration (React)

Base URL: `http://127.0.0.1:8800`. OpenAPI schema: `/openapi.json`; interactive docs: `/docs`.
CORS allows `http://localhost:5173` (Vite) and `http://localhost:3000`.

## Auth
Send `X-API-Key: <API_KEY>` on every request except `GET /health`. Keep the key server-side, behind a BFF or proxy,
in anything that isn't a local demo.

## Response envelope (every endpoint)
```json
{ "ok": true,  "data": { ... } }
{ "ok": false, "error": { "code": "vehicle_double_booked", "message": "human readable", "details": null } }
```
| HTTP | `error.code` examples | UI action |
|---|---|---|
| 401 | `unauthorized` | missing or wrong key |
| 404 | `not_found` | |
| 409 | `invalid_state`, `version_mismatch`, `option_unavailable`, `vehicle_double_booked`, `needs_clarification`, `recommendation_not_open` | reload the incident and show the message |
| 422 | `validation_error` (`details` = field errors), `empty_message` | form errors |
| 500 | `internal_error` | |

## Endpoints

| Method | Path | Notes |
|---|---|---|
| GET | `/health` | `{status, database, ai_provider, notifications_mode}` |
| GET | `/dashboard` | counts by status, `open_incidents[]`, `appointments_at_risk`, `recent_activity[]`, `demo_now` |
| GET | `/vehicles?status=` | fleet with position, capacity, driver |
| GET | `/drivers` | |
| GET | `/customers` | |
| GET | `/shipments?status=&vehicle_id=&customer_id=` | with appointments |
| GET | `/incidents?status=&limit=` | list |
| GET | `/incidents/{id}` | full detail: `impact`, `recommendations[]`, `decisions[]`, `notifications[]` |
| POST | `/incidents` | `{text, sender_phone?, vehicle_registration?, external_id?, analyse?}` → 201 `{duplicate, clarified, incident}` (200 if duplicate) |
| POST | `/incidents/{id}/impact` | Workflow B only |
| POST | `/incidents/{id}/recommendations` | Workflow C only |
| POST | `/incidents/{id}/analyse` | B + C together |
| POST | `/incidents/{id}/approve` | `{decided_by, recommendation_id?, replacement_vehicle_id?, reason?, expected_version?}`. Omit `recommendation_id` to approve the top option; a different `replacement_vehicle_id` records a **modified** decision |
| POST | `/incidents/{id}/reject` | `{decided_by, reason?, recommendation_id?}`. With `recommendation_id`, only that option is rejected |
| GET | `/notifications?incident_id=&status=` | history |
| POST | `/notifications/dispatch?incident_id=` | sends queued notifications (simulated) |
| GET | `/activity?entity_type=&entity_id=&limit=` | audit trail |
| GET | `/simulate/scenarios` | the 3 demo scenarios |
| POST | `/simulate` | `{scenario: warehouse_delay\|breakdown\|uncertain_delay, via: api\|n8n, reset_first?, analyse?}` |
| POST | `/demo/reset` | wipe and reseed |

## Incident lifecycle
```
needs_clarification ──(driver answers)──► open ──impact──► analysed ──recommend──► awaiting_approval
                                            │                                       ├─approve─► approved
                                            └─(no impact)──► resolved               └─reject──► rejected
```

## Key objects (abridged)

**Incident**: `id, status, incident_type, delay_minutes|null, delay_certainty (confirmed|estimated|unknown), location_text,
urgency, language, summary, clarification_question, extraction_source (anthropic|openai|ollama|rules), registration,
driver_name, shipment_reference, driver_message, version, impact, recommendations[], decisions[], notifications[]`

**impact**: `summary {stops_affected, appointments_missed, total_late_minutes, estimated_penalties_eur, downstream_customers[]}`,
`forecast.stops[] {shipment_reference, customer_name, kind, scheduled_at, estimated_arrival, window_end, late_minutes, status}`,
`basis.note`. **Show the note**: every time and cost is an estimate.

**Recommendation**: `id, rank, action_type (absorb_delay|reschedule_appointments|reassign_shipment), title, feasible,
infeasible_reasons[], estimated_cost_eur, cost_breakdown{}, late_minutes_after, replacement_vehicle_id, shipment_ids[],
explanation, customer_drafts[] {customer, language, subject, body}, status (proposed|selected|rejected|stale)`

## UI suggestions
- Use `version` for optimistic locking: send `expected_version` on approve. On a 409 `version_mismatch`, reload the incident.
- Show infeasible options greyed out, with their `infeasible_reasons`, so the dispatcher can see why.
- Show `delay_certainty` as a badge. Never present an "estimated" value as confirmed.
- Poll `GET /incidents/{id}` every few seconds while an incident is open. The API does not push updates.
