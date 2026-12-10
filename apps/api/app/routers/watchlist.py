import logging
import threading
from datetime import datetime, timezone
from typing import Dict, List

from fastapi import APIRouter, Depends

from app.auth.jwt import AuthenticatedUser
from app.db.client import get_supabase_client
from app.market.nifty50 import get_company_meta, normalize_ticker
from app.ops.rate_limit import rate_limit_user
from app.schemas import WatchlistAddRequest, WatchlistItem

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/watchlist", tags=["watchlist"])

_LOCK = threading.RLock()
_IN_MEMORY_WATCHLIST: Dict[str, List[WatchlistItem]] = {}


@router.get("", response_model=List[WatchlistItem])
def list_watchlist(user: AuthenticatedUser = Depends(rate_limit_user)) -> List[WatchlistItem]:
    client = get_supabase_client()
    if client is not None:
        try:
            res = (
                client.table("watchlist")
                .select("ticker,added_at")
                .eq("user_id", user.id)
                .order("added_at", desc=True)
                .execute()
            )
            items: List[WatchlistItem] = []
            for row in res.data or []:
                meta = get_company_meta(row["ticker"])
                items.append(
                    WatchlistItem(
                        ticker=row["ticker"],
                        name=meta["name"] if meta else row["ticker"],
                        sector=meta["sector"] if meta else "Equity",
                        added_at=str(row["added_at"]),
                    )
                )
            return items
        except Exception as exc:
            logger.debug("Supabase watchlist read skipped: %s", exc)

    with _LOCK:
        return list(_IN_MEMORY_WATCHLIST.get(user.id, []))


@router.post("", response_model=WatchlistItem)
def add_watchlist(
    body: WatchlistAddRequest,
    user: AuthenticatedUser = Depends(rate_limit_user),
) -> WatchlistItem:
    norm = normalize_ticker(body.ticker)
    meta = get_company_meta(norm)
    now_iso = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    item = WatchlistItem(
        ticker=norm,
        name=meta["name"] if meta else norm,
        sector=meta["sector"] if meta else "Equity",
        added_at=now_iso,
    )

    client = get_supabase_client()
    if client is not None:
        try:
            client.table("watchlist").upsert(
                {"user_id": user.id, "ticker": norm, "added_at": now_iso}
            ).execute()
        except Exception as exc:
            logger.debug("Supabase watchlist upsert skipped: %s", exc)

    with _LOCK:
        cur = [w for w in _IN_MEMORY_WATCHLIST.get(user.id, []) if w.ticker != norm]
        cur.insert(0, item)
        _IN_MEMORY_WATCHLIST[user.id] = cur

    return item


@router.delete("/{ticker}", status_code=204)
def remove_watchlist(
    ticker: str,
    user: AuthenticatedUser = Depends(rate_limit_user),
) -> None:
    norm = normalize_ticker(ticker)
    client = get_supabase_client()
    if client is not None:
        try:
            client.table("watchlist").delete().eq("user_id", user.id).eq("ticker", norm).execute()
        except Exception as exc:
            logger.debug("Supabase watchlist delete skipped: %s", exc)

    with _LOCK:
        cur = [w for w in _IN_MEMORY_WATCHLIST.get(user.id, []) if w.ticker != norm]
        _IN_MEMORY_WATCHLIST[user.id] = cur
