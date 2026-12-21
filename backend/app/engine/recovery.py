"""Replacement-vehicle matching, capacity / driver / conflict validation, cost estimation and ranking.

Pure and deterministic. Costs use the fictional rates in config (EUR) and are ESTIMATES.
"""
from __future__ import annotations

from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta

from .geo import road_km, travel_minutes
from .scheduling import Forecast, Stop, driver_hours_check, forecast_route


@dataclass
class CostModel:
    dispatch_fee_eur: float = 120.0
    reschedule_admin_fee_eur: float = 35.0
    transshipment_fee_eur: float = 90.0
    transshipment_minutes: int = 45
    driver_cost_eur_per_hour: float = 32.0
    avg_speed_kmh: float = 68.0
    road_factor: float = 1.25
    # probability-like factor that a customer REFUSES a new slot, by SLA tier (ranking only)
    reschedule_refusal: dict = field(default_factory=lambda: {"standard": 0.2, "priority": 0.5, "critical": 0.9})


@dataclass
class Candidate:
    vehicle_id: int
    registration: str
    vehicle_type: str
    status: str
    capacity_kg: int
    capacity_pallets: int
    location_name: str
    lat: float
    lon: float
    cost_per_km_eur: float
    driver_id: int | None
    driver_name: str | None
    driver_status: str | None
    driving_minutes_today: int = 0
    max_driving_minutes: int = 540
    shift_end: datetime | None = None
    busy: list[tuple[datetime, datetime]] = field(default_factory=list)  # planned work + reservations


@dataclass
class IncidentContext:
    now: datetime
    free_at: datetime
    start_pos: tuple[float, float]
    start_location_name: str
    remaining_stops: list[Stop]              # incident vehicle, planned order
    onboard_shipment_ids: set[int]           # cargo physically on the incident vehicle
    threatened_shipment_ids: list[int]       # in planned order
    vehicle_cost_per_km_eur: float
    driver_driving_minutes_today: int
    driver_max_driving_minutes: int
    driver_shift_end: datetime | None


def _fc(stops, free_at, pos, cm: CostModel) -> Forecast:
    return forecast_route(stops, free_at, pos, avg_speed_kmh=cm.avg_speed_kmh, road_factor=cm.road_factor)


def _score(cost: float, service_impact: float, extra: float = 0.0) -> float:
    """Ranking score = estimated money cost + SLA-weighted lateness (+ risk). Lower is better."""
    return round(cost + service_impact + extra, 2)


def option_absorb(ctx: IncidentContext, cm: CostModel) -> dict:
    fc = _fc(ctx.remaining_stops, ctx.free_at, ctx.start_pos, cm)
    hours = driver_hours_check(ctx.driver_driving_minutes_today, ctx.driver_max_driving_minutes,
                               fc.driving_minutes, ctx.driver_shift_end, datetime.fromisoformat(fc.finish_at))
    overtime_cost = round(hours["overtime_minutes"] / 60 * ctx_driver_rate(cm), 2)
    cost = round(fc.penalty_eur + overtime_cost, 2)
    reasons = [] if hours["remaining_driving_minutes"] >= fc.driving_minutes else \
        ["driver would exceed the daily driving limit (EU 561/2006)"]
    return {
        "action_type": "absorb_delay",
        "title": "Keep the plan and inform customers of the delay",
        "replacement_vehicle_id": None,
        "shipment_ids": [],
        "feasible": not reasons,
        "infeasible_reasons": reasons,
        "estimated_cost_eur": cost,
        "cost_breakdown": {"late_penalties_eur": fc.penalty_eur, "overtime_eur": overtime_cost},
        "late_minutes_after": fc.total_late_minutes,
        "score": _score(cost, fc.service_impact_eur),
        "plan": {"incident_vehicle_forecast": fc.to_dict(), "driver_hours": hours},
    }


def ctx_driver_rate(cm: CostModel) -> float:
    return cm.driver_cost_eur_per_hour


def option_reschedule(ctx: IncidentContext, cm: CostModel) -> dict | None:
    fc = _fc(ctx.remaining_stops, ctx.free_at, ctx.start_pos, cm)
    missed = [s for s in fc.stops if s.status == "missed"]
    if not missed:
        return None
    avoided = sum(s.penalty_eur for s in missed)
    sla = {st.appointment_id: st for st in ctx.remaining_stops}
    risk = 0.0
    for m in missed:
        st = sla[m.appointment_id]
        refusal = cm.reschedule_refusal.get(getattr(st, "sla_tier", "standard"), 0.5)
        risk += refusal * (m.penalty_eur + m.late_minutes * st.late_weight_eur_per_min)
    cost = round(cm.reschedule_admin_fee_eur * len(missed), 2)
    return {
        "action_type": "reschedule_appointments",
        "title": f"Request new time slots for {len(missed)} appointment(s)",
        "replacement_vehicle_id": None,
        "shipment_ids": sorted({s.shipment_id for s in missed}),
        "feasible": True,
        "infeasible_reasons": [],
        "estimated_cost_eur": cost,
        "cost_breakdown": {"admin_fees_eur": cost, "penalties_avoided_if_accepted_eur": round(avoided, 2),
                           "refusal_risk_eur": round(risk, 2)},
        "late_minutes_after": 0,
        "score": _score(cost, 0, extra=risk),
        "plan": {
            "requires_customer_acceptance": True,
            "new_slots": [{"appointment_id": s.appointment_id, "shipment_reference": s.shipment_reference,
                           "customer": s.customer_name, "kind": s.kind,
                           "proposed_arrival": s.estimated_arrival} for s in missed],
            "incident_vehicle_forecast": fc.to_dict(),
        },
    }


def _replacement_stops(ctx: IncidentContext, shipment_ids: list[int], cm: CostModel) -> list[Stop]:
    """Stops the replacement vehicle must make. Cargo already on the incident vehicle is
    transshipped at the incident location; otherwise the replacement does the pickup itself."""
    out: list[Stop] = []
    by_ship: dict[int, list[Stop]] = {}
    for s in ctx.remaining_stops:
        by_ship.setdefault(s.shipment_id, []).append(s)
    for sid in shipment_ids:
        stops = by_ship.get(sid, [])
        delivery = next((s for s in stops if s.kind == "delivery"), None)
        pickup = next((s for s in stops if s.kind == "pickup"), None)
        if delivery is None:
            continue
        if sid in ctx.onboard_shipment_ids:
            out.append(replace(
                delivery, appointment_id=-sid, kind="transshipment",
                location_name=ctx.start_location_name, lat=ctx.start_pos[0], lon=ctx.start_pos[1],
                window_start=ctx.now, window_end=delivery.window_end, scheduled_at=ctx.now,
                service_minutes=cm.transshipment_minutes, penalty_eur_per_hour=0.0,
            ))
        elif pickup is not None:
            out.append(pickup)
        out.append(delivery)
    return out


def _overlaps(busy: list[tuple[datetime, datetime]], start: datetime, end: datetime) -> bool:
    return any(b0 < end and start < b1 for b0, b1 in busy)


def option_reassign(ctx: IncidentContext, cand: Candidate, shipment_ids: list[int], cm: CostModel) -> dict:
    reasons: list[str] = []
    stops = _replacement_stops(ctx, shipment_ids, cm)
    ships = {s.shipment_id: s for s in stops if s.kind == "delivery"}

    # capacity (each shipment is carried on its own leg: pickup → delivery)
    for s in ships.values():
        if s.weight_kg > cand.capacity_kg:
            reasons.append(f"{s.shipment_reference}: {s.weight_kg} kg exceeds capacity {cand.capacity_kg} kg")
        if s.pallets > cand.capacity_pallets:
            reasons.append(f"{s.shipment_reference}: {s.pallets} pallets exceed capacity {cand.capacity_pallets}")

    # driver
    if cand.driver_id is None:
        reasons.append("no driver assigned")
    elif cand.driver_status != "on_duty":
        reasons.append(f"driver {cand.driver_name} is {cand.driver_status}")

    if cand.status not in ("available",):
        reasons.append(f"vehicle status is {cand.status}")

    start = ctx.now
    fc = _fc(stops, start, (cand.lat, cand.lon), cm)
    finish = datetime.fromisoformat(fc.finish_at)
    if _overlaps(cand.busy, start, finish):
        reasons.append("schedule conflict with existing work or another approved recovery")
    hours = driver_hours_check(cand.driving_minutes_today, cand.max_driving_minutes, fc.driving_minutes,
                               cand.shift_end, finish)
    if hours["remaining_driving_minutes"] < fc.driving_minutes:
        reasons.append("replacement driver would exceed the daily driving limit")

    # incident vehicle continues with whatever is left
    remaining = [s for s in ctx.remaining_stops if s.shipment_id not in shipment_ids]
    rest_fc = _fc(remaining, ctx.free_at, ctx.start_pos, cm)

    deadhead_km = fc.stops[0].travel_km if fc.stops else 0.0
    loaded_km = round(fc.driving_km - deadhead_km, 1)
    distance_cost = round(fc.driving_km * cand.cost_per_km_eur, 2)
    driver_cost = round((finish - start).total_seconds() / 3600 * cm.driver_cost_eur_per_hour, 2)
    transship = cm.transshipment_fee_eur if any(s.kind == "transshipment" for s in stops) else 0.0
    penalties = round(fc.penalty_eur + rest_fc.penalty_eur, 2)
    # credit: kilometres the incident vehicle no longer drives
    full_fc = _fc(ctx.remaining_stops, ctx.free_at, ctx.start_pos, cm)
    saved_km = max(0.0, round(full_fc.driving_km - rest_fc.driving_km, 1))
    saved = round(saved_km * ctx.vehicle_cost_per_km_eur, 2)
    cost = round(cm.dispatch_fee_eur + distance_cost + driver_cost + transship + penalties - saved, 2)
    late_after = fc.total_late_minutes + rest_fc.total_late_minutes
    refs = [s.shipment_reference for s in ships.values()]
    return {
        "action_type": "reassign_shipment",
        "title": f"Move {', '.join(refs)} to {cand.registration} ({cand.location_name})",
        "replacement_vehicle_id": cand.vehicle_id,
        "shipment_ids": list(shipment_ids),
        "feasible": not reasons,
        "infeasible_reasons": reasons,
        "estimated_cost_eur": cost,
        "cost_breakdown": {
            "dispatch_fee_eur": cm.dispatch_fee_eur, "distance_eur": distance_cost,
            "deadhead_km": deadhead_km, "loaded_km": loaded_km, "driver_time_eur": driver_cost,
            "transshipment_eur": transship, "remaining_late_penalties_eur": penalties,
            "incident_vehicle_km_saved": saved_km, "incident_vehicle_saving_eur": -saved,
        },
        "late_minutes_after": late_after,
        "score": _score(cost, fc.service_impact_eur + rest_fc.service_impact_eur),
        "plan": {
            "replacement": {"vehicle_id": cand.vehicle_id, "registration": cand.registration,
                            "driver": cand.driver_name, "start": start.isoformat(), "finish": fc.finish_at,
                            "forecast": fc.to_dict(), "driver_hours": hours},
            "incident_vehicle_forecast": rest_fc.to_dict(),
            "reservation": {"vehicle_id": cand.vehicle_id, "start": start.isoformat(), "end": fc.finish_at},
        },
    }


def build_options(ctx: IncidentContext, candidates: list[Candidate], cm: CostModel,
                  max_options: int = 5) -> list[dict]:
    options = [option_absorb(ctx, cm)]
    r = option_reschedule(ctx, cm)
    if r:
        options.append(r)
    subsets: list[list[int]] = []
    for sid in ctx.threatened_shipment_ids:          # each threatened shipment on its own …
        subsets.append([sid])
    if len(ctx.threatened_shipment_ids) > 1:          # … and all of them together
        subsets.append(list(ctx.threatened_shipment_ids))
    reassign = [option_reassign(ctx, c, sub, cm) for sub in subsets for c in candidates]
    feasible_reassign = sorted([o for o in reassign if o["feasible"]], key=lambda o: o["score"])
    infeasible_reassign = sorted([o for o in reassign if not o["feasible"]], key=lambda o: o["score"])
    options += feasible_reassign
    ranked = rank(options)
    # keep the best feasible ones, then show up to 2 rejected alternatives for transparency
    best = [o for o in ranked if o["feasible"]][:max_options]
    shown_infeasible = infeasible_reassign[:2]
    result = best + shown_infeasible
    for i, o in enumerate(result, start=1):
        o["rank"] = i
    return result


def rank(options: list[dict]) -> list[dict]:
    """Feasible first, then lowest score (cost + weighted lateness), then lowest cost; stable."""
    return sorted(options, key=lambda o: (not o["feasible"], o["score"], o["estimated_cost_eur"]))


def explain(option: dict, baseline: dict) -> str:
    """Plain-language deterministic explanation (no AI): every number comes from the engine."""
    at = option["action_type"]
    late = option["late_minutes_after"]
    cost = option["estimated_cost_eur"]
    base_late = baseline["total_late_minutes"]
    if not option["feasible"]:
        return "Not feasible: " + "; ".join(option["infeasible_reasons"]) + "."
    if at == "absorb_delay":
        if base_late == 0:
            return ("The schedule buffers absorb the delay: no appointment is expected to be missed. "
                    f"Estimated extra cost €{cost:.0f}.")
        return (f"No vehicle changes. {baseline['missed_count']} appointment(s) are expected to be missed by "
                f"{base_late} min in total; estimated penalties and overtime €{cost:.0f}.")
    if at == "reschedule_appointments":
        return (f"Ask customers for new slots on {len(option['plan']['new_slots'])} appointment(s). If they accept, no penalties apply "
                f"(est. admin cost €{cost:.0f}). Risk: customers may refuse; this is not confirmed.")
    b = option["cost_breakdown"]
    rep = option["plan"]["replacement"]
    trans = " Cargo is transferred at the incident location." if b.get("transshipment_eur") else ""
    return (f"{rep['registration']} (driver {rep['driver']}) drives {b['deadhead_km']:.0f} km empty to take over."
            f"{trans} Expected lateness after recovery: {late} min (was {base_late} min). "
            f"Estimated cost €{cost:.0f}.")
