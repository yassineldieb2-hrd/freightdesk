# Demo guide (about 5 minutes)

**Before:** `.\scripts\dev.ps1 db`, then `.\scripts\dev.ps1 api`, optionally `ollama serve`.
Open `http://127.0.0.1:8800/docs`, click **Authorize** and paste `API_KEY` from `.env`. Run `POST /demo/reset`.
The demo clock is frozen at 10:00 Warsaw time, so the results below repeat exactly.

## 1. Polish warehouse delay: "about two hours"
`POST /simulate` with `{"scenario":"warehouse_delay"}`

> *Cześć, nadal czekam na rozładunek. Magazyn mówi, że potrwa to jeszcze około dwóch godzin.*

Point out:
- The message was read as Polish, `unloading_delay`, **120 min, estimated** (not confirmed).
- Impact: 3 stops affected, 2 appointments missed, about 54 late minutes, about €162 in estimated penalties.
- Top option: move FD-24002 and FD-24003 to **ESK 1313T** from the Stryków yard for about €536, with 0 late minutes.
  Next come alternatives and rescheduling. Infeasible options are listed with reasons (e.g. "exceeds capacity").
- Each option has a plain-language explanation and customer email drafts in the customer's language, marked as estimates.

## 2. English breakdown near Łódź: replacement truck
`POST /simulate` with `{"scenario":"breakdown"}`

> *My truck has broken down near Łódź. The mechanic estimates four hours before I can continue.*

- Read as English, `breakdown`, 240 min, location Łódź, high urgency.
- Impact: 3 appointments missed, 408 late minutes, about €1,373 at risk.
- Top option: **B-FD 1414** from the Berlin depot takes FD-24005, for about €900, cutting lateness from 408 to 151 min.
- Approve it: `POST /incidents/{id}/approve` with `{"decided_by":"dispatcher.anna"}`. The shipment moves, the vehicle is
  reserved and the broken truck is marked `broken_down`. Notifications are queued.
- `POST /notifications/dispatch`, then `GET /notifications`. Statuses read `sent_simulated`: nothing real was sent.
- Approve again: you get **409**. Approvals cannot be doubled.

## 3. "Nobody knows": the system asks, it doesn't guess
`POST /simulate` with `{"scenario":"uncertain_delay"}`

> *Still waiting at the warehouse. Nobody knows when unloading will finish.*

- Status `needs_clarification`, `delay_minutes: null`, and a question is queued for the driver.
- `POST /incidents/{id}/analyse` returns **409**. Nothing is calculated without a stated duration.
- The driver replies: `POST /incidents` with `{"text":"They now say about three hours","sender_phone":"+48600100003"}`.
  The reply is merged into the same incident, which can now be analysed.

## Through n8n (optional)
Requires the API to be reachable from the internet: `.\scripts\dev.ps1 tunnel`, then `python scripts/fill_n8n.py --api-base <tunnel URL>`,
then import the files from `.tools/filled/` into n8n and publish them.
After that, run `POST /simulate` with `{"scenario":"breakdown","via":"n8n"}`, or `.\scripts\dev.ps1 e2e` (14 live checks).
In n8n, the **Executions** tab shows every run of A → B → C → E and D → E.
