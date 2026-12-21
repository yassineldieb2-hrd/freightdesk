"""Notification delivery (Workflow E). SIMULATED by default: nothing leaves the machine unless
NOTIFICATIONS_MODE=live AND a Slack webhook is configured (Slack only — email/SMS are never sent live)."""
from __future__ import annotations

import httpx

from ..config import get_settings
from ..db import all_, log_activity, one, tx
from ..errors import not_found

MAX_ATTEMPTS = 3


def list_notifications(incident_id: int | None = None, status: str | None = None, limit: int = 100) -> list[dict]:
    q = "select * from notifications where true"
    p: list = []
    if incident_id is not None:
        q += " and incident_id=%s"
        p.append(incident_id)
    if status:
        q += " and status=%s"
        p.append(status)
    q += " order by id desc limit %s"
    p.append(limit)
    with tx() as conn:
        return all_(conn, q, p)


def dispatch_queued(incident_id: int | None = None) -> dict:
    """Deliver every queued notification exactly once (row lock + status transition = idempotent)."""
    s = get_settings()
    sent, failed = [], []
    with tx() as conn:
        q = "select * from notifications where status='queued'"
        p: list = []
        if incident_id is not None:
            q += " and incident_id=%s"
            p.append(incident_id)
        rows = all_(conn, q + " order by id for update skip locked", p)
        for n in rows:
            live = (s.notifications_mode == "live" and n["channel"] == "slack" and s.slack_webhook_url)
            try:
                if live:
                    r = httpx.post(s.slack_webhook_url, json={"text": n["body"]}, timeout=10)
                    r.raise_for_status()
                status, mode = ("sent", "live") if live else ("sent_simulated", "simulated")
                conn.execute("update notifications set status=%s, delivery_mode=%s, attempts=attempts+1, sent_at=now(),"
                             " last_error=null where id=%s", (status, mode, n["id"]))
                sent.append(n["id"])
            except Exception as e:  # keep queued for retry until MAX_ATTEMPTS
                new_status = "failed" if n["attempts"] + 1 >= MAX_ATTEMPTS else "queued"
                conn.execute("update notifications set status=%s, attempts=attempts+1, last_error=%s where id=%s",
                             (new_status, str(e)[:300], n["id"]))
                failed.append(n["id"])
        if rows:
            log_activity(conn, "notification", None, "dispatch_run",
                         {"sent": sent, "failed": failed, "mode": s.notifications_mode})
    return {"sent": sent, "failed": failed, "mode": s.notifications_mode}


def get_notification(nid: int) -> dict:
    with tx() as conn:
        n = one(conn, "select * from notifications where id=%s", (nid,))
    if not n:
        raise not_found("notification", nid)
    return n
