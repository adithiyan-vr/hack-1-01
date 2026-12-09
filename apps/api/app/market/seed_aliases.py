"""Seed all 50 NIFTY 50 company aliases into Supabase `company_aliases` table."""
import sys
from pathlib import Path

API_DIR = Path(__file__).resolve().parents[2]
if str(API_DIR) not in sys.path:
    sys.path.insert(0, str(API_DIR))

from app.db.client import require_supabase_client
from app.market.nifty50 import NIFTY_50_COMPANIES


def seed_company_aliases() -> int:
    client = require_supabase_client()
    rows = [
        {
            "ticker": item["ticker"],
            "name": item["name"],
            "sector": item["sector"],
            "alias_code": item["alias_code"],
            "in_nifty50": True,
            "active": True,
        }
        for item in NIFTY_50_COMPANIES
    ]
    res = client.table("company_aliases").upsert(rows, on_conflict="ticker").execute()
    return len(res.data or rows)


if __name__ == "__main__":
    count = seed_company_aliases()
    print(f"Upserted {count} NIFTY 50 company aliases.")
