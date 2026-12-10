import hmac
import time
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, Header, Query, Request

from app.auth.jwt import AuthenticatedUser
from app.config.settings import Settings, get_settings
from app.errors import AppError
from app.forecast.model import forecast_engine
from app.forecast.resolver import resolve_due_forecasts
from app.forecast.store import forecast_store
from app.market.nifty50 import normalize_ticker
from app.ops.activity import record_activity
from app.ops.rate_limit import rate_limit_user
from app.schemas import Forecast, ForecastMetricsResponse

router = APIRouter(prefix="/api/v1", tags=["forecasts"])


@router.get("/forecasts", response_model=List[Forecast])
def list_forecasts(
    ticker: Optional[str] = Query(default=None),
    kind: Optional[str] = Query(default=None, pattern="^(live|backtest)$"),
    _user: AuthenticatedUser = Depends(rate_limit_user),
) -> List[Forecast]:
    """List live and walk-forward backtest forecasts."""
    norm = normalize_ticker(ticker) if ticker else None
    items = forecast_store.list_forecasts(ticker=norm, kind=kind, limit=100)
    if not items:
        if not forecast_engine.is_trained:
            forecast_engine.train_live()
        if kind != "backtest":
            for default_ticker in ("INFY.NS", "HDFCBANK.NS", "RELIANCE.NS"):
                if norm and default_ticker != norm:
                    continue
                try:
                    forecast_engine.predict_ticker(default_ticker)
                except Exception:
                    continue
        items = forecast_store.list_forecasts(ticker=norm, kind=kind, limit=100)
    return items


@router.post("/forecasts/{ticker}/generate", response_model=Forecast)
def generate_forecast(
    ticker: str,
    request: Request,
    user: AuthenticatedUser = Depends(rate_limit_user),
) -> Forecast:
    """Generate a calibrated 20-trading-day outperformance forecast with bounded LLM adjustment."""
    start = time.perf_counter()
    fc = forecast_engine.predict_ticker(ticker, apply_llm_adjust=True, persist=True)
    elapsed_ms = int((time.perf_counter() - start) * 1000)
    record_activity(
        user_id=user.id,
        request_id=getattr(request.state, "request_id", None),
        agent="forecast",
        action="forecast_generate",
        model=f"logreg+{forecast_engine.calibrator_type}",
        latency_ms=elapsed_ms,
        cache_hit=False,
        status="ok",
        summary=(
            f"{fc.ticker} 20d outperformance {fc.probability * 100:.1f}% "
            f"(baseline {fc.baseline_probability * 100:.1f}%, adj {fc.llm_adjustment_pp:+.1f} pp)"
        ),
    )
    return fc


@router.get("/forecasts/metrics", response_model=ForecastMetricsResponse)
def forecast_metrics(
    _user: AuthenticatedUser = Depends(rate_limit_user),
) -> ForecastMetricsResponse:
    """Return walk-forward Brier score, log loss, base-rate Brier, and reliability bins."""
    return forecast_engine.get_metrics()


@router.post("/internal/forecasts/resolve")
def resolve_forecasts_internal(
    x_cron_secret: Optional[str] = Header(default=None, alias="X-Cron-Secret"),
    settings: Settings = Depends(get_settings),
) -> Dict[str, Any]:
    """Internal cron resolver endpoint protected by X-Cron-Secret."""
    expected = settings.cron_secret.strip()
    provided = (x_cron_secret or "").strip()
    if not expected or not provided or not hmac.compare_digest(expected, provided):
        raise AppError("FORBIDDEN", "Invalid or missing X-Cron-Secret header.", status_code=403)
    return resolve_due_forecasts()
