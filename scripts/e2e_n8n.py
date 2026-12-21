"""End-to-end test through the LIVE n8n workflows (A→B→C→E, D→E) against the running backend.

    python scripts/e2e_n8n.py            # needs: API on :8800, tunnel URL in the n8n Config nodes

Exit code 0 = all checks passed. Writes a JSON report to .tools/e2e_n8n_report.json.
"""
import json
import sys
import time
from pathlib import Path

import httpx

try:  # use the OS certificate store (works behind TLS-inspecting antivirus)
    import truststore
    truststore.inject_into_ssl()
except ImportError:
    pass

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from app.config import get_settings  # noqa: E402
from app.seed import SCENARIOS  # noqa: E402

s = get_settings()
API = "http://127.0.0.1:8800"
H = {"X-API-Key": s.api_key}
N8N = s.n8n_webhook_base.rstrip("/")
results, failures = [], []


def check(name, cond, detail=None):
    results.append({"check": name, "ok": bool(cond), "detail": detail})
    print(("PASS " if cond else "FAIL ") + name)
    if not cond:
        failures.append(name)


def hook(path, body):
    t = time.time()
    r = httpx.post(f"{N8N}/{path}", json=body, timeout=300)
    try:
        data = r.json()
    except ValueError:
        data = {"raw": r.text[:300]}
    return r.status_code, data, round(time.time() - t, 1)


httpx.post(f"{API}/demo/reset", headers=H, timeout=60).raise_for_status()
run = str(int(time.time()))

# Scenario 1 — Polish warehouse delay
code, d, secs = hook("freightdesk-driver-message", {"message_id": f"e2e-{run}-1", "from": SCENARIOS["warehouse_delay"]["phone"],
                                                    "text": SCENARIOS["warehouse_delay"]["message"]})
inc1 = d.get("incident_id")
check("S1 intake→impact→recommend via n8n", code == 200 and d.get("ok") and d.get("recovery", {}).get("best"), {"secs": secs})
check("S1 impact: 2 missed appointments", d.get("impact", {}).get("appointments_missed") == 2, d.get("impact"))
inc = httpx.get(f"{API}/incidents/{inc1}", headers=H).json()["data"]
check("S1 extracted 120 min (PL)", inc["delay_minutes"] == 120 and inc["language"] == "pl",
      {"source": inc["extraction_source"], "delay": inc["delay_minutes"]})

# Duplicate webhook
code, d, _ = hook("freightdesk-driver-message", {"message_id": f"e2e-{run}-1", "from": SCENARIOS["warehouse_delay"]["phone"],
                                                 "text": SCENARIOS["warehouse_delay"]["message"]})
check("duplicate webhook ignored", d.get("status") == "duplicate_ignored" and d.get("incident_id") == inc1, d)

# Approval through Workflow D
code, d, _ = hook("freightdesk-approval", {"incident_id": inc1, "action": "approve", "decided_by": "e2e.dispatcher"})
check("D approve → notifications sent (simulated)", code == 200 and d.get("decision") == "approved"
      and d.get("notifications", {}).get("slack") == "simulated", d)
code, d, _ = hook("freightdesk-approval", {"incident_id": inc1, "action": "approve", "decided_by": "e2e.dispatcher"})
check("D second approval → 409 conflict JSON", code == 409 and d.get("ok") is False, {"code": code, "error": d.get("error")})
code, d, _ = hook("freightdesk-approval", {"incident_id": inc1, "action": "explode", "decided_by": "x"})
check("D invalid action rejected", code >= 400, {"code": code})

# Scenario 2 — English breakdown
code, d, secs = hook("freightdesk-driver-message", {"message_id": f"e2e-{run}-2", "from": SCENARIOS["breakdown"]["phone"],
                                                    "text": SCENARIOS["breakdown"]["message"]})
check("S2 breakdown → replacement recommended", code == 200 and "B-FD 1414" in (d.get("recovery", {}).get("best") or {}).get("title", ""),
      {"best": (d.get("recovery", {}).get("best") or {}).get("title"), "secs": secs})
inc2 = d.get("incident_id")
inc = httpx.get(f"{API}/incidents/{inc2}", headers=H).json()["data"]
check("S2 extracted 240 min, English, Łódź", inc["delay_minutes"] == 240 and inc["language"] == "en"
      and inc["location_text"] == "Łódź", {"source": inc["extraction_source"]})
code, d, _ = hook("freightdesk-approval", {"incident_id": inc2, "action": "reject", "decided_by": "e2e.dispatcher",
                                           "reason": "customer prefers to wait"})
check("D reject recorded", code == 200 and d.get("decision") == "rejected", d)

# Scenario 3 — uncertain delay, then the driver answers
code, d, _ = hook("freightdesk-driver-message", {"message_id": f"e2e-{run}-3", "from": SCENARIOS["uncertain_delay"]["phone"],
                                                 "text": SCENARIOS["uncertain_delay"]["message"]})
inc3 = d.get("incident_id")
check("S3 asks for clarification, no invented delay", d.get("status") == "needs_clarification", d)
inc = httpx.get(f"{API}/incidents/{inc3}", headers=H).json()["data"]
check("S3 delay_minutes is null", inc["delay_minutes"] is None and inc["delay_certainty"] == "unknown")
code, d, _ = hook("freightdesk-driver-message", {"message_id": f"e2e-{run}-4", "from": SCENARIOS["uncertain_delay"]["phone"],
                                                 "text": "Update: they now say about three hours."})
check("S3 follow-up updates same incident and analyses it", d.get("incident_id") == inc3 and d.get("ok"), d)

notes = httpx.get(f"{API}/notifications", headers=H).json()["data"]
check("all delivered notifications are simulated", all(n["delivery_mode"] == "simulated" for n in notes),
      {"count": len(notes)})

(ROOT / ".tools").mkdir(exist_ok=True)
(ROOT / ".tools" / "e2e_n8n_report.json").write_text(json.dumps(results, indent=2, ensure_ascii=False, default=str), encoding="utf-8")
print(f"\n{len(results) - len(failures)}/{len(results)} checks passed")
sys.exit(1 if failures else 0)
