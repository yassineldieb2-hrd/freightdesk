"""Incident lifecycle: intake → impact analysis → recovery recommendations → human approval.

Every state change happens inside one DB transaction with row locks, and is written to activity_logs.
"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta

from psycopg import errors as pgerr

from ..ai import rules
from ..ai.extractor import extract_incident
from ..config import get_settings
from ..db import all_, demo_now, jsonb, log_activity, one, tx
from ..engine.geo import CITIES, resolve_city
from ..engine.recovery import Candidate, CostModel, IncidentContext, build_options, explain, option_reassign
from ..engine.scheduling import Stop, forecast_route
from ..errors import AppError, conflict, not_found
from . import messaging

log = logging.getLogger("freightdesk.incidents")

SLA_WEIGHT = {"standard": 2.0, "priority": 4.0, "critical": 8.0}   # € per late minute, ranking only
ACTIVE_SHIP = ("planned", "in_transit", "at_risk", "unloading")


def cost_model() -> CostModel:
    s = get_settings()
    return CostModel(dispatch_fee_eur=s.dispatch_fee_eur, reschedule_admin_fee_eur=s.reschedule_admin_fee_eur,
                     transshipment_fee_eur=s.transshipment_fee_eur, transshipment_minutes=s.transshipment_minutes,
                     driver_cost_eur_per_hour=s.driver_cost_eur_per_hour, avg_speed_kmh=s.avg_speed_kmh,
                     road_factor=s.road_factor)


# ───────────────────────── intake (Workflow A) ─────────────────────────

def ingest_message(external_id: str, text: str, phone: str | None = None, registration: str | None = None,
                   channel: str = "webhook") -> dict:
    text = text.strip()
    if not text:
        raise AppError(422, "empty_message", "message text is empty")

    # 1. duplicate webhook delivery → return the incident created the first time (idempotent)
    with tx() as conn:
        dup = one(conn, "select m.id, i.id as incident_id from driver_messages m left join incidents i "
                        "on i.driver_message_id = m.id where m.external_id = %s", (external_id,))
        if dup:
            log_activity(conn, "driver_message", dup["id"], "duplicate_ignored", {"external_id": external_id})
            return {"duplicate": True, "incident": get_incident(dup["incident_id"]) if dup["incident_id"] else None}

        driver, vehicle = _identify(conn, phone, registration)

    # 2. language understanding (outside the transaction: may take seconds)
    ai = extract_incident(text)
    ex = ai["extraction"]

    with tx() as conn:
        now = demo_now(conn)
        try:
            msg = one(conn, "insert into driver_messages(external_id, driver_id, vehicle_id, sender_phone, channel, body,"
                            " received_at) values (%s,%s,%s,%s,%s,%s,%s) returning id",
                      (external_id, driver["id"], vehicle["id"], phone, channel, text, now))
        except pgerr.UniqueViolation:
            # a concurrent duplicate won the race
            conn.rollback()
            dup = one(conn, "select i.id from driver_messages m join incidents i on i.driver_message_id=m.id "
                            "where m.external_id=%s", (external_id,))
            return {"duplicate": True, "incident": get_incident(dup["id"]) if dup else None}

        # 3. follow-up answering an open clarification request → update that incident instead of opening a new one
        pending = one(conn, "select * from incidents where vehicle_id=%s and status='needs_clarification' "
                            "order by created_at desc limit 1 for update", (vehicle["id"],))
        if pending and ex["delay_minutes"] is not None:
            merged_type = ex["incident_type"] if ex["incident_type"] != "other" else pending["incident_type"]
            conn.execute(
                "update incidents set delay_minutes=%s, delay_certainty=%s, incident_type=%s, status='open',"
                " clarification_question=null, summary=%s, extraction = extraction || %s, version=version+1,"
                " updated_at=now() where id=%s",
                (ex["delay_minutes"], ex["delay_certainty"], merged_type, ex["summary"],
                 jsonb({"clarification_answer": ex, "clarification_message_id": msg["id"]}), pending["id"]))
            log_activity(conn, "incident", pending["id"], "clarification_received",
                         {"delay_minutes": ex["delay_minutes"], "source": ai["source"]}, actor=f"driver:{driver['code']}")
            return {"duplicate": False, "clarified": True, "incident": _incident_row(conn, pending["id"])}

        shipment = _active_shipment(conn, vehicle["id"])
        location = ex["location"] or vehicle["current_location"]
        status = "needs_clarification" if ex["needs_clarification"] else "open"
        question = rules.clarification_question(ex["language"], ex["missing_fields"]) if status == "needs_clarification" else None
        inc = one(conn, """
            insert into incidents(driver_message_id, vehicle_id, driver_id, shipment_id, incident_type, delay_minutes,
              delay_certainty, location_text, urgency, language, summary, status, clarification_question,
              extraction, extraction_source, occurred_at)
            values (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) returning id""",
                  (msg["id"], vehicle["id"], driver["id"], shipment["id"] if shipment else None, ex["incident_type"],
                   ex["delay_minutes"], ex["delay_certainty"], location, ex["urgency"], ex["language"], ex["summary"],
                   status, question,
                   jsonb({**ex, "location_source": "message" if ex["location"] else "vehicle_gps",
                          "attempts": ai["attempts"], "grounding_notes": ai["grounding_notes"]}),
                   ai["source"], now))
        log_activity(conn, "incident", inc["id"], "incident_created",
                     {"status": status, "type": ex["incident_type"], "delay_minutes": ex["delay_minutes"],
                      "extraction_source": ai["source"]}, actor=f"driver:{driver['code']}")
        if status == "needs_clarification":
            conn.execute(
                "insert into notifications(incident_id, channel, audience, recipient, subject, body, language, status,"
                " idempotency_key) values (%s,'driver_app','driver',%s,%s,%s,%s,'queued',%s)",
                (inc["id"], driver["phone"], "Clarification needed", question, ex["language"],
                 f"clarify:{inc['id']}"))
            log_activity(conn, "incident", inc["id"], "clarification_requested", {"question": question})
        return {"duplicate": False, "clarified": False, "incident": _incident_row(conn, inc["id"])}


def _identify(conn, phone: str | None, registration: str | None) -> tuple[dict, dict]:
    if phone:
        driver = one(conn, "select * from drivers where phone = %s", (phone.replace(" ", ""),))
        if not driver:
            raise AppError(422, "unknown_sender", f"no driver registered with phone {phone}")
        vehicle = one(conn, "select * from vehicles where driver_id = %s", (driver["id"],))
        if not vehicle:
            raise AppError(422, "no_vehicle", f"driver {driver['full_name']} has no vehicle assigned")
        return driver, vehicle
    if registration:
        vehicle = one(conn, "select * from vehicles where registration = %s", (registration,))
        if not vehicle or not vehicle["driver_id"]:
            raise AppError(422, "unknown_vehicle", f"vehicle {registration} not found or has no driver")
        return one(conn, "select * from drivers where id=%s", (vehicle["driver_id"],)), vehicle
    raise AppError(422, "sender_required", "provide sender phone or vehicle registration")


def _active_shipment(conn, vehicle_id: int) -> dict | None:
    return one(conn, """select * from shipments where vehicle_id=%s and status in ('unloading','in_transit','at_risk','planned')
        order by case status when 'unloading' then 0 when 'in_transit' then 1 else 2 end, route_sequence limit 1""",
               (vehicle_id,))


# ───────────────────────── context for the engine ─────────────────────────

def _remaining_stops(conn, vehicle_id: int) -> list[Stop]:
    rows = all_(conn, """
        select a.id, a.kind, a.location_name, a.window_start, a.window_end, a.scheduled_at, a.service_minutes,
               s.id as shipment_id, s.reference, s.weight_kg, s.pallets, s.origin_lat, s.origin_lon,
               s.destination_lat, s.destination_lon, c.id as customer_id, c.name as customer_name,
               c.late_penalty_eur_per_hour, c.sla_tier
        from delivery_appointments a join shipments s on s.id = a.shipment_id join customers c on c.id = s.customer_id
        where s.vehicle_id = %s and s.status in ('planned','in_transit','at_risk')
          and a.status in ('scheduled','at_risk','rescheduled')
        order by a.scheduled_at""", (vehicle_id,))
    return [Stop(appointment_id=r["id"], shipment_id=r["shipment_id"], shipment_reference=r["reference"],
                 customer_id=r["customer_id"], customer_name=r["customer_name"], kind=r["kind"],
                 location_name=r["location_name"],
                 lat=r["origin_lat"] if r["kind"] == "pickup" else r["destination_lat"],
                 lon=r["origin_lon"] if r["kind"] == "pickup" else r["destination_lon"],
                 window_start=r["window_start"], window_end=r["window_end"], scheduled_at=r["scheduled_at"],
                 service_minutes=r["service_minutes"], penalty_eur_per_hour=float(r["late_penalty_eur_per_hour"]),
                 weight_kg=r["weight_kg"], pallets=r["pallets"],
                 late_weight_eur_per_min=SLA_WEIGHT.get(r["sla_tier"], 2.0), sla_tier=r["sla_tier"]) for r in rows]


def _candidates(conn, exclude_vehicle_id: int, now: datetime) -> list[Candidate]:
    rows = all_(conn, """
        select v.*, d.full_name, d.status as driver_status, d.driving_minutes_today, d.max_driving_minutes, d.shift_end
        from vehicles v left join drivers d on d.id = v.driver_id where v.id <> %s order by v.id""",
                (exclude_vehicle_id,))
    out = []
    for v in rows:
        busy = []
        span = one(conn, """select min(a.scheduled_at) as s, max(a.scheduled_at + make_interval(mins => a.service_minutes)) as e
            from delivery_appointments a join shipments s on s.id=a.shipment_id
            where s.vehicle_id=%s and s.status in ('planned','in_transit','at_risk','unloading')
              and a.status in ('scheduled','at_risk','rescheduled')""", (v["id"],))
        if span and span["s"]:
            busy.append((span["s"] - timedelta(minutes=60), span["e"]))  # 60 min positioning before first stop
        for r in all_(conn, "select lower(period) as s, upper(period) as e from vehicle_reservations where vehicle_id=%s",
                      (v["id"],)):
            busy.append((r["s"], r["e"]))
        out.append(Candidate(
            vehicle_id=v["id"], registration=v["registration"], vehicle_type=v["vehicle_type"], status=v["status"],
            capacity_kg=v["capacity_kg"], capacity_pallets=v["capacity_pallets"], location_name=v["current_location"],
            lat=v["current_lat"], lon=v["current_lon"], cost_per_km_eur=float(v["cost_per_km_eur"]),
            driver_id=v["driver_id"], driver_name=v["full_name"], driver_status=v["driver_status"],
            driving_minutes_today=v["driving_minutes_today"] or 0, max_driving_minutes=v["max_driving_minutes"] or 540,
            shift_end=v["shift_end"], busy=busy))
    return out


def build_context(conn, inc: dict) -> tuple[IncidentContext, dict]:
    if inc["delay_minutes"] is None:
        raise conflict("delay_unknown", "delay duration is unknown — clarification from the driver is required "
                                        "before impact can be calculated (FreightDesk never guesses a duration)")
    now = demo_now(conn)
    vehicle = one(conn, "select * from vehicles where id=%s", (inc["vehicle_id"],))
    driver = one(conn, "select * from drivers where id=%s", (inc["driver_id"],))
    stops = _remaining_stops(conn, vehicle["id"])
    onboard = {r["id"] for r in all_(conn, "select id from shipments where vehicle_id=%s and status='in_transit'",
                                      (vehicle["id"],))}
    pos = (vehicle["current_lat"], vehicle["current_lon"])
    loc_name = vehicle["current_location"]
    free_at = now + timedelta(minutes=inc["delay_minutes"])
    cm = cost_model()
    fc = forecast_route(stops, free_at, pos, avg_speed_kmh=cm.avg_speed_kmh, road_factor=cm.road_factor)
    threatened: list[int] = []
    for st in fc.stops:
        if st.status != "on_time" and st.shipment_id not in threatened:
            threatened.append(st.shipment_id)
    ctx = IncidentContext(now=now, free_at=free_at, start_pos=pos, start_location_name=loc_name,
                          remaining_stops=stops, onboard_shipment_ids=onboard, threatened_shipment_ids=threatened,
                          vehicle_cost_per_km_eur=float(vehicle["cost_per_km_eur"]),
                          driver_driving_minutes_today=driver["driving_minutes_today"],
                          driver_max_driving_minutes=driver["max_driving_minutes"], driver_shift_end=driver["shift_end"])
    baseline = forecast_route(stops, now, pos, avg_speed_kmh=cm.avg_speed_kmh, road_factor=cm.road_factor)
    return ctx, {"forecast": fc, "baseline": baseline, "vehicle": vehicle, "driver": driver}


# ───────────────────────── impact (Workflow B) ─────────────────────────

def analyse_impact(incident_id: int, actor: str = "system") -> dict:
    with tx() as conn:
        inc = one(conn, "select * from incidents where id=%s for update", (incident_id,))
        if not inc:
            raise not_found("incident", incident_id)
        if inc["status"] in ("approved", "rejected", "resolved"):
            raise conflict("incident_closed", f"incident is already {inc['status']}")
        if inc["status"] == "needs_clarification":
            raise conflict("needs_clarification", "waiting for the driver to state the expected delay",
                           {"clarification_question": inc["clarification_question"]})
        ctx, extra = build_context(conn, inc)
        fc, base = extra["forecast"], extra["baseline"]
        impact = {
            "calculated_at": ctx.now.isoformat(),
            "basis": {"delay_minutes": inc["delay_minutes"], "delay_certainty": inc["delay_certainty"],
                      "vehicle_free_at": ctx.free_at.isoformat(), "position": extra["vehicle"]["current_location"],
                      "note": "Arrival times are model estimates (straight-line distance × road factor, average speed). "
                              "The delay duration is the driver-reported " + inc["delay_certainty"] + " value."},
            "forecast": fc.to_dict(),
            "baseline_forecast": base.to_dict(),
            "threatened_shipment_ids": ctx.threatened_shipment_ids,
            "summary": {"stops_affected": fc.threatened_count, "appointments_missed": fc.missed_count,
                        "total_late_minutes": fc.total_late_minutes, "estimated_penalties_eur": fc.penalty_eur,
                        "downstream_customers": sorted({s.customer_name for s in fc.stops if s.status != "on_time"})},
        }
        # nothing threatened → nothing to decide: close it (the driver's report stays on record)
        new_status = "analysed" if fc.threatened_count else "resolved"
        conn.execute("update incidents set impact=%s, status=%s, version=version+1, updated_at=now() where id=%s",
                     (jsonb(impact), new_status, incident_id))
        # flag (estimate only) — planned times are NOT changed until a human approves a recovery
        for st in fc.stops:
            conn.execute("update delivery_appointments set estimated_at=%s, status=%s, updated_at=now() where id=%s",
                         (st.estimated_arrival, "at_risk" if st.status != "on_time" else "scheduled", st.appointment_id))
        if ctx.threatened_shipment_ids:
            conn.execute("update shipments set status='at_risk', updated_at=now() where id = any(%s) and status='planned'",
                         (ctx.threatened_shipment_ids,))
        log_activity(conn, "incident", incident_id, "impact_analysed", impact["summary"], actor=actor)
    return impact


# ───────────────────────── recommendations (Workflow C) ─────────────────────────

def recommend(incident_id: int, actor: str = "system") -> list[dict]:
    with tx() as conn:
        inc = one(conn, "select * from incidents where id=%s for update", (incident_id,))
        if not inc:
            raise not_found("incident", incident_id)
        if inc["status"] not in ("analysed", "awaiting_approval"):
            raise conflict("invalid_state", f"recommendations need an analysed incident (status is {inc['status']})")
        ctx, extra = build_context(conn, inc)
        cm = cost_model()
        cands = _candidates(conn, inc["vehicle_id"], ctx.now)
        options = build_options(ctx, cands, cm, get_settings().max_recommendations)
        base = extra["forecast"].to_dict()
        customers = {r["id"]: r for r in all_(conn, "select * from customers")}
        conn.execute("update recovery_recommendations set status='superseded' where incident_id=%s and status='proposed'",
                     (incident_id,))
        conn.execute("delete from recovery_recommendations where incident_id=%s and status='superseded'", (incident_id,))
        saved = []
        for o in options:
            o["explanation"] = explain(o, base)
            o["customer_drafts"] = _customer_drafts(o, base, customers)
            row = one(conn, """
                insert into recovery_recommendations(incident_id, rank, action_type, title, replacement_vehicle_id,
                  shipment_ids, feasible, infeasible_reasons, estimated_cost_eur, cost_breakdown, late_minutes_after,
                  score, explanation, customer_drafts, plan)
                values (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) returning id""",
                      (incident_id, o["rank"], o["action_type"], o["title"], o["replacement_vehicle_id"],
                       o["shipment_ids"], o["feasible"], o["infeasible_reasons"], o["estimated_cost_eur"],
                       jsonb(o["cost_breakdown"]), o["late_minutes_after"], o["score"], o["explanation"],
                       jsonb(o["customer_drafts"]), jsonb(o["plan"])))
            o["id"] = row["id"]
            saved.append(o)
        conn.execute("update incidents set status='awaiting_approval', version=version+1, updated_at=now() where id=%s",
                     (incident_id,))
        best = next((o for o in saved if o["feasible"]), None)
        conn.execute(
            "insert into notifications(incident_id, channel, audience, recipient, subject, body, language, status, "
            "idempotency_key) values (%s,'slack','dispatcher','#dispatch-alerts',%s,%s,'en','queued',%s) "
            "on conflict (idempotency_key) do update set body = excluded.body, status='queued'",
            (incident_id, f"Incident #{incident_id} needs a decision",
             _dispatcher_alert(inc, extra, best), f"dispatcher-alert:{incident_id}"))
        log_activity(conn, "incident", incident_id, "recommendations_generated",
                     {"count": len(saved), "best": best["title"] if best else None}, actor=actor)
    return saved


def _dispatcher_alert(inc, extra, best) -> str:
    fc = extra["forecast"]
    v = extra["vehicle"]["registration"]
    head = (f":rotating_light: {inc['incident_type'].replace('_', ' ')} – {v} – "
            f"{inc['delay_minutes']} min ({inc['delay_certainty']}). {fc.missed_count} appointment(s) at risk of being "
            f"missed, {fc.total_late_minutes} late min, est. penalties €{fc.penalty_eur:.0f}.")
    if best:
        head += f"\nRecommended: {best['title']} — est. €{best['estimated_cost_eur']:.0f}, {best['late_minutes_after']} late min after."
    return head + f"\nApprove: POST /incidents/{inc['id']}/approve"


def _customer_drafts(option: dict, base: dict, customers: dict) -> list[dict]:
    """One draft per customer whose appointment moves, using the times this option would produce."""
    plan = option["plan"]
    after: dict[int, dict] = {}
    for key in ("incident_vehicle_forecast",):
        for st in plan.get(key, {}).get("stops", []):
            after[st["appointment_id"]] = st
    for st in plan.get("replacement", {}).get("forecast", {}).get("stops", []):
        if st["appointment_id"] > 0:
            after[st["appointment_id"]] = st
    drafts = []
    seen = set()
    for st in base["stops"]:
        if st["status"] == "on_time":
            continue
        new = after.get(st["appointment_id"], st)
        if option["action_type"] == "reschedule_appointments":
            new = st
        if new["shift_minutes"] <= 15 and option["action_type"] == "reassign_shipment":
            continue  # recovery brings it back on plan — no customer message needed
        cust = customers[st["customer_id"]]
        key = (cust["id"], st["shipment_reference"], st["kind"])
        if key in seen:
            continue
        seen.add(key)
        msg = messaging.customer_email(cust["language"], cust["contact_name"], st["shipment_reference"], st["kind"],
                                       st["scheduled_at"], new["estimated_arrival"], option["action_type"], cust["name"])
        drafts.append({"customer_id": cust["id"], "customer": cust["name"], "to": cust["contact_email"],
                       "language": cust["language"], "shipment_reference": st["shipment_reference"],
                       "estimated_new_time": new["estimated_arrival"], "is_estimate": True, **msg})
    return drafts


def analyse(incident_id: int, actor: str = "system") -> dict:
    impact = analyse_impact(incident_id, actor)
    if not impact["summary"]["stops_affected"]:
        return {"impact": impact, "recommendations": [], "action": "none_required"}
    recs = recommend(incident_id, actor)
    return {"impact": impact, "recommendations": recs}


# ───────────────────────── human decision (Workflow D) ─────────────────────────

def approve(incident_id: int, recommendation_id: int | None, decided_by: str, reason: str | None = None,
            replacement_vehicle_id: int | None = None, expected_version: int | None = None) -> dict:
    cm = cost_model()
    with tx() as conn:
        inc = one(conn, "select * from incidents where id=%s for update", (incident_id,))
        if not inc:
            raise not_found("incident", incident_id)
        if inc["status"] != "awaiting_approval":
            raise conflict("invalid_state", f"incident is {inc['status']}, not awaiting_approval")
        if expected_version is not None and expected_version != inc["version"]:
            raise conflict("version_mismatch", "incident changed since you loaded it — reload and decide again",
                           {"current_version": inc["version"]})
        if recommendation_id is None:
            rec = one(conn, "select * from recovery_recommendations where incident_id=%s and status='proposed' and feasible "
                            "order by rank limit 1 for update", (incident_id,))
        else:
            rec = one(conn, "select * from recovery_recommendations where id=%s and incident_id=%s for update",
                      (recommendation_id, incident_id))
        if not rec:
            raise not_found("recommendation", recommendation_id or "(best)")
        if rec["status"] != "proposed":
            raise conflict("recommendation_not_open", f"recommendation is {rec['status']}")

        decision = "approved"
        ctx, extra = build_context(conn, inc)
        plan = rec["plan"]
        if rec["action_type"] == "reassign_shipment" or replacement_vehicle_id is not None:
            vid = replacement_vehicle_id or rec["replacement_vehicle_id"]
            if replacement_vehicle_id is not None and replacement_vehicle_id != rec["replacement_vehicle_id"]:
                decision = "modified"
            ships = list(rec["shipment_ids"]) or ctx.threatened_shipment_ids[:1]
            # lock the vehicle row, then re-validate against the CURRENT state (another approval may have taken it)
            if not one(conn, "select id from vehicles where id=%s for update", (vid,)):
                raise not_found("vehicle", vid)
            cand = next((c for c in _candidates(conn, inc["vehicle_id"], ctx.now) if c.vehicle_id == vid), None)
            if cand is None:
                raise conflict("invalid_vehicle", "the incident vehicle cannot replace itself")
            fresh = option_reassign(ctx, cand, ships, cm)
            if not fresh["feasible"]:
                conn.execute("update recovery_recommendations set status='stale' where id=%s", (rec["id"],))
                conn.commit()
                raise conflict("option_unavailable", "the selected option is no longer feasible",
                               {"reasons": fresh["infeasible_reasons"]})
            plan = fresh["plan"]
            r = plan["reservation"]
            try:
                with conn.transaction():
                    conn.execute("insert into vehicle_reservations(vehicle_id, incident_id, period) "
                                 "values (%s,%s,tstzrange(%s,%s))", (vid, incident_id, r["start"], r["end"]))
            except pgerr.ExclusionViolation:
                raise conflict("vehicle_double_booked", "replacement vehicle was just reserved for another recovery")
            conn.execute("update shipments set vehicle_id=%s, status=case when status='at_risk' then 'planned' else status end,"
                         " version=version+1, updated_at=now() where id = any(%s)", (vid, ships))
            conn.execute("update vehicles set status='on_route', version=version+1 where id=%s", (vid,))
            for st in plan["replacement"]["forecast"]["stops"]:
                if st["appointment_id"] > 0:
                    conn.execute("update delivery_appointments set estimated_at=%s, status=%s, updated_at=now() where id=%s",
                                 (st["estimated_arrival"], "at_risk" if st["status"] == "missed" else "scheduled",
                                  st["appointment_id"]))
            rec_vehicle = vid
        else:
            rec_vehicle = None
        for st in plan.get("incident_vehicle_forecast", {}).get("stops", []):
            new_status = "rescheduled" if rec["action_type"] == "reschedule_appointments" and st["status"] == "missed" \
                else ("at_risk" if st["status"] != "on_time" else "scheduled")
            conn.execute("update delivery_appointments set estimated_at=%s, status=%s, updated_at=now() where id=%s",
                         (st["estimated_arrival"], new_status, st["appointment_id"]))
        conn.execute("update shipments s set status='planned', updated_at=now() where s.status='at_risk' and not exists "
                     "(select 1 from delivery_appointments a where a.shipment_id=s.id and a.status='at_risk')")
        if inc["incident_type"] in ("breakdown", "accident"):
            conn.execute("update vehicles set status='broken_down', version=version+1 where id=%s", (inc["vehicle_id"],))

        conn.execute("update recovery_recommendations set status='selected' where id=%s", (rec["id"],))
        conn.execute("update recovery_recommendations set status='rejected' where incident_id=%s and id<>%s and status='proposed'",
                     (incident_id, rec["id"]))
        dec = one(conn, "insert into approval_decisions(incident_id, recommendation_id, decision, decided_by, reason, "
                        "modifications) values (%s,%s,%s,%s,%s,%s) returning id, created_at",
                  (incident_id, rec["id"], decision, decided_by, reason,
                   jsonb({"replacement_vehicle_id": replacement_vehicle_id}) if replacement_vehicle_id else None))
        conn.execute("update incidents set status='approved', version=version+1, updated_at=now() where id=%s", (incident_id,))
        _queue_execution_notifications(conn, inc, rec, plan, extra, rec_vehicle)
        log_activity(conn, "incident", incident_id, f"recovery_{decision}",
                     {"recommendation_id": rec["id"], "action": rec["action_type"], "replacement_vehicle_id": rec_vehicle},
                     actor=decided_by)
    return {"decision_id": dec["id"], "decision": decision, "recommendation_id": rec["id"],
            "incident": get_incident(incident_id)}


def reject(incident_id: int, decided_by: str, reason: str | None, recommendation_id: int | None = None) -> dict:
    with tx() as conn:
        inc = one(conn, "select * from incidents where id=%s for update", (incident_id,))
        if not inc:
            raise not_found("incident", incident_id)
        if inc["status"] not in ("awaiting_approval", "analysed", "needs_clarification", "open"):
            raise conflict("invalid_state", f"incident is {inc['status']}")
        if recommendation_id is not None:
            rec = one(conn, "select id from recovery_recommendations where id=%s and incident_id=%s for update",
                      (recommendation_id, incident_id))
            if not rec:
                raise not_found("recommendation", recommendation_id)
            conn.execute("update recovery_recommendations set status='rejected' where id=%s", (recommendation_id,))
            remaining = one(conn, "select count(*) n from recovery_recommendations where incident_id=%s and status='proposed'"
                                  " and feasible", (incident_id,))["n"]
            new_status = "awaiting_approval" if remaining else "rejected"
        else:
            conn.execute("update recovery_recommendations set status='rejected' where incident_id=%s and status='proposed'",
                         (incident_id,))
            new_status = "rejected"
        dec = one(conn, "insert into approval_decisions(incident_id, recommendation_id, decision, decided_by, reason) "
                        "values (%s,%s,'rejected',%s,%s) returning id", (incident_id, recommendation_id, decided_by, reason))
        conn.execute("update incidents set status=%s, version=version+1, updated_at=now() where id=%s",
                     (new_status, incident_id))
        log_activity(conn, "incident", incident_id, "recovery_rejected",
                     {"recommendation_id": recommendation_id, "reason": reason}, actor=decided_by)
    return {"decision_id": dec["id"], "decision": "rejected", "incident": get_incident(incident_id)}


def _queue_execution_notifications(conn, inc, rec, plan, extra, rec_vehicle) -> None:
    def q(channel, audience, recipient, subject, body, lang, key):
        conn.execute("insert into notifications(incident_id, channel, audience, recipient, subject, body, language, status,"
                     " idempotency_key) values (%s,%s,%s,%s,%s,%s,%s,'queued',%s) on conflict (idempotency_key) do nothing",
                     (inc["id"], channel, audience, recipient, subject, body, lang, key))

    for d in rec["customer_drafts"]:
        q("email", "customer", d["to"], d["subject"], d["body"], d["language"],
          f"cust:{inc['id']}:{rec['id']}:{d['shipment_reference']}")
    drv = extra["driver"]
    refs = [r["reference"] for r in all_(conn, "select reference from shipments where id = any(%s)", (rec["shipment_ids"],))]
    own_stops = plan.get("incident_vehicle_forecast", {}).get("stops", [])
    role = "handover" if rec_vehicle else "continue"
    q("driver_app", "driver", drv["phone"], "Dispatch instructions",
      messaging.driver_instruction(drv["language"], drv["full_name"].split()[0],
                                   messaging.driver_lines(drv["language"], role, refs, inc["location_text"], own_stops)),
      drv["language"], f"drv:{inc['id']}:{rec['id']}:{drv['id']}")
    if rec_vehicle:
        rd = one(conn, "select d.* from drivers d join vehicles v on v.driver_id=d.id where v.id=%s", (rec_vehicle,))
        rstops = [s for s in plan["replacement"]["forecast"]["stops"]]
        q("driver_app", "driver", rd["phone"], "New assignment",
          messaging.driver_instruction(rd["language"], rd["full_name"].split()[0],
                                       messaging.driver_lines(rd["language"], "replacement", refs, None, rstops)),
          rd["language"], f"drv:{inc['id']}:{rec['id']}:{rd['id']}")
    q("slack", "dispatcher", "#dispatch-alerts", f"Incident #{inc['id']} recovery approved",
      f":white_check_mark: Incident #{inc['id']} ({extra['vehicle']['registration']}): approved '{rec['title']}' — "
      f"est. €{float(rec['estimated_cost_eur']):.0f}, {rec['late_minutes_after']} late min after recovery.",
      "en", f"slack-approved:{inc['id']}:{rec['id']}")


# ───────────────────────── reads ─────────────────────────

def _incident_row(conn, incident_id: int) -> dict:
    inc = one(conn, """select i.*, v.registration, d.full_name as driver_name, s.reference as shipment_reference,
                              m.body as driver_message
                       from incidents i left join vehicles v on v.id=i.vehicle_id left join drivers d on d.id=i.driver_id
                       left join shipments s on s.id=i.shipment_id left join driver_messages m on m.id=i.driver_message_id
                       where i.id=%s""", (incident_id,))
    if not inc:
        raise not_found("incident", incident_id)
    inc["recommendations"] = all_(conn, "select * from recovery_recommendations where incident_id=%s order by rank",
                                  (incident_id,))
    inc["decisions"] = all_(conn, "select * from approval_decisions where incident_id=%s order by created_at", (incident_id,))
    inc["notifications"] = all_(conn, "select * from notifications where incident_id=%s order by id", (incident_id,))
    return inc


def get_incident(incident_id: int) -> dict:
    with tx() as conn:
        return _incident_row(conn, incident_id)
