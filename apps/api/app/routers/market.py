from fastapi import APIRouter, Query

from app.market.adapters import get_history, get_indices, get_movers, get_quote, load_snapshot
from app.market.news_client import get_market_news
from app.market.status import compute_market_status
from app.schemas import (
    HistoryResponse,
    MarketIndicesResponse,
    MarketMoversResponse,
    MarketNewsResponse,
    MarketStatusResponse,
    QuoteResponse,
)

router = APIRouter(prefix="/api/v1/market", tags=["market"])


@router.get("/status", response_model=MarketStatusResponse)
def market_status() -> MarketStatusResponse:
    """Return NSE market open/closed status in IST."""
    return compute_market_status()


@router.get("/indices", response_model=MarketIndicesResponse)
def market_indices(refresh: bool = Query(default=False)) -> MarketIndicesResponse:
    """Return NIFTY 50 and SENSEX values + 1-month series."""
    return get_indices(refresh=refresh)


@router.get("/movers", response_model=MarketMoversResponse)
def market_movers(refresh: bool = Query(default=False)) -> MarketMoversResponse:
    """Return top NIFTY 50 gainers and losers."""
    return get_movers(refresh=refresh)


@router.get("/news", response_model=MarketNewsResponse)
def market_news(limit: int = Query(default=6, ge=1, le=25)) -> MarketNewsResponse:
    """Return recent Indian market headlines."""
    snap = load_snapshot()
    return get_market_news(limit=limit, snapshot_news=snap.get("news"))


@router.get("/quote/{ticker}", response_model=QuoteResponse)
def market_quote(ticker: str, refresh: bool = Query(default=False)) -> QuoteResponse:
    """Return latest quote for a ticker or alias code."""
    return get_quote(ticker, refresh=refresh)


@router.get("/history/{ticker}", response_model=HistoryResponse)
def market_history(
    ticker: str,
    range: str = Query(default="1y"),
) -> HistoryResponse:
    """Return daily OHLCV history for a ticker."""
    return get_history(ticker, range_str=range)
