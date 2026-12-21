"""Create the freightdesk and freightdesk_test databases (if missing), apply migrations and seed demo data.

    python scripts/create_dbs.py
"""
import sys
from pathlib import Path
from urllib.parse import urlparse

import psycopg

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from app.config import get_settings  # noqa: E402

url = get_settings().database_url
base = urlparse(url)
admin = base._replace(path="/postgres").geturl()
name = base.path.lstrip("/")
with psycopg.connect(admin, autocommit=True) as conn:
    for db in (name, f"{name}_test"):
        if not conn.execute("select 1 from pg_database where datname=%s", (db,)).fetchone():
            conn.execute(f'create database "{db}"')
            print("created", db)

from app import db as appdb  # noqa: E402
from app.seed import reset_and_seed  # noqa: E402

print("seeded", reset_and_seed())
appdb.close_pool()
