"""Delay propagation, buffer consumption, arrival-time calculation and appointment-conflict detection.

Pure functions, no I/O, no AI. Every number here is reproducible from the inputs.

Model
-----
The vehicle becomes free at `free_at` at position `start_pos` (end of the delayed unloading,
or end of the breakdown repair). It then visits its remaining stops in planned order:

    arrival_i   = departure_{i-1} + travel(prev_pos, stop_i)
    estimated_i = max(arrival_i, scheduled_i)          # never earlier than the plan
    departure_i = estimated_i + service_i
    late_i      = max(0, estimated_i - window_end_i)

Slack between stops in the original plan is consumed automatically (that is the "schedule
buffer"); the appointment window (window_end - scheduled) is the "appointment buffer".
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta

from .geo import road_km, travel_minutes


@dataclass
class Stop:
    appointment_id: int
    shipment_id: int
    shipment_reference: str
    customer_id: int
    customer_name: str
    kind: str                      # pickup | delivery
    location_name: str
    lat: float
    lon: float
    window_start: datetime
    window_end: datetime
    scheduled_at: datetime
    service_minutes: int = 45
    penalty_eur_per_hour: float = 0.0
    weight_kg: int = 0
    pallets: int = 0
    late_weight_eur_per_min: float = 2.0   # service-quality weight (by customer SLA), ranking only
    sla_tier: str = "standard"

    @property
    def pos(self) -> tuple[float, float]:
        return (self.lat, self.lon)


@dataclass
class StopForecast:
    appointment_id: int
    shipment_id: int
    shipment_reference: str
    customer_id: int
    customer_name: str
    kind: str
    location_name: str
    scheduled_at: str
    estimated_arrival: str
    window_end: str
    shift_minutes: int             # estimated - scheduled
    buffer_minutes: int            # window_end - scheduled (appointment buffer in the plan)
    buffer_used_minutes: int
    late_minutes: int
    status: str                    # on_time | at_risk | missed
    penalty_eur: float
    travel_km: float
    travel_minutes: int


@dataclass
class Forecast:
    free_at: str
    stops: list[StopForecast] = field(default_factory=list)
    total_late_minutes: int = 0
    threatened_count: int = 0      # missed + at_risk
    missed_count: int = 0
    penalty_eur: float = 0.0
    driving_minutes: int = 0
    driving_km: float = 0.0
    service_impact_eur: float = 0.0   # SLA-weighted lateness, used for ranking (not money)
    finish_at: str | None = None

    def to_dict(self) -> dict:
        return asdict(self)


def _iso(d: datetime) -> str:
    return d.isoformat()


def forecast_route(stops: list[Stop], free_at: datetime, start_pos: tuple[float, float], *,
                   avg_speed_kmh: float = 68.0, road_factor: float = 1.25,
                   at_risk_ratio: float = 0.5) -> Forecast:
    """Simulate the vehicle visiting `stops` (already in planned order) from `start_pos` at `free_at`."""
    fc = Forecast(free_at=_iso(free_at))
    t = free_at
    pos = start_pos
    for s in stops:
        km = road_km(pos, s.pos, road_factor)
        mins = travel_minutes(pos, s.pos, avg_speed_kmh, road_factor)
        arrival = t + timedelta(minutes=mins)
        estimated = max(arrival, s.scheduled_at)
        shift = int((estimated - s.scheduled_at).total_seconds() // 60)
        buffer = max(0, int((s.window_end - s.scheduled_at).total_seconds() // 60))
        late = max(0, int((estimated - s.window_end).total_seconds() // 60))
        used = min(shift, buffer)
        if late > 0:
            status = "missed"
        elif buffer > 0 and used >= buffer * at_risk_ratio and shift > 0:
            status = "at_risk"
        elif buffer == 0 and shift > 0:
            status = "at_risk"
        else:
            status = "on_time"
        penalty = round(late / 60 * s.penalty_eur_per_hour, 2)
        fc.stops.append(StopForecast(
            appointment_id=s.appointment_id, shipment_id=s.shipment_id,
            shipment_reference=s.shipment_reference, customer_id=s.customer_id,
            customer_name=s.customer_name, kind=s.kind, location_name=s.location_name,
            scheduled_at=_iso(s.scheduled_at), estimated_arrival=_iso(estimated),
            window_end=_iso(s.window_end), shift_minutes=shift, buffer_minutes=buffer,
            buffer_used_minutes=used, late_minutes=late, status=status, penalty_eur=penalty,
            travel_km=km, travel_minutes=mins,
        ))
        fc.total_late_minutes += late
        fc.penalty_eur = round(fc.penalty_eur + penalty, 2)
        fc.service_impact_eur = round(fc.service_impact_eur + late * s.late_weight_eur_per_min, 2)
        fc.driving_minutes += mins
        fc.driving_km = round(fc.driving_km + km, 1)
        if status != "on_time":
            fc.threatened_count += 1
        if status == "missed":
            fc.missed_count += 1
        t = estimated + timedelta(minutes=s.service_minutes)
        pos = s.pos
    fc.finish_at = _iso(t)
    return fc


def driver_hours_check(driving_minutes_today: int, max_driving_minutes: int, extra_driving: int,
                       shift_end: datetime | None, finish_at: datetime) -> dict:
    remaining = max_driving_minutes - driving_minutes_today
    issues = []
    if extra_driving > remaining:
        issues.append(f"needs {extra_driving} min driving but only {remaining} min left under the daily limit")
    overtime = 0
    if shift_end is not None and finish_at > shift_end:
        overtime = int((finish_at - shift_end).total_seconds() // 60)
        issues.append(f"finishes {overtime} min after shift end")
    return {"ok": not issues, "remaining_driving_minutes": remaining, "overtime_minutes": overtime,
            "issues": issues}
