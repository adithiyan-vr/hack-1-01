import time

from fastapi import APIRouter, Depends, Request

from app.auth.jwt import AuthenticatedUser
from app.ops.activity import record_activity
from app.ops.rate_limit import rate_limit_user
from app.risk.engine import get_covid_2020_replay, get_risk_summary, run_stress_test
from app.schemas import (
    RiskReplayResponse,
    RiskStressRequest,
    RiskStressResponse,
    RiskSummaryResponse,
)

router = APIRouter(prefix="/api/v1/risk", tags=["risk"])


@router.get("/summary", response_model=RiskSummaryResponse)
def risk_summary(
    user: AuthenticatedUser = Depends(rate_limit_user),
) -> RiskSummaryResponse:
    """Return deterministic portfolio drawdown, volatility, beta, HHI, and correlations."""
    return get_risk_summary(user.id)


@router.post("/stress", response_model=RiskStressResponse)
def stress_test(
    body: RiskStressRequest,
    request: Request,
    user: AuthenticatedUser = Depends(rate_limit_user),
) -> RiskStressResponse:
    """Run deterministic stress test from structured scenario or natural-language prompt."""
    start = time.perf_counter()
    res = run_stress_test(
        user.id,
        scenario_text=body.scenario_text,
        scenario=body.scenario,
    )
    elapsed_ms = int((time.perf_counter() - start) * 1000)
    record_activity(
        user_id=user.id,
        request_id=getattr(request.state, "request_id", None),
        agent="risk",
        action="stress_test",
        model="deterministic",
        latency_ms=elapsed_ms,
        status="ok",
        summary=f"{res.scenario_label}: {res.portfolio_impact_pct:+.2f}% (₹{res.portfolio_impact_inr:+,.2f})",
    )
    return res


@router.get("/replay/{scenario}", response_model=RiskReplayResponse)
def risk_replay(
    scenario: str,
    user: AuthenticatedUser = Depends(rate_limit_user),
) -> RiskReplayResponse:
    """Replay historical drawdown scenario (e.g. covid_2020) from real NSE data."""
    return get_covid_2020_replay(user.id, scenario=scenario)
