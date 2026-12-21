"""Write ready-to-import n8n workflow files with your values filled in (output is gitignored).

    python scripts/fill_n8n.py --api-base https://<your-tunnel>.trycloudflare.com

Reads API_KEY, N8N_WEBHOOK_BASE and SLACK_WEBHOOK_URL from .env. Output: .tools/filled/*.json
Import each file in n8n (workflow menu → Import JSON) and publish it.
"""
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "n8n"))
sys.path.insert(0, str(ROOT / "backend"))

import build_workflows  # noqa: E402
from app.config import get_settings  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("--api-base", required=True, help="public URL of the FastAPI backend")
args = ap.parse_args()
s = get_settings()
out = ROOT / ".tools" / "filled"
out.mkdir(parents=True, exist_ok=True)
for name, wf in build_workflows.build().items():
    raw = json.dumps(wf, ensure_ascii=False)
    raw = (raw.replace("__FREIGHTDESK_API_BASE__", args.api_base.rstrip("/"))
              .replace("__FREIGHTDESK_API_KEY__", s.api_key)
              .replace("__N8N_WEBHOOK_BASE__", s.n8n_webhook_base)
              .replace("__SLACK_WEBHOOK_URL__", s.slack_webhook_url or "__SLACK_WEBHOOK_URL__"))
    (out / f"{name}.json").write_text(raw, encoding="utf-8")
    print("wrote", out / f"{name}.json")
