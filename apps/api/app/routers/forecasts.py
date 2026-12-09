from typing import List, Optional

from fastapi import APIRouter, Depends, Query

from app.auth.jwt import AuthenticatedUser, current_user
from app.forecast.model import forecast_engine
from app.market.nifty50 import normalize_ticker
from app.schemas import Forecast, ForecastMetricsResponse

router = APIRouter(prefix="/api/v1/forecasts", tags=["forecasts"])

_in_memory_forecasts: List[Forecast] = []


@router.get("", response_model=List[Forecast])
def list_forecasts(
    ticker: Optional[str] = Query(default=None),
    kind: Optional[str] = Query(default=None),
    _user: AuthenticatedUser = Depends(current_user),
) -> List[Forecast]:
    """List generated forecasts (Phase 1 returns cached/recent predictions)."""
    items = list(_in_memory_forecasts)
    if not items:
        for default_ticker in ("INFY.NS", "HDFCBANK.NS", "RELIANCE.NS"):
            try:
                items.append(forecast_engine.predict_ticker(default_ticker))
            except Exception:
                continue
        _in_memory_forecasts.extend(items)

    if ticker:
        norm = normalize_ticker(ticker)
        items = [f for f in items if f.ticker.upper() == norm.upper()]
    if kind:
        items = [f for f in items if f.kind == kind]
    return items


@router.post("/{ticker}/generate", response_model=Forecast)
def generate_forecast(
    ticker: str,
    _user: AuthenticatedUser = Depends(current_user),
) -> Forecast:
    """Generate a calibrated 20-trading-day outperformance forecast for a ticker."""
    fc = forecast_engine.predict_ticker(ticker)
    _in_memory_forecasts.insert(0, fc)
    del _in_memory_forecasts[50:]
    return fc


@router.get("/metrics", response_model=ForecastMetricsResponse)
def forecast_metrics(
    _user: AuthenticatedUser = Depends(current_user),
) -> ForecastMetricsResponse:
    """Return validation Brier score, log loss, base-rate Brier, and reliability bins."""
    return forecast_engine.get_metrics()
