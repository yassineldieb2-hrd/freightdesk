"""Deterministic decision engine: delay propagation, cascading conflicts, validation, ranking."""
from datetime import datetime, timedelta, timezone

from app.engine.geo import CITIES, road_km, travel_minutes
from app.engine.recovery import Candidate, CostModel, IncidentContext, build_options, option_reassign
from app.engine.scheduling import Stop, driver_hours_check, forecast_route

T0 = datetime(2026, 12, 21, 9, 0, tzinfo=timezone.utc)
STRYKOW = CITIES["Stryków"]
POZNAN = CITIES["Poznań"]
BERLIN = CITIES["Berlin"]


def stop(i, city, sched_min, window_min=60, kind="delivery", penalty=60.0, kg=8000, pallets=12, ship=None):
    lat, lon = CITIES[city]
    sched = T0 + timedelta(minutes=sched_min)
    return Stop(appointment_id=i, shipment_id=ship or i, shipment_reference=f"FD-{i}", customer_id=i,
                customer_name=f"Customer {i}", kind=kind, location_name=city, lat=lat, lon=lon,
                window_start=sched, window_end=sched + timedelta(minutes=window_min), scheduled_at=sched,
                penalty_eur_per_hour=penalty, weight_kg=kg, pallets=pallets)


def test_travel_model_is_deterministic_and_sane():
    km = road_km(STRYKOW, POZNAN)
    assert 230 < km < 300
    assert travel_minutes(STRYKOW, POZNAN) == travel_minutes(STRYKOW, POZNAN)
    assert 180 < travel_minutes(STRYKOW, POZNAN) < 280


def test_no_delay_all_on_time():
    mins = travel_minutes(STRYKOW, POZNAN)
    fc = forecast_route([stop(1, "Poznań", mins + 30)], T0, STRYKOW)
    assert fc.stops[0].status == "on_time"
    assert fc.total_late_minutes == 0 and fc.penalty_eur == 0


def test_two_hour_delay_propagates_and_cascades():
    """Free 2h later than planned → first stop late, the delay carries over to the next stop."""
    m1 = travel_minutes(STRYKOW, POZNAN)
    m2 = travel_minutes(POZNAN, BERLIN)
    stops = [stop(1, "Poznań", m1, window_min=60), stop(2, "Berlin", m1 + 45 + m2 + 30, window_min=60)]
    on_plan = forecast_route(stops, T0, STRYKOW)
    assert on_plan.total_late_minutes == 0
    late = forecast_route(stops, T0 + timedelta(minutes=120), STRYKOW)
    s1, s2 = late.stops
    assert s1.shift_minutes == 120 and s1.late_minutes == 60 and s1.status == "missed"
    assert s2.shift_minutes == 90 and s2.late_minutes == 30 and s2.status == "missed"   # cascade, minus its slack
    assert late.total_late_minutes == 90
    assert late.penalty_eur == round(60 / 60 * 60 + 30 / 60 * 60, 2)


def test_slack_absorbs_small_delay_but_flags_risk():
    m1 = travel_minutes(STRYKOW, POZNAN)
    fc = forecast_route([stop(1, "Poznań", m1, window_min=120)], T0 + timedelta(minutes=90), STRYKOW)
    assert fc.stops[0].late_minutes == 0
    assert fc.stops[0].status == "at_risk"


def test_driver_hours_limit():
    ok = driver_hours_check(300, 540, 200, None, T0)
    bad = driver_hours_check(400, 540, 200, T0, T0 + timedelta(minutes=30))
    assert ok["ok"] and ok["remaining_driving_minutes"] == 240
    assert not bad["ok"] and bad["overtime_minutes"] == 30 and len(bad["issues"]) == 2


def _ctx(delay=240):
    m1 = travel_minutes(STRYKOW, POZNAN)
    stops = [stop(1, "Poznań", m1, window_min=60, ship=101), stop(2, "Poznań", m1 + 60, window_min=60, ship=102)]
    return IncidentContext(now=T0, free_at=T0 + timedelta(minutes=delay), start_pos=STRYKOW,
                           start_location_name="Stryków", remaining_stops=stops, onboard_shipment_ids={101, 102},
                           threatened_shipment_ids=[101, 102], vehicle_cost_per_km_eur=1.1,
                           driver_driving_minutes_today=120, driver_max_driving_minutes=540, driver_shift_end=None)


def cand(vid=7, status="available", kg=24000, pallets=33, driver_status="on_duty", busy=None, city="Łódź"):
    lat, lon = CITIES[city]
    return Candidate(vehicle_id=vid, registration=f"TST {vid}", vehicle_type="tractor_trailer", status=status,
                     capacity_kg=kg, capacity_pallets=pallets, location_name=city, lat=lat, lon=lon,
                     cost_per_km_eur=1.2, driver_id=vid, driver_name=f"Driver {vid}", driver_status=driver_status,
                     busy=busy or [])


def test_replacement_validation_reasons():
    cm = CostModel()
    ctx = _ctx()
    assert option_reassign(ctx, cand(), [101], cm)["feasible"]
    assert "capacity" in " ".join(option_reassign(ctx, cand(kg=1000), [101], cm)["infeasible_reasons"])
    assert "off_duty" in " ".join(option_reassign(ctx, cand(driver_status="off_duty"), [101], cm)["infeasible_reasons"])
    assert "maintenance" in " ".join(option_reassign(ctx, cand(status="maintenance"), [101], cm)["infeasible_reasons"])
    busy = [(T0 + timedelta(minutes=30), T0 + timedelta(hours=10))]
    assert "conflict" in " ".join(option_reassign(ctx, cand(busy=busy), [101], cm)["infeasible_reasons"])


def test_replacement_offered_and_reduces_lateness_for_long_breakdown():
    opts = build_options(_ctx(delay=240), [cand()], CostModel())
    absorb = next(o for o in opts if o["action_type"] == "absorb_delay")
    reassign = [o for o in opts if o["action_type"] == "reassign_shipment" and o["feasible"]]
    assert reassign and min(o["late_minutes_after"] for o in reassign) < absorb["late_minutes_after"]
    assert all(o["estimated_cost_eur"] > 0 for o in reassign)
    assert [o["rank"] for o in opts] == list(range(1, len(opts) + 1))
    scores = [o["score"] for o in opts if o["feasible"]]
    assert scores == sorted(scores)                  # ranked by score


def test_no_replacement_available_falls_back_to_absorb_or_reschedule():
    blocked = [cand(1, status="maintenance"), cand(2, kg=500), cand(3, driver_status="off_duty")]
    opts = build_options(_ctx(), blocked, CostModel())
    feasible = [o for o in opts if o["feasible"]]
    assert feasible and all(o["action_type"] in ("absorb_delay", "reschedule_appointments") for o in feasible)
    shown = [o for o in opts if not o["feasible"]]
    assert len(shown) <= 2 and all(o["infeasible_reasons"] for o in shown)   # rejected options are explained


def test_engine_is_deterministic():
    a = build_options(_ctx(), [cand(), cand(8, city="Warszawa")], CostModel())
    b = build_options(_ctx(), [cand(), cand(8, city="Warszawa")], CostModel())
    assert [(o["title"], o["estimated_cost_eur"]) for o in a] == [(o["title"], o["estimated_cost_eur"]) for o in b]
