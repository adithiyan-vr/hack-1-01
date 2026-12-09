import logging
from typing import List

from fastapi import APIRouter, Query

from app.db.client import get_supabase_client
from app.market.nifty50 import search_nifty50_local
from app.schemas import CompanySearchItem

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/companies", tags=["companies"])


@router.get("/search", response_model=List[CompanySearchItem])
def search_companies(
    q: str = Query(default="", max_length=80),
    limit: int = Query(default=12, ge=1, le=50),
) -> List[CompanySearchItem]:
    """Search NIFTY 50 companies by name, ticker, sector, or alias code (e.g. 'A03' -> HDFC Bank)."""
    query = q.strip()
    local_results = search_nifty50_local(query, limit=limit)
    if local_results:
        return local_results

    # Optional Supabase fallback for any extra rows not in static NIFTY 50 list
    client = get_supabase_client()
    if client is not None and query:
        try:
            pattern = f"%{query}%"
            res = (
                client.table("company_aliases")
                .select("ticker,name,sector,alias_code,in_nifty50")
                .or_(
                    f"ticker.ilike.{pattern},name.ilike.{pattern},alias_code.ilike.{pattern},sector.ilike.{pattern}"
                )
                .limit(limit)
                .execute()
            )
            if res.data:
                return [CompanySearchItem(**row) for row in res.data]
        except Exception as exc:
            logger.debug("Supabase company_aliases search fallback failed: %s", exc)

    return []
