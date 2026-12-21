"""Service-level workflow against a real PostgreSQL database: persistence, duplicates, approvals, concurrency."""
import threading

import psycopg
import pytest

from app import db
from app.errors import AppError
from app.services import incidents as svc
from app.services import notifications as notif


def ingest(sc, key, scenario):
    s = scenario[key]
    return svc.ingest_message(f"test-{key}", s["message"], phone=s["phone"])


def count(table, where="true", params=None):
    with db.tx() as conn:
        return db.one(conn, f"select count(*) as n from {table} where {where}", params)["n"]


def test_seed_is_repeatable(seeded):
    assert seeded["vehicles"] == 15 and seeded["drivers"] == 15 and seeded["shipments"] == 30
    again = svc_reset()
    assert again == seeded
    assert count("incidents") == 0


def svc_reset():
    from app.seed import reset_and_seed
    return reset_and_seed()


def test_scenario1_polish_delay_persisted_and_analysed(seeded, scenario):
    res = ingest(None, "warehouse_delay", scenario)
    inc = res["incident"]
    assert inc["status"] == "open" and inc["delay_minutes"] == 120 and inc["language"] == "pl"
    assert inc["delay_certainty"] == "estimated"
    # persisted: message, incident, activity
    assert count("driver_messages") == 1 and count("incidents") == 1
    assert count("activity_logs", "entity_type='incident' and entity_id=%s", (inc["id"],)) >= 1

    out = svc.analyse(inc["id"])
    inc = svc.get_incident(inc["id"])
    assert inc["status"] == "awaiting_approval"
    assert inc["impact"]["summary"]["appointments_missed"] >= 1
    assert "estimate" in inc["impact"]["basis"]["note"]
    recs = inc["recommendations"]
    assert recs and recs[0]["feasible"] and recs[0]["rank"] == 1
    assert all(r["explanation"] for r in recs)
    assert any(r["action_type"] == "absorb_delay" for r in recs)
    # impacted appointments are marked at risk as ESTIMATES, not facts
    assert count("delivery_appointments", "status='at_risk'") >= 1
    assert out


def test_scenario2_breakdown_evaluates_replacements(seeded, scenario):
    inc = ingest(None, "breakdown", scenario)["incident"]
    assert inc["incident_type"] == "breakdown" and inc["delay_minutes"] == 240
    svc.analyse(inc["id"])
    recs = svc.get_incident(inc["id"])["recommendations"]
    assert recs[0]["action_type"] == "reassign_shipment" and recs[0]["replacement_vehicle_id"]
    assert any(not r["feasible"] and r["infeasible_reasons"] for r in recs)   # rejected candidates explained


def test_scenario3_never_invents_a_duration(seeded, scenario):
    inc = ingest(None, "uncertain_delay", scenario)["incident"]
    assert inc["status"] == "needs_clarification"
    assert inc["delay_minutes"] is None
    with pytest.raises(AppError) as e:
        svc.analyse(inc["id"])
    assert e.value.status == 409 and e.value.code in ("needs_clarification", "delay_unknown")
    # a clarification question was queued for the driver
    assert count("notifications", "incident_id=%s and audience='driver'", (inc["id"],)) == 1


def test_clarification_follow_up_updates_same_incident(seeded, scenario):
    s = scenario["uncertain_delay"]
    first = svc.ingest_message("q1", s["message"], phone=s["phone"])["incident"]
    second = svc.ingest_message("q2", "They now say about 90 minutes.", phone=s["phone"])["incident"]
    assert second["id"] == first["id"]
    assert second["delay_minutes"] == 90 and second["status"] == "open"


def test_delay_with_no_impact_is_resolved(seeded, scenario):
    """A 10-minute delay that the schedule's slack absorbs → no decision needed, incident closed."""
    s = scenario["warehouse_delay"]
    inc = svc.ingest_message("small", "Czekam na rozładunek, jeszcze około 10 minut.", phone=s["phone"])["incident"]
    assert inc["delay_minutes"] == 10
    out = svc.analyse(inc["id"])
    after = svc.get_incident(inc["id"])
    assert out.get("action") == "none_required" and after["status"] == "resolved" and after["recommendations"] == []


def test_duplicate_webhook_creates_one_incident(seeded, scenario):
    a = ingest(None, "warehouse_delay", scenario)
    b = ingest(None, "warehouse_delay", scenario)
    assert b["duplicate"] is True and b["incident"]["id"] == a["incident"]["id"]
    assert count("incidents") == 1 and count("driver_messages") == 1


def test_unknown_sender_is_rejected(seeded):
    with pytest.raises(AppError) as e:
        svc.ingest_message("x1", "Truck broken down", phone="+48000000000")
    assert e.value.status in (404, 422)
    assert count("incidents") == 0


def _ready(scenario, key):
    inc = ingest(None, key, scenario)["incident"]
    svc.analyse(inc["id"])
    return svc.get_incident(inc["id"])


def test_approve_reassigns_and_queues_notifications(seeded, scenario):
    inc = _ready(scenario, "breakdown")
    best = inc["recommendations"][0]
    out = svc.approve(inc["id"], None, "dispatcher.test")
    assert out["decision"] == "approved" and out["recommendation_id"] == best["id"]
    after = out["incident"]
    assert after["status"] == "approved"
    assert {r["status"] for r in after["recommendations"]} <= {"selected", "rejected"}
    assert count("vehicle_reservations", "vehicle_id=%s", (best["replacement_vehicle_id"],)) == 1
    assert count("shipments", "vehicle_id=%s and id = any(%s)",
                 (best["replacement_vehicle_id"], best["shipment_ids"])) == len(best["shipment_ids"])
    assert count("vehicles", "id=%s and status='broken_down'", (inc["vehicle_id"],)) == 1
    assert count("approval_decisions", "incident_id=%s", (inc["id"],)) == 1
    sent = notif.dispatch_queued(inc["id"])
    rows = notif.list_notifications(incident_id=inc["id"])
    assert sent and rows and all(n["status"] == "sent_simulated" for n in rows)
    assert {n["channel"] for n in rows} >= {"email", "driver_app", "slack"}


def test_cannot_approve_twice(seeded, scenario):
    inc = _ready(scenario, "warehouse_delay")
    svc.approve(inc["id"], None, "a")
    with pytest.raises(AppError) as e:
        svc.approve(inc["id"], None, "b")
    assert e.value.status == 409


def test_version_mismatch_rejected(seeded, scenario):
    inc = _ready(scenario, "warehouse_delay")
    with pytest.raises(AppError) as e:
        svc.approve(inc["id"], None, "a", expected_version=inc["version"] - 1)
    assert e.value.code == "version_mismatch"


def test_reject_whole_incident(seeded, scenario):
    inc = _ready(scenario, "warehouse_delay")
    out = svc.reject(inc["id"], "dispatcher.test", "customer agreed to wait")
    after = svc.get_incident(inc["id"])
    assert out and after["status"] == "rejected"
    assert all(r["status"] == "rejected" for r in after["recommendations"])
    assert after["decisions"][-1]["decision"] == "rejected"
    assert count("vehicle_reservations") == 0


def test_reject_single_option_keeps_others_open(seeded, scenario):
    inc = _ready(scenario, "warehouse_delay")
    first = inc["recommendations"][0]
    svc.reject(inc["id"], "d", "no", recommendation_id=first["id"])
    after = svc.get_incident(inc["id"])
    assert after["status"] == "awaiting_approval"
    assert next(r for r in after["recommendations"] if r["id"] == first["id"])["status"] == "rejected"
    out = svc.approve(after["id"], None, "d")      # best remaining option
    assert out["recommendation_id"] != first["id"]


def test_db_prevents_double_vehicle_booking(seeded, scenario):
    """The exclusion constraint itself: two overlapping reservations for one vehicle cannot both exist."""
    inc = ingest(None, "warehouse_delay", scenario)["incident"]
    with db.tx() as conn:
        conn.execute("insert into vehicle_reservations(vehicle_id, incident_id, period) "
                     "values (5, %s, tstzrange(now(), now() + interval '3 hours'))", (inc["id"],))
    with pytest.raises(psycopg.errors.ExclusionViolation):
        with db.tx() as conn:
            conn.execute("insert into vehicle_reservations(vehicle_id, incident_id, period) "
                         "values (5, %s, tstzrange(now() + interval '1 hour', now() + interval '5 hours'))", (inc["id"],))


def test_approval_revalidates_when_vehicle_taken_meanwhile(seeded, scenario):
    """Vehicle gets reserved by someone else after the recommendation was made → approval refused, option stale."""
    inc = _ready(scenario, "breakdown")
    best = inc["recommendations"][0]
    plan = best["plan"]["reservation"]
    other = ingest(None, "warehouse_delay", scenario)["incident"]
    with db.tx() as conn:
        conn.execute("insert into vehicle_reservations(vehicle_id, incident_id, period) values (%s,%s,tstzrange(%s,%s))",
                     (best["replacement_vehicle_id"], other["id"], plan["start"], plan["end"]))
    with pytest.raises(AppError) as e:
        svc.approve(inc["id"], best["id"], "d")
    assert e.value.status == 409 and e.value.code in ("option_unavailable", "vehicle_double_booked")
    after = svc.get_incident(inc["id"])
    assert after["status"] == "awaiting_approval"
    assert next(r for r in after["recommendations"] if r["id"] == best["id"])["status"] == "stale"


def test_simultaneous_approvals_only_one_wins(seeded, scenario):
    inc = _ready(scenario, "breakdown")
    results, barrier = [], threading.Barrier(4)

    def go(n):
        barrier.wait()
        try:
            results.append(("ok", svc.approve(inc["id"], None, f"dispatcher.{n}")["decision"]))
        except AppError as e:
            results.append(("err", e.code))

    threads = [threading.Thread(target=go, args=(i,)) for i in range(4)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert [r[0] for r in results].count("ok") == 1
    assert all(code == "invalid_state" for kind, code in results if kind == "err")
    assert count("vehicle_reservations") == 1 and count("approval_decisions") == 1


def test_two_incidents_cannot_take_the_same_vehicle(seeded, scenario):
    """Breakdown approved onto vehicle X. A second incident then tries to modify its plan to use X at an
    overlapping time → refused, nothing written."""
    a = _ready(scenario, "breakdown")
    vid = a["recommendations"][0]["replacement_vehicle_id"]
    svc.approve(a["id"], None, "d1")
    b = _ready(scenario, "warehouse_delay")
    reassign = next(r for r in b["recommendations"] if r["action_type"] == "reassign_shipment" and r["feasible"])
    with pytest.raises(AppError) as e:
        svc.approve(b["id"], reassign["id"], "d2", replacement_vehicle_id=vid)
    assert e.value.status == 409
    assert count("vehicle_reservations", "vehicle_id=%s", (vid,)) == 1
    assert svc.get_incident(b["id"])["status"] == "awaiting_approval"
