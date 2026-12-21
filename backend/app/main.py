"""FreightDesk API — AI dispatch copilot for operational disruptions.

All responses: {"ok": true, "data": ...} or {"ok": false, "error": {"code", "message", "details"}}.
Auth: header `X-API-Key` on every endpoint except /health and the docs.
"""
from __future__ import annotations

import hashlib
import hmac
import logging
from contextlib import asynccontextmanager
from typing import Any, Literal

import httpx

try:  # Use the OS trust store, so TLS-inspecting antivirus / corporate proxies don't break outbound calls.
    import truststore

    truststore.inject_into_ssl()
except ImportError:  # pragma: no cover
    pass
from fastapi import Depends, FastAPI, Header, Query, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from starlette.exceptions import HTTPException as StarletteHTTPException

from . import seed
from .ai import warmup
from .ai.extractor import active_provider
from .config import get_settings
from .db import all_, close_pool, demo_now, one, run_migrations, tx
from .errors import AppError, not_found
from .services import incidents as svc
from .services import notifications as notif

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
log = logging.getLogger("freightdesk.api")


@asynccontextmanager
async def lifespan(app: FastAPI):
    run_migrations()
    warmup.start()  # background: the API serves requests while the model loads
    yield
    close_pool()


tags = [
    {"name": "system", "description": "Health, dashboard, demo controls"},
    {"name": "fleet", "description": "Vehicles, drivers, customers, shipments (read-only)"},
    {"name": "incidents", "description": "Incident intake, impact analysis, recovery recommendations, human approval"},
    {"name": "notifications", "description": "Customer / driver / Slack messages (simulated delivery by default)"},
]
app = FastAPI(title="FreightDesk API", version="0.1.0", lifespan=lifespan, openapi_tags=tags,
              description=__doc__)
app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:5173", "http://localhost:3000"],
                   allow_methods=["*"], allow_headers=["*"])


def ok(data: Any, status: int = 200, **meta) -> JSONResponse:
    body = {"ok": True, "data": data}
    if meta:
        body["meta"] = meta
    return JSONResponse(jsonable_encoder(body), status_code=status)


def _err(status: int, code: str, message: str, details=None) -> JSONResponse:
    return JSONResponse(jsonable_encoder({"ok": False, "error": {"code": code, "message": message, "details": details}}),
                        status_code=status)


@app.exception_handler(AppError)
async def _app_error(_: Request, e: AppError):
    return _err(e.status, e.code, e.message, e.details)


@app.exception_handler(RequestValidationError)
async def _validation_error(_: Request, e: RequestValidationError):
    return _err(422, "validation_error", "request body or parameters are invalid",
                [{"loc": list(x["loc"]), "msg": x["msg"]} for x in e.errors()])


@app.exception_handler(StarletteHTTPException)
async def _http_error(_: Request, e: StarletteHTTPException):
    return _err(e.status_code, "http_error", str(e.detail))


@app.exception_handler(Exception)
async def _unhandled(_: Request, e: Exception):
    log.exception("unhandled error")
    return _err(500, "internal_error", "unexpected server error — see server logs")


def require_key(x_api_key: str | None = Header(default=None, description="API key from .env (API_KEY)")):
    if not x_api_key or not hmac.compare_digest(x_api_key, get_settings().api_key):
        raise AppError(401, "unauthorized", "missing or invalid X-API-Key header")


Auth = Depends(require_key)


# ───────────────────────── request models ─────────────────────────

class DriverMessageIn(BaseModel):
    text: str = Field(min_length=1, max_length=4000, examples=["My truck has broken down near Łódź. The mechanic estimates four hours before I can continue."])
    sender_phone: str | None = Field(default=None, examples=["+48600100002"])
    vehicle_registration: str | None = None
    external_id: str | None = Field(default=None, max_length=200,
                                    description="Idempotency key from the channel. Same key twice → same incident.")
    channel: str = "api"
    analyse: bool = Field(default=False, description="Also run impact analysis + recommendations immediately")


class ApproveIn(BaseModel):
    decided_by: str = Field(min_length=1, max_length=120, examples=["dispatcher.anna"])
    recommendation_id: int | None = Field(default=None, description="Omit to approve the top-ranked feasible option")
    replacement_vehicle_id: int | None = Field(default=None, description="Modify: use a different replacement vehicle")
    reason: str | None = Field(default=None, max_length=1000)
    expected_version: int | None = Field(default=None, description="Optimistic-lock check against incident.version")


class RejectIn(BaseModel):
    decided_by: str = Field(min_length=1, max_length=120)
    reason: str | None = Field(default=None, max_length=1000)
    recommendation_id: int | None = Field(default=None, description="Reject only one option (others stay open)")


class SimulateIn(BaseModel):
    scenario: Literal["warehouse_delay", "breakdown", "uncertain_delay"]
    via: Literal["api", "n8n"] = Field(default="api", description="api = run in-process; n8n = send to the n8n webhook")
    reset_first: bool = Field(default=False, description="Reset demo data before running")
    analyse: bool = True


# ───────────────────────── system ─────────────────────────

@app.get("/health", tags=["system"])
def health():
    try:
        with tx() as conn:
            conn.execute("select 1")
        db = "ok"
    except Exception as e:  # noqa: BLE001
        db = f"error: {e.__class__.__name__}"
    return ok({"status": "ok" if db == "ok" else "degraded", "database": db, "ai_provider": active_provider(),
               "ai_warmup": warmup.status(), "notifications_mode": get_settings().notifications_mode, "version": app.version})


@app.get("/dashboard", tags=["system"], dependencies=[Auth])
def dashboard():
    with tx() as conn:
        now = demo_now(conn)
        inc = {r["status"]: r["n"] for r in all_(conn, "select status, count(*) n from incidents group by status")}
        veh = {r["status"]: r["n"] for r in all_(conn, "select status, count(*) n from vehicles group by status")}
        ships = {r["status"]: r["n"] for r in all_(conn, "select status, count(*) n from shipments group by status")}
        appts_risk = one(conn, "select count(*) n from delivery_appointments where status='at_risk'")["n"]
        pending = all_(conn, """select i.id, i.incident_type, i.status, i.delay_minutes, i.urgency, i.summary, v.registration,
            (i.impact->'summary'->>'estimated_penalties_eur')::numeric as est_penalties_eur, i.created_at
            from incidents i join vehicles v on v.id=i.vehicle_id
            where i.status in ('needs_clarification','open','analysed','awaiting_approval') order by i.created_at desc limit 20""")
        queued = one(conn, "select count(*) n from notifications where status='queued'")["n"]
        recent = all_(conn, "select * from activity_logs order by id desc limit 10")
    return ok({"demo_now": now, "incidents_by_status": inc, "vehicles_by_status": veh, "shipments_by_status": ships,
               "appointments_at_risk": appts_risk, "open_incidents": pending, "notifications_queued": queued,
               "recent_activity": recent, "ai_provider": active_provider()})


@app.get("/activity", tags=["system"], dependencies=[Auth])
def activity(limit: int = Query(50, ge=1, le=500), entity_type: str | None = None, entity_id: int | None = None):
    q, p = "select * from activity_logs where true", []
    if entity_type:
        q += " and entity_type=%s"; p.append(entity_type)
    if entity_id is not None:
        q += " and entity_id=%s"; p.append(entity_id)
    with tx() as conn:
        return ok(all_(conn, q + " order by id desc limit %s", p + [limit]))


@app.post("/demo/reset", tags=["system"], dependencies=[Auth])
def demo_reset():
    return ok(seed.reset_and_seed())


@app.get("/simulate/scenarios", tags=["system"], dependencies=[Auth])
def scenarios():
    return ok([{"id": k, **v} for k, v in seed.SCENARIOS.items()])


@app.post("/simulate", tags=["system"], dependencies=[Auth])
def simulate(body: SimulateIn):
    if body.reset_first:
        seed.reset_and_seed()
    sc = seed.SCENARIOS[body.scenario]
    ext = f"sim:{body.scenario}:" + hashlib.sha1(f"{sc['message']}{svc_now()}".encode()).hexdigest()[:12]
    if body.via == "n8n":
        s = get_settings()
        if not s.n8n_webhook_base:
            raise AppError(503, "n8n_not_configured", "N8N_WEBHOOK_BASE is not set")
        try:
            r = httpx.post(f"{s.n8n_webhook_base.rstrip('/')}/freightdesk-driver-message",
                           json={"message_id": ext, "from": sc["phone"], "text": sc["message"]}, timeout=180)
        except httpx.HTTPError as e:
            raise AppError(502, "n8n_unreachable", f"Could not reach n8n: {type(e).__name__}") from e
        try:
            payload = r.json()
        except ValueError:
            payload = {"raw": r.text[:500]}
        if r.status_code >= 400:
            raise AppError(502, "n8n_error", f"n8n returned {r.status_code}", payload)
        return ok({"scenario": body.scenario, "via": "n8n", "n8n_response": payload})
    res = svc.ingest_message(ext, sc["message"], phone=sc["phone"], channel="simulation")
    inc = res["incident"]
    if body.analyse and inc and inc["status"] == "open":
        svc.analyse(inc["id"], actor="simulation")
        inc = svc.get_incident(inc["id"])
    return ok({"scenario": body.scenario, "via": "api", "duplicate": res["duplicate"], "incident": inc})


_sim_counter = {"n": 0}


def svc_now() -> int:
    _sim_counter["n"] += 1
    return _sim_counter["n"]


# ───────────────────────── fleet (read) ─────────────────────────

@app.get("/vehicles", tags=["fleet"], dependencies=[Auth])
def vehicles(status: str | None = None):
    q = """select v.*, d.full_name as driver_name, d.status as driver_status from vehicles v
           left join drivers d on d.id=v.driver_id where (%s::text is null or v.status=%s) order by v.id"""
    with tx() as conn:
        return ok(all_(conn, q, (status, status)))


@app.get("/drivers", tags=["fleet"], dependencies=[Auth])
def drivers():
    with tx() as conn:
        return ok(all_(conn, """select d.*, v.registration, d.max_driving_minutes - d.driving_minutes_today as
            remaining_driving_minutes from drivers d left join vehicles v on v.driver_id=d.id order by d.id"""))


@app.get("/customers", tags=["fleet"], dependencies=[Auth])
def customers():
    with tx() as conn:
        return ok(all_(conn, "select * from customers order by id"))


@app.get("/shipments", tags=["fleet"], dependencies=[Auth])
def shipments(status: str | None = None, vehicle_id: int | None = None, customer_id: int | None = None):
    q = """select s.*, c.name as customer_name, v.registration,
             (select json_agg(a order by a.scheduled_at) from delivery_appointments a where a.shipment_id=s.id) as appointments
           from shipments s join customers c on c.id=s.customer_id left join vehicles v on v.id=s.vehicle_id where true"""
    p: list = []
    if status:
        q += " and s.status=%s"; p.append(status)
    if vehicle_id is not None:
        q += " and s.vehicle_id=%s"; p.append(vehicle_id)
    if customer_id is not None:
        q += " and s.customer_id=%s"; p.append(customer_id)
    with tx() as conn:
        return ok(all_(conn, q + " order by s.vehicle_id nulls last, s.route_sequence, s.id", p))


# ───────────────────────── incidents ─────────────────────────

@app.get("/incidents", tags=["incidents"], dependencies=[Auth])
def list_incidents(status: str | None = None, limit: int = Query(50, ge=1, le=200)):
    q = """select i.id, i.incident_type, i.status, i.delay_minutes, i.delay_certainty, i.urgency, i.location_text,
                  i.summary, i.extraction_source, i.created_at, i.version, v.registration, d.full_name as driver_name,
                  i.impact->'summary' as impact_summary
           from incidents i left join vehicles v on v.id=i.vehicle_id left join drivers d on d.id=i.driver_id
           where (%s::text is null or i.status=%s) order by i.id desc limit %s"""
    with tx() as conn:
        return ok(all_(conn, q, (status, status, limit)))


@app.get("/incidents/{incident_id}", tags=["incidents"], dependencies=[Auth])
def get_incident(incident_id: int):
    return ok(svc.get_incident(incident_id))


@app.post("/incidents", tags=["incidents"], dependencies=[Auth], status_code=201)
def create_incident(body: DriverMessageIn):
    """Driver message intake (Workflow A). Idempotent on `external_id`."""
    ext = body.external_id or "api:" + hashlib.sha256(
        f"{body.sender_phone}|{body.vehicle_registration}|{body.text}".encode()).hexdigest()[:24]
    res = svc.ingest_message(ext, body.text, phone=body.sender_phone, registration=body.vehicle_registration,
                             channel=body.channel)
    inc = res["incident"]
    if body.analyse and inc and inc["status"] == "open":
        svc.analyse(inc["id"])
        inc = svc.get_incident(inc["id"])
    return ok({"duplicate": res["duplicate"], "clarified": res.get("clarified", False), "incident": inc},
              status=200 if res["duplicate"] else 201)


@app.post("/incidents/{incident_id}/impact", tags=["incidents"], dependencies=[Auth])
def incident_impact(incident_id: int):
    """Impact analysis only (Workflow B)."""
    return ok(svc.analyse_impact(incident_id))


@app.post("/incidents/{incident_id}/recommendations", tags=["incidents"], dependencies=[Auth])
def incident_recommendations(incident_id: int):
    """Recovery options only (Workflow C). Requires a completed impact analysis."""
    return ok(svc.recommend(incident_id))


@app.post("/incidents/{incident_id}/analyse", tags=["incidents"], dependencies=[Auth])
def incident_analyse(incident_id: int):
    """Impact analysis + ranked recovery recommendations (Workflows B + C)."""
    return ok(svc.analyse(incident_id))


@app.post("/incidents/{incident_id}/approve", tags=["incidents"], dependencies=[Auth])
def incident_approve(incident_id: int, body: ApproveIn):
    """Human approval (Workflow D). Re-validates availability, prevents double vehicle assignment."""
    return ok(svc.approve(incident_id, body.recommendation_id, body.decided_by, body.reason,
                          body.replacement_vehicle_id, body.expected_version))


@app.post("/incidents/{incident_id}/reject", tags=["incidents"], dependencies=[Auth])
def incident_reject(incident_id: int, body: RejectIn):
    return ok(svc.reject(incident_id, body.decided_by, body.reason, body.recommendation_id))


# ───────────────────────── notifications ─────────────────────────

@app.get("/notifications", tags=["notifications"], dependencies=[Auth])
def notifications(incident_id: int | None = None, status: str | None = None, limit: int = Query(100, ge=1, le=500)):
    return ok(notif.list_notifications(incident_id, status, limit))


@app.post("/notifications/dispatch", tags=["notifications"], dependencies=[Auth])
def notifications_dispatch(incident_id: int | None = None):
    """Deliver queued notifications (Workflow E). Simulated unless NOTIFICATIONS_MODE=live."""
    return ok(notif.dispatch_queued(incident_id))


# ───────────────────────── n8n import helper ─────────────────────────
