"""Repeatable demo reset + seed. All companies, people, plates and phone numbers are FICTIONAL.

The demo clock is frozen at DEMO_NOW (today 09:00 UTC = 10:00 Warsaw) so every scenario produces the
same numbers no matter when it is run. Planned schedules are generated with the same travel-time
model the decision engine uses, so the baseline plan is internally consistent (no hidden lateness).
"""
from __future__ import annotations

import math
from datetime import datetime, timedelta, timezone

from .config import get_settings
from .db import jsonb, log_activity, run_migrations, tx
from .engine.geo import CITIES, travel_minutes

TABLES = ["activity_logs", "notifications", "vehicle_reservations", "approval_decisions",
          "recovery_recommendations", "incidents", "driver_messages", "delivery_appointments",
          "shipments", "vehicles", "drivers", "customers", "demo_state"]


def demo_now_value() -> datetime:
    today = datetime.now(timezone.utc).date()
    return datetime(today.year, today.month, today.day, 9, 0, tzinfo=timezone.utc)


CUSTOMERS = [
    # code, name, country, city, lang, contact, email, sla, penalty €/h
    ("C-POLMART", "Polmart Retail Sp. z o.o.", "PL", "Poznań", "pl", "Agnieszka Wróbel", "dispo@polmart.example", "critical", 180),
    ("C-BALTIC", "Baltic Foods S.A.", "PL", "Gdańsk", "pl", "Michał Lis", "logistyka@balticfoods.example", "standard", 60),
    ("C-SPREE", "Spree Handel GmbH", "DE", "Berlin", "de", "Jana Becker", "wareneingang@spree-handel.example", "priority", 120),
    ("C-SACHSEN", "Sachsen Autoteile GmbH", "DE", "Leipzig", "de", "Lukas Wagner", "jit@sachsen-autoteile.example", "critical", 250),
    ("C-VISTULA", "Vistula Pharma Distribution", "PL", "Warszawa", "en", "Olivia Grant", "inbound@vistulapharma.example", "critical", 200),
    ("C-SILESIA", "Silesia Steel Trading", "PL", "Katowice", "pl", "Paweł Mazur", "magazyn@silesiasteel.example", "standard", 50),
    ("C-HANSE", "Hanse Electronics GmbH", "DE", "Hamburg", "en", "Tom Fischer", "receiving@hanse-electronics.example", "priority", 100),
    ("C-MAZOVIA", "Mazovia Home Sp. z o.o.", "PL", "Warszawa", "pl", "Karolina Zając", "dostawy@mazoviahome.example", "standard", 40),
]

# code, name, phone, lang, status, driving_today, shift start/end (hours from DEMO_NOW)
DRIVERS = [
    ("D01", "Marek Nowak", "+48600100001", "pl", "on_duty", 20, -3, 13),
    ("D02", "Andriy Kovalenko", "+48600100002", "en", "on_duty", 150, -3, 10),
    ("D03", "James O'Connor", "+48600100003", "en", "on_duty", 90, -2, 9),
    ("D04", "Krzysztof Wójcik", "+48600100004", "pl", "on_duty", 200, -4, 8),
    ("D05", "Stefan Müller", "+48600100005", "de", "on_duty", 60, -1, 10),
    ("D06", "Tomasz Kamiński", "+48600100006", "pl", "on_duty", 240, -5, 7),
    ("D07", "Oleksandr Bondar", "+48600100007", "en", "on_duty", 100, -2, 10),
    ("D08", "Łukasz Zieliński", "+48600100008", "pl", "on_duty", 30, -1, 11),
    ("D09", "Piotr Szymański", "+48600100009", "pl", "on_duty", 60, -2, 10),
    ("D10", "Katarzyna Dąbrowska", "+48600100010", "pl", "on_duty", 0, -1, 13),
    ("D11", "Robert Kaczmarek", "+48600100011", "pl", "on_duty", 45, -2, 9),
    ("D12", "Grzegorz Lewandowski", "+48600100012", "pl", "resting", 520, -10, 0),
    ("D13", "Anna Kowalczyk", "+48600100013", "pl", "on_duty", 0, -1, 12),
    ("D14", "Jakub Wiśniewski", "+48600100014", "pl", "on_duty", 30, -1, 11),
    ("D15", "Dariusz Pawlak", "+48600100015", "pl", "off_duty", 0, 0, 0),
]

# registration, type, kg, pallets, depot, location name, (lat, lon), status, driver code, €/km
VEHICLES = [
    ("WX 1001A", "tractor_trailer", 24000, 33, "Warszawa", "Stryków DC – Polmart dock 7", CITIES["Stryków"], "unloading", "D01", 1.35),
    ("WX 2002B", "tractor_trailer", 24000, 33, "Warszawa", "A2 near Łódź (Emilia junction)", (51.862, 19.302), "on_route", "D02", 1.35),
    ("DW 3003C", "tractor_trailer", 24000, 33, "Wrocław", "Wrocław – Bielany logistics park", CITIES["Wrocław"], "unloading", "D03", 1.35),
    ("PO 4004D", "tractor_trailer", 24000, 33, "Poznań", "Poznań", CITIES["Poznań"], "on_route", "D04", 1.35),
    ("B-FD 5005", "tractor_trailer", 24000, 33, "Berlin", "Berlin", CITIES["Berlin"], "on_route", "D05", 1.40),
    ("SK 6006E", "tractor_trailer", 24000, 33, "Katowice", "Katowice", CITIES["Katowice"], "on_route", "D06", 1.30),
    ("GD 7007F", "tractor_trailer", 24000, 33, "Gdańsk", "Gdańsk port", CITIES["Gdańsk"], "on_route", "D07", 1.35),
    ("WI 8008G", "rigid_truck", 12000, 18, "Warszawa", "Warszawa", CITIES["Warszawa"], "on_route", "D08", 1.05),
    ("LD 9009K", "rigid_truck", 12000, 18, "Łódź", "Stryków hub yard", (51.905, 19.598), "available", "D09", 1.05),
    ("EL 1010T", "tractor_trailer", 24000, 33, "Łódź", "Łódź depot", CITIES["Łódź"], "available", "D10", 1.35),
    ("EL 1111V", "van", 1200, 6, "Łódź", "Łódź depot", (51.761, 19.460), "available", "D11", 0.70),
    ("EL 1212T", "tractor_trailer", 24000, 33, "Łódź", "Łódź depot", (51.758, 19.452), "available", "D12", 1.35),
    ("ESK 1313T", "tractor_trailer", 24000, 33, "Stryków", "Stryków hub yard", (51.903, 19.601), "available", "D13", 1.35),
    ("B-FD 1414", "tractor_trailer", 24000, 33, "Berlin", "Berlin-Schönefeld depot", (52.39, 13.52), "available", "D14", 1.40),
    ("WGM 1515R", "rigid_truck", 12000, 18, "Warszawa", "Warszawa workshop", CITIES["Warszawa"], "maintenance", "D15", 1.05),
]

# Routes. Each vehicle: (start position name, start coords, minutes until free, current shipment | None, legs)
# leg: (ref, customer, origin city, dest city, kg, pallets, cargo, gap_before_pickup, gap_before_delivery, window_after)
#   gap_* = planned idle buffer (minutes) inserted before the appointment; window_after = appointment buffer
ROUTES = {
    "WX 1001A": dict(
        current=("FD-24001", "C-POLMART", "Warszawa", "Stryków", 16000, 26, "Household goods (Polmart DC replenishment)",
                 "unloading"),
        free_in=30,
        legs=[("FD-24002", "C-POLMART", "Łódź", "Poznań", 9000, 14, "Garden furniture", 10, 10, 30),
              ("FD-24003", "C-SPREE", "Poznań", "Berlin", 14000, 22, "Packaged beverages", 15, 15, 45)],
    ),
    "WX 2002B": dict(
        current=("FD-24004", "C-SPREE", "Warszawa", "Berlin", 18000, 30, "Consumer electronics", "in_transit"),
        free_in=0,
        legs=[("FD-24005", "C-SACHSEN", "Berlin", "Leipzig", 11000, 16, "Automotive parts (JIT)", 20, 15, 45)],
        current_gap=15, current_window=60,
    ),
    "DW 3003C": dict(
        current=("FD-24006", "C-SILESIA", "Katowice", "Wrocław", 20000, 20, "Steel coils", "unloading"),
        free_in=45,
        legs=[("FD-24007", "C-SILESIA", "Wrocław", "Katowice", 15000, 18, "Steel profiles", 20, 20, 60)],
    ),
    "PO 4004D": dict(
        current=("FD-24008", "C-POLMART", "Szczecin", "Poznań", 12000, 24, "Retail mixed pallets", "in_transit"),
        free_in=0, current_gap=20, current_window=60,
        legs=[("FD-24009", "C-HANSE", "Poznań", "Hamburg", 8000, 16, "Electronics components", 30, 30, 60),
              ("FD-24010", "C-HANSE", "Hamburg", "Hannover", 6000, 10, "Returnable racks", 30, 30, 90)],
    ),
    "B-FD 5005": dict(
        current=("FD-24011", "C-SPREE", "Leipzig", "Berlin", 10000, 20, "Beverages", "in_transit"),
        free_in=0, current_gap=15, current_window=60,
        legs=[("FD-24012", "C-MAZOVIA", "Berlin", "Świecko", 9000, 18, "Furniture components", 30, 20, 60),
              ("FD-24013", "C-MAZOVIA", "Świecko", "Poznań", 9000, 18, "Furniture components (cross-dock)", 20, 30, 90)],
    ),
    "SK 6006E": dict(
        current=("FD-24014", "C-SILESIA", "Kraków", "Katowice", 22000, 22, "Steel sheets", "in_transit"),
        free_in=0, current_gap=10, current_window=45,
        legs=[("FD-24015", "C-SACHSEN", "Katowice", "Dresden", 13000, 20, "Cast parts", 30, 30, 60),
              ("FD-24016", "C-SACHSEN", "Dresden", "Leipzig", 7000, 12, "Cast parts (2nd drop)", 20, 20, 60)],
    ),
    "GD 7007F": dict(
        current=None, free_in=0,
        legs=[("FD-24017", "C-BALTIC", "Gdańsk", "Warszawa", 19000, 30, "Frozen fish (-18°C)", 20, 30, 60),
              ("FD-24018", "C-VISTULA", "Warszawa", "Łódź", 4000, 10, "Pharma (15–25°C)", 30, 20, 45)],
    ),
    "WI 8008G": dict(
        current=("FD-24019", "C-MAZOVIA", "Warszawa", "Warszawa", 3000, 8, "Home textiles (city delivery)", "in_transit"),
        free_in=0, current_gap=10, current_window=60,
        legs=[("FD-24020", "C-VISTULA", "Warszawa", "Piotrków Trybunalski", 5000, 12, "Pharma (15–25°C)", 30, 20, 60),
              ("FD-24021", "C-BALTIC", "Piotrków Trybunalski", "Łódź", 4000, 8, "Dry groceries", 20, 20, 60)],
    ),
    "EL 1010T": dict(  # available now, but has planned evening work → conflict for long recoveries
        current=None, free_in=0, start_delay=540,
        legs=[("FD-24022", "C-MAZOVIA", "Łódź", "Warszawa", 15000, 24, "Furniture (evening linehaul)", 0, 20, 60)],
    ),
    "B-FD 1414": dict(  # free today, early-morning linehaul tomorrow
        current=None, free_in=0, start_delay=1140,
        legs=[("FD-24023", "C-HANSE", "Berlin", "Hamburg", 12000, 20, "Electronics (early linehaul)", 0, 20, 60)],
    ),
    "LD 9009K": dict(
        current=None, free_in=0, start_delay=720,
        legs=[("FD-24024", "C-VISTULA", "Stryków", "Warszawa", 6000, 12, "Pharma (night trunk)", 0, 20, 60)],
    ),
}

# Shipments not yet assigned to a vehicle (planning pool) + already delivered today (history)
UNASSIGNED = [
    ("FD-24025", "C-BALTIC", "Gdańsk", "Szczecin", 17000, 26, "Canned goods", 480),
    ("FD-24026", "C-HANSE", "Hamburg", "Poznań", 9000, 15, "Electronics returns", 600),
    ("FD-24027", "C-SILESIA", "Katowice", "Kraków", 21000, 21, "Steel bars", 300),
]
DELIVERED = [
    ("FD-23998", "C-VISTULA", "Łódź", "Warszawa", 5000, 10, "Pharma (15–25°C)", "WI 8008G", -300),
    ("FD-23999", "C-BALTIC", "Gdańsk", "Gdańsk", 2000, 6, "Dry groceries (local)", "GD 7007F", -180),
    ("FD-24000", "C-SPREE", "Berlin", "Berlin", 4000, 8, "Beverages (local)", "B-FD 5005", -240),
]

SCENARIOS = {
    "warehouse_delay": {
        "title": "Scenario 1 — Warehouse delay (PL)",
        "phone": "+48600100001",
        "message": "Cześć, nadal czekam na rozładunek. Magazyn mówi, że potrwa to jeszcze około dwóch godzin.",
    },
    "breakdown": {
        "title": "Scenario 2 — Vehicle breakdown near Łódź (EN)",
        "phone": "+48600100002",
        "message": "My truck has broken down near Łódź. The mechanic estimates four hours before I can continue.",
    },
    "uncertain_delay": {
        "title": "Scenario 3 — Uncertain delay (EN)",
        "phone": "+48600100003",
        "message": "Still waiting at the warehouse. Nobody knows when unloading will finish.",
    },
}


def _round_up_15(d: datetime) -> datetime:
    m = math.ceil((d.minute + d.second / 60) / 15) * 15
    return d.replace(minute=0, second=0, microsecond=0) + timedelta(minutes=m)


def reset_and_seed() -> dict:
    s = get_settings()
    now = demo_now_value()
    run_migrations()
    with tx() as conn:
        conn.execute("truncate " + ", ".join(TABLES) + " restart identity cascade")
        conn.execute("insert into demo_state(id, demo_now) values (1, %s)", (now,))

        cust = {}
        for code, name, country, city, lang, contact, email, sla, pen in CUSTOMERS:
            cust[code] = conn.execute(
                "insert into customers(code,name,country,city,language,contact_name,contact_email,sla_tier,"
                "late_penalty_eur_per_hour) values (%s,%s,%s,%s,%s,%s,%s,%s,%s) returning id",
                (code, name, country, city, lang, contact, email, sla, pen)).fetchone()["id"]

        drv = {}
        for code, name, phone, lang, status, driving, s0, s1 in DRIVERS:
            drv[code] = conn.execute(
                "insert into drivers(code,full_name,phone,language,status,shift_start,shift_end,driving_minutes_today)"
                " values (%s,%s,%s,%s,%s,%s,%s,%s) returning id",
                (code, name, phone, lang, status,
                 now + timedelta(hours=s0) if s1 else None, now + timedelta(hours=s1) if s1 else None,
                 driving)).fetchone()["id"]
        # D02 drives in a two-person team (double crew) → longer daily driving allowance
        conn.execute("update drivers set max_driving_minutes = 1080 where code = 'D02'")

        veh = {}
        vpos = {}
        for reg, vtype, kg, pal, depot, locname, pos, status, dcode, cpk in VEHICLES:
            veh[reg] = conn.execute(
                "insert into vehicles(registration,vehicle_type,capacity_kg,capacity_pallets,home_depot,current_location,"
                "current_lat,current_lon,status,driver_id,cost_per_km_eur) values (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)"
                " returning id",
                (reg, vtype, kg, pal, depot, locname, pos[0], pos[1], status, drv[dcode], cpk)).fetchone()["id"]
            vpos[reg] = pos

        def add_shipment(ref, ccode, o, d, kg, pal, cargo, vehicle, seq, status):
            return conn.execute(
                "insert into shipments(reference,customer_id,vehicle_id,route_sequence,origin_name,origin_lat,origin_lon,"
                "destination_name,destination_lat,destination_lon,weight_kg,pallets,cargo_description,status)"
                " values (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) returning id",
                (ref, cust[ccode], veh.get(vehicle), seq, o, *CITIES[o], d, *CITIES[d], kg, pal, cargo, status),
            ).fetchone()["id"]

        def add_appt(sid, kind, loc, sched, window_after, status="scheduled", service=45):
            conn.execute(
                "insert into delivery_appointments(shipment_id,kind,location_name,window_start,window_end,scheduled_at,"
                "service_minutes,status) values (%s,%s,%s,%s,%s,%s,%s,%s)",
                (sid, kind, loc, sched - timedelta(minutes=30), sched + timedelta(minutes=window_after), sched,
                 service, status))

        count = 0
        for reg, r in ROUTES.items():
            seq = 0
            pos = vpos[reg]
            t = now + timedelta(minutes=r.get("free_in", 0) + r.get("start_delay", 0))
            cur = r.get("current")
            if cur:
                ref, cc, o, d, kg, pal, cargo, st = cur
                sid = add_shipment(ref, cc, o, d, kg, pal, cargo, reg, seq, st)
                count += 1
                add_appt(sid, "pickup", o, now - timedelta(hours=5), 60, status="completed")
                if st == "unloading":
                    add_appt(sid, "delivery", d, now - timedelta(minutes=45), 60, status="scheduled")
                else:  # in transit: delivery still ahead
                    arr = t + timedelta(minutes=travel_minutes(pos, CITIES[d], s.avg_speed_kmh, s.road_factor))
                    sched = _round_up_15(arr + timedelta(minutes=r.get("current_gap", 15)))
                    add_appt(sid, "delivery", d, sched, r.get("current_window", 60))
                    t = sched + timedelta(minutes=45)
                    pos = CITIES[d]
                seq += 1
            for ref, cc, o, d, kg, pal, cargo, gap_p, gap_d, win in r["legs"]:
                sid = add_shipment(ref, cc, o, d, kg, pal, cargo, reg, seq, "planned")
                count += 1
                seq += 1
                arr = t + timedelta(minutes=travel_minutes(pos, CITIES[o], s.avg_speed_kmh, s.road_factor))
                sched = _round_up_15(arr + timedelta(minutes=gap_p))
                add_appt(sid, "pickup", o, sched, win)
                t = sched + timedelta(minutes=45)
                arr = t + timedelta(minutes=travel_minutes(CITIES[o], CITIES[d], s.avg_speed_kmh, s.road_factor))
                sched = _round_up_15(arr + timedelta(minutes=gap_d))
                add_appt(sid, "delivery", d, sched, win)
                t = sched + timedelta(minutes=45)
                pos = CITIES[d]

        for ref, cc, o, d, kg, pal, cargo, start_in in UNASSIGNED:
            sid = add_shipment(ref, cc, o, d, kg, pal, cargo, None, None, "planned")
            count += 1
            p = _round_up_15(now + timedelta(minutes=start_in))
            add_appt(sid, "pickup", o, p, 60)
            arr = p + timedelta(minutes=45 + travel_minutes(CITIES[o], CITIES[d], s.avg_speed_kmh, s.road_factor))
            add_appt(sid, "delivery", d, _round_up_15(arr + timedelta(minutes=30)), 90)

        for ref, cc, o, d, kg, pal, cargo, reg, ago in DELIVERED:
            sid = add_shipment(ref, cc, o, d, kg, pal, cargo, reg, None, "delivered")
            count += 1
            add_appt(sid, "pickup", o, now + timedelta(minutes=ago - 120), 60, status="completed")
            add_appt(sid, "delivery", d, now + timedelta(minutes=ago), 60, status="completed")

        log_activity(conn, "system", None, "demo_reset",
                     {"demo_now": now.isoformat(), "shipments": count, "vehicles": len(VEHICLES)})
    return {"demo_now": now.isoformat(), "customers": len(CUSTOMERS), "drivers": len(DRIVERS),
            "vehicles": len(VEHICLES), "shipments": count}


if __name__ == "__main__":
    import json
    from .db import close_pool
    print(json.dumps(reset_and_seed(), indent=2))
    close_pool()
