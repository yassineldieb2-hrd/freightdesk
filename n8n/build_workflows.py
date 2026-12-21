"""Generates the FreightDesk n8n workflows (A–E) as importable JSON.

Files written to n8n/workflows/ contain PLACEHOLDERS only (no secrets):
    __FREIGHTDESK_API_BASE__   public URL of the FastAPI backend (e.g. a tunnel URL)
    __FREIGHTDESK_API_KEY__    the backend API key
    __N8N_WEBHOOK_BASE__       https://<instance>.app.n8n.cloud/webhook
    __SLACK_WEBHOOK_URL__      optional; empty = Slack delivery simulated
Each workflow starts with a "Config" node holding these values — edit them there after import,
or let the backend serve a filled-in copy once (GET /n8n/import/{name}?token=...).

Run:  python n8n/build_workflows.py
"""
from __future__ import annotations

import json
import uuid
from pathlib import Path

OUT = Path(__file__).parent / "workflows"
NS = uuid.UUID("6f1c2a52-6a39-4b8e-9d0e-0f2d7c1e9a11")


def nid(wf: str, name: str) -> str:
    return str(uuid.uuid5(NS, f"{wf}:{name}"))


CONFIG_JS = """// FreightDesk configuration — edit these values after import.
return [{ json: {
  base: '__FREIGHTDESK_API_BASE__',
  key: '__FREIGHTDESK_API_KEY__',
  n8n: '__N8N_WEBHOOK_BASE__',
  slack: '__SLACK_WEBHOOK_URL__',
  input: $input.first().json.body ?? $input.first().json
} }];"""

RETRY = {"retryOnFail": True, "maxTries": 3, "waitBetweenTries": 2000}


class WF:
    def __init__(self, key: str, name: str):
        self.key, self.name = key, name
        self.nodes: list[dict] = []
        self.conns: dict[str, dict] = {}
        self.x = 0

    def add(self, name: str, type_: str, version, params: dict, pos=None, **extra) -> str:
        self.x += 240
        self.nodes.append({"id": nid(self.key, name), "name": name, "type": type_, "typeVersion": version,
                           "position": pos or [self.x, 300], "parameters": params, **extra})
        return name

    def link(self, src: str, dst: str, out: int = 0):
        main = self.conns.setdefault(src, {"main": []})["main"]
        while len(main) <= out:
            main.append([])
        main[out].append({"node": dst, "type": "main", "index": 0})

    def webhook(self, path: str) -> str:
        n = self.add("Webhook", "n8n-nodes-base.webhook", 2,
                     {"httpMethod": "POST", "path": path, "responseMode": "responseNode", "options": {}},
                     webhookId=str(uuid.uuid5(NS, f"hook:{path}")))
        c = self.add("Config", "n8n-nodes-base.code", 2, {"jsCode": CONFIG_JS})
        self.link(n, c)
        return c

    def http(self, name: str, method: str, url_expr: str, body_expr: str | None = None, pos=None) -> str:
        p = {"method": method, "url": url_expr, "sendHeaders": True,
             "headerParameters": {"parameters": [{"name": "X-API-Key", "value": "={{ $('Config').first().json.key }}"}]},
             "options": {"timeout": 180000}}
        if body_expr:
            p.update({"sendBody": True, "specifyBody": "json", "jsonBody": body_expr})
        return self.add(name, "n8n-nodes-base.httpRequest", 4.2, p, pos=pos, onError="continueErrorOutput", **RETRY)

    def call_webhook(self, name: str, path: str, body_expr: str, pos=None) -> str:
        p = {"method": "POST", "url": f"={{{{ $('Config').first().json.n8n }}}}/{path}", "sendBody": True,
             "specifyBody": "json", "jsonBody": body_expr, "options": {"timeout": 180000}}
        return self.add(name, "n8n-nodes-base.httpRequest", 4.2, p, pos=pos, onError="continueErrorOutput", **RETRY)

    def code(self, name: str, js: str, pos=None) -> str:
        return self.add(name, "n8n-nodes-base.code", 2, {"jsCode": js}, pos=pos)

    def iff(self, name: str, bool_expr: str, pos=None) -> str:
        return self.add(name, "n8n-nodes-base.if", 2, {
            "conditions": {
                "options": {"caseSensitive": True, "leftValue": "", "typeValidation": "loose"},
                "conditions": [{"id": nid(self.key, name + ":c"), "leftValue": bool_expr, "rightValue": "",
                                "operator": {"type": "boolean", "operation": "true", "singleValue": True}}],
                "combinator": "and"},
            "options": {}}, pos=pos)

    def respond(self, name: str, body_expr: str, code: int | str = 200, pos=None) -> str:
        return self.add(name, "n8n-nodes-base.respondToWebhook", 1.1,
                        {"respondWith": "json", "responseBody": body_expr,
                         "options": {"responseCode": code}}, pos=pos)

    def error_respond(self, src: str, stage: str, pos=None, code: int = 422) -> str:
        """Error output of an HTTP node → structured JSON error for the caller (n8n keeps the failed execution log).
        Not 502/503/504: n8n Cloud's Cloudflare edge replaces those bodies with an HTML page."""
        n = self.respond(f"Error: {stage}",
                         "={{ JSON.stringify({ ok: false, stage: '" + stage + "', error: { status: $json.error?.status ?? null, message: $json.error?.message ?? String($json.error ?? 'unknown error') } }) }}",
                         code, pos=pos)
        self.link(src, n, out=1)
        return n

    def to_json(self) -> dict:
        return {"name": self.name, "nodes": self.nodes, "connections": self.conns,
                "settings": {"executionOrder": "v1", "saveDataErrorExecution": "all",
                             "saveDataSuccessExecution": "all", "saveManualExecutions": True},
                "pinData": {}, "meta": {"templateCredsSetupCompleted": True},
                "tags": []}


# ───────────────────────── A: intake ─────────────────────────

def workflow_a() -> WF:
    w = WF("A", "FreightDesk A – Incident intake")
    cfg = w.webhook("freightdesk-driver-message")
    norm = w.code("Normalize message", """// Validate + normalise the inbound driver message (Polish / English / German text).
const i = $('Config').first().json.input || {};
const text = (i.text || i.message || i.body || '').toString().trim();
const from = (i.from || i.sender_phone || i.phone || '').toString().replace(/\\s+/g, '');
if (!text) throw new Error('Driver message text is empty');
if (!from && !i.registration) throw new Error('Sender phone or vehicle registration is required');
// Idempotency key: channel message id, else a stable hash → duplicate webhooks create no duplicate incident
let ext = i.message_id || i.external_id;
if (!ext) { let h = 0; for (const c of from + '|' + text) { h = ((h << 5) - h + c.charCodeAt(0)) | 0; } ext = 'n8n:' + Math.abs(h); }
return [{ json: { text, sender_phone: from || null, vehicle_registration: i.registration || null,
                  external_id: String(ext), channel: i.channel || 'n8n-webhook' } }];""")
    w.link(cfg, norm)
    create = w.http("Create incident (AI extraction)", "POST", "={{ $('Config').first().json.base }}/incidents",
                    "={{ JSON.stringify($json) }}")
    w.link(norm, create)
    w.error_respond(create, "intake", pos=[w.x, 520])
    dup = w.iff("Duplicate?", "={{ $json.data.duplicate === true }}")
    w.link(create, dup)
    r_dup = w.respond("Respond: duplicate", "={{ JSON.stringify({ ok: true, status: 'duplicate_ignored', "
                      "incident_id: $json.data.incident?.id ?? null }) }}", pos=[w.x + 240, 160])
    w.link(dup, r_dup, 0)
    clar = w.iff("Needs clarification?", "={{ $json.data.incident.status === 'needs_clarification' }}",
                 pos=[w.x + 240, 420])
    w.link(dup, clar, 1)
    notify = w.call_webhook("Send clarification (Workflow E)", "freightdesk-notify",
                            "={{ JSON.stringify({ incident_id: $json.data.incident.id }) }}", pos=[w.x + 480, 300])
    w.link(clar, notify, 0)
    r_clar = w.respond("Respond: clarification requested",
                       "={{ JSON.stringify({ ok: true, status: 'needs_clarification', "
                       "incident_id: $('Create incident (AI extraction)').first().json.data.incident.id, "
                       "question: $('Create incident (AI extraction)').first().json.data.incident.clarification_question }) }}",
                       pos=[w.x + 720, 300])
    w.link(notify, r_clar, 0)
    w.link(notify, r_clar, 1)   # notification failure must not hide the clarification result
    impact = w.call_webhook("Run impact analysis (Workflow B)", "freightdesk-impact",
                            "={{ JSON.stringify({ incident_id: $json.data.incident.id }) }}", pos=[w.x + 480, 520])
    w.link(clar, impact, 1)
    w.error_respond(impact, "impact_chain", pos=[w.x + 720, 700])
    r_ok = w.respond("Respond: analysed", "={{ JSON.stringify($json) }}", pos=[w.x + 720, 520])
    w.link(impact, r_ok, 0)
    return w


# ───────────────────────── B: impact ─────────────────────────

def workflow_b() -> WF:
    w = WF("B", "FreightDesk B – Impact analysis")
    cfg = w.webhook("freightdesk-impact")
    v = w.code("Validate input", """const id = Number($('Config').first().json.input.incident_id);
if (!Number.isInteger(id) || id <= 0) throw new Error('incident_id must be a positive integer');
return [{ json: { incident_id: id } }];""")
    w.link(cfg, v)
    imp = w.http("Python engine: impact", "POST",
                 "={{ $('Config').first().json.base }}/incidents/{{ $json.incident_id }}/impact")
    w.link(v, imp)
    w.error_respond(imp, "impact", pos=[w.x, 520])
    thr = w.iff("Appointments threatened?", "={{ ($json.data.summary.stops_affected ?? 0) > 0 }}")
    w.link(imp, thr)
    rec = w.call_webhook("Recommend recovery (Workflow C)", "freightdesk-recommend",
                         "={{ JSON.stringify({ incident_id: $('Validate input').first().json.incident_id }) }}",
                         pos=[w.x + 240, 200])
    w.link(thr, rec, 0)
    w.error_respond(rec, "recommend_chain", pos=[w.x + 480, 60])
    r1 = w.respond("Respond: impact + recommendations",
                   "={{ JSON.stringify({ ok: true, incident_id: $('Validate input').first().json.incident_id, "
                   "impact: $('Python engine: impact').first().json.data.summary, recovery: $json }) }}",
                   pos=[w.x + 480, 200])
    w.link(rec, r1, 0)
    r2 = w.respond("Respond: buffers absorb delay",
                   "={{ JSON.stringify({ ok: true, incident_id: $('Validate input').first().json.incident_id, "
                   "impact: $json.data.summary, action: 'none_required' }) }}", pos=[w.x + 240, 420])
    w.link(thr, r2, 1)
    return w


# ───────────────────────── C: recommendations ─────────────────────────

def workflow_c() -> WF:
    w = WF("C", "FreightDesk C – Recovery recommendations")
    cfg = w.webhook("freightdesk-recommend")
    v = w.code("Validate input", """const id = Number($('Config').first().json.input.incident_id);
if (!Number.isInteger(id) || id <= 0) throw new Error('incident_id must be a positive integer');
return [{ json: { incident_id: id } }];""")
    w.link(cfg, v)
    rec = w.http("Python engine: rank options", "POST",
                 "={{ $('Config').first().json.base }}/incidents/{{ $json.incident_id }}/recommendations")
    w.link(v, rec)
    w.error_respond(rec, "recommendations", pos=[w.x, 520])
    summ = w.code("Summarise for dispatcher", """// Compact, human-readable list for the dispatcher (numbers come from the Python engine, not AI).
const recs = $json.data || [];
const options = recs.map(r => ({ id: r.id, rank: r.rank, feasible: r.feasible, title: r.title,
  estimated_cost_eur: r.estimated_cost_eur, late_minutes_after: r.late_minutes_after,
  explanation: r.explanation, customer_drafts: (r.customer_drafts || []).length,
  infeasible_reasons: r.infeasible_reasons }));
const best = options.find(o => o.feasible) || null;
return [{ json: { incident_id: $('Validate input').first().json.incident_id, best, options,
                  approve_with: best ? { recommendation_id: best.id } : null } }];""")
    w.link(rec, summ)
    notify = w.call_webhook("Alert dispatcher (Workflow E)", "freightdesk-notify",
                            "={{ JSON.stringify({ incident_id: $json.incident_id }) }}")
    w.link(summ, notify)
    r = w.respond("Respond: options", "={{ JSON.stringify({ ok: true, ...$('Summarise for dispatcher').first().json }) }}")
    w.link(notify, r, 0)
    w.link(notify, r, 1)
    return w


# ───────────────────────── D: approval ─────────────────────────

def workflow_d() -> WF:
    w = WF("D", "FreightDesk D – Human approval")
    cfg = w.webhook("freightdesk-approval")
    v = w.code("Validate decision", """// A human must make the decision: who decided is mandatory and recorded.
const i = $('Config').first().json.input || {};
const id = Number(i.incident_id);
if (!Number.isInteger(id) || id <= 0) throw new Error('incident_id must be a positive integer');
const action = String(i.action || '').toLowerCase();
if (!['approve', 'reject', 'modify'].includes(action)) throw new Error("action must be approve | reject | modify");
if (!i.decided_by) throw new Error('decided_by (dispatcher name) is required');
if (action === 'modify' && !i.replacement_vehicle_id) throw new Error('modify requires replacement_vehicle_id');
const body = { decided_by: String(i.decided_by), reason: i.reason ?? null };
if (i.recommendation_id) body.recommendation_id = Number(i.recommendation_id);
if (i.replacement_vehicle_id) body.replacement_vehicle_id = Number(i.replacement_vehicle_id);
if (i.expected_version) body.expected_version = Number(i.expected_version);
return [{ json: { incident_id: id, action, endpoint: action === 'reject' ? 'reject' : 'approve', body } }];""")
    w.link(cfg, v)
    call = w.http("Python engine: apply decision", "POST",
                  "={{ $('Config').first().json.base }}/incidents/{{ $json.incident_id }}/{{ $json.endpoint }}",
                  "={{ JSON.stringify($json.body) }}")
    # decisions must not be retried blindly on 409: fewer tries
    call_node = w.nodes[-1]
    call_node["maxTries"] = 2
    w.link(v, call)
    w.error_respond(call, "decision_rejected_or_conflict", pos=[w.x, 520], code=409)
    notify = w.call_webhook("Send notifications (Workflow E)", "freightdesk-notify",
                            "={{ JSON.stringify({ incident_id: $('Validate decision').first().json.incident_id }) }}")
    w.link(call, notify)
    r = w.respond("Respond: decision recorded",
                  "={{ JSON.stringify({ ok: true, decision: $('Python engine: apply decision').first().json.data.decision, "
                  "incident_status: $('Python engine: apply decision').first().json.data.incident.status, "
                  "notifications: $json.data ?? $json }) }}")
    w.link(notify, r, 0)
    w.link(notify, r, 1)
    return w


# ───────────────────────── E: notifications ─────────────────────────

def workflow_e() -> WF:
    w = WF("E", "FreightDesk E – Notifications")
    cfg = w.webhook("freightdesk-notify")
    disp = w.http("Deliver queued (simulated)", "POST",
                  "={{ $('Config').first().json.base }}/notifications/dispatch"
                  "{{ $('Config').first().json.input.incident_id ? '?incident_id=' + $('Config').first().json.input.incident_id : '' }}")
    w.link(cfg, disp)
    w.error_respond(disp, "dispatch", pos=[w.x, 520])
    hist = w.http("Notification history", "GET",
                  "={{ $('Config').first().json.base }}/notifications"
                  "{{ $('Config').first().json.input.incident_id ? '?incident_id=' + $('Config').first().json.input.incident_id : '' }}")
    w.link(disp, hist)
    w.error_respond(hist, "history", pos=[w.x, 520])
    slack_q = w.code("Build Slack messages", """const sentIds = new Set(($('Deliver queued (simulated)').first().json.data.sent) || []);
const all = $json.data || [];
const slack = all.filter(n => n.channel === 'slack' && sentIds.has(n.id));
const cfg = $('Config').first().json;
const live = !!cfg.slack && !cfg.slack.startsWith('__');
return [{ json: { live, slack_webhook: live ? cfg.slack : null, messages: slack.map(n => n.body),
  summary: { delivered: sentIds.size, by_channel: all.filter(n => sentIds.has(n.id))
    .reduce((a, n) => (a[n.channel] = (a[n.channel] || 0) + 1, a), {}) } } }];""")
    w.link(hist, slack_q)
    is_live = w.iff("Slack webhook configured?", "={{ $json.live && $json.messages.length > 0 }}")
    w.link(slack_q, is_live)
    post = w.add("Post to Slack", "n8n-nodes-base.httpRequest", 4.2,
                 {"method": "POST", "url": "={{ $json.slack_webhook }}", "sendBody": True, "specifyBody": "json",
                  "jsonBody": "={{ JSON.stringify({ text: $json.messages.join('\\n\\n') }) }}", "options": {}},
                 pos=[w.x + 240, 200], onError="continueRegularOutput", **RETRY)
    w.link(is_live, post, 0)
    r = w.respond("Respond: delivered", "={{ JSON.stringify({ ok: true, slack: $('Build Slack messages').first().json.live ? "
                  "'live' : 'simulated', ...$('Build Slack messages').first().json.summary }) }}", pos=[w.x + 480, 300])
    w.link(post, r)
    w.link(is_live, r, 1)
    return w


BUILDERS = {"A_incident_intake": workflow_a, "B_impact_analysis": workflow_b, "C_recovery_recommendations": workflow_c,
            "D_human_approval": workflow_d, "E_notifications": workflow_e}


def build() -> dict[str, dict]:
    return {k: f().to_json() for k, f in BUILDERS.items()}


if __name__ == "__main__":
    OUT.mkdir(exist_ok=True)
    for k, wf in build().items():
        (OUT / f"{k}.json").write_text(json.dumps(wf, indent=2, ensure_ascii=False), encoding="utf-8")
        print("wrote", OUT / f"{k}.json")
