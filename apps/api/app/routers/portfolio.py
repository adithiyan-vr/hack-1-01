from fastapi import APIRouter, Depends, Request

from app.auth.jwt import AuthenticatedUser
from app.ops.activity import record_activity
from app.ops.rate_limit import rate_limit_user
from app.portfolio.engine import portfolio_engine
from app.portfolio.limits import load_portfolio_limits
from app.schemas import (
    PortfolioAiBuildResponse,
    PortfolioLimits,
    PortfolioResponse,
    TradeOrderRequest,
)

router = APIRouter(prefix="/api/v1/portfolio", tags=["portfolio"])


@router.get("", response_model=PortfolioResponse)
def get_portfolio(
    user: AuthenticatedUser = Depends(rate_limit_user),
) -> PortfolioResponse:
    """Return user's paper portfolio holdings, cash, P&L, and sector allocation."""
    return portfolio_engine.get_portfolio(user.id)


@router.get("/limits", response_model=PortfolioLimits)
def get_portfolio_limits(
    _user: AuthenticatedUser = Depends(rate_limit_user),
) -> PortfolioLimits:
    """Return server-enforced portfolio limits from limits.yaml."""
    return load_portfolio_limits()


@router.post("/trades", response_model=PortfolioResponse)
def place_trade(
    order: TradeOrderRequest,
    request: Request,
    user: AuthenticatedUser = Depends(rate_limit_user),
) -> PortfolioResponse:
    """Execute a paper trade after enforcing limits.yaml concentration & cash checks."""
    res = portfolio_engine.place_trade(
        user_id=user.id,
        raw_ticker=order.ticker,
        side=order.side,
        quantity=order.quantity,
        source="manual",
    )
    record_activity(
        user_id=user.id,
        request_id=getattr(request.state, "request_id", None),
        agent="boss",
        action="paper_trade",
        model="deterministic",
        status="ok",
        summary=f"Executed paper {order.side.upper()} {order.quantity:g} {order.ticker.upper()}",
    )
    return res


@router.post("/ai-build", response_model=PortfolioAiBuildResponse)
def ai_build_portfolio(
    request: Request,
    user: AuthenticatedUser = Depends(rate_limit_user),
) -> PortfolioAiBuildResponse:
    """Propose a limit-compliant diversified paper portfolio (does not execute trades)."""
    proposal = portfolio_engine.build_ai_portfolio(user.id)
    record_activity(
        user_id=user.id,
        request_id=getattr(request.state, "request_id", None),
        agent="boss",
        action="portfolio_ai_build",
        model="forecast+risk_parity",
        status="ok",
        summary=proposal.summary,
    )
    return proposal
