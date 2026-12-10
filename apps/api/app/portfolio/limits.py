from functools import lru_cache
from pathlib import Path
from typing import Dict

import yaml

from app.errors import AppError
from app.schemas import PortfolioLimits

LIMITS_YAML_PATH = Path(__file__).resolve().parents[1] / "config" / "limits.yaml"


@lru_cache(maxsize=1)
def load_portfolio_limits() -> PortfolioLimits:
    """Load portfolio risk/concentration limits from app/config/limits.yaml."""
    if not LIMITS_YAML_PATH.exists():
        return PortfolioLimits(
            max_stock_pct=20.0,
            max_sector_pct=35.0,
            min_cash_pct=5.0,
            min_holdings=5,
            max_holdings=12,
        )
    data = yaml.safe_load(LIMITS_YAML_PATH.read_text(encoding="utf-8")) or {}
    return PortfolioLimits(
        max_stock_pct=float(data.get("max_stock_pct", 20)),
        max_sector_pct=float(data.get("max_sector_pct", 35)),
        min_cash_pct=float(data.get("min_cash_pct", 5)),
        min_holdings=int(data.get("min_holdings", 5)),
        max_holdings=int(data.get("max_holdings", 12)),
    )


def validate_post_trade_limits(
    *,
    limits: PortfolioLimits,
    side: str,
    post_cash: float,
    post_holdings: Dict[str, Dict[str, float | str]],
    pre_holdings_count: int,
    total_value: float,
) -> None:
    """
    Validate post-trade portfolio against limits.yaml rules.

    Raises AppError(409, 'LIMIT_VIOLATION', details={'rule': ...}) on any violation.
    """
    if total_value <= 0:
        return

    cash_pct = (post_cash / total_value) * 100.0
    if cash_pct < limits.min_cash_pct - 1e-6:
        raise AppError(
            "LIMIT_VIOLATION",
            f"Cash reserve would fall to {cash_pct:.1f}%, below the minimum {limits.min_cash_pct:.0f}% cash buffer.",
            status_code=409,
            details={
                "rule": "min_cash_pct",
                "limit": limits.min_cash_pct,
                "actual": round(cash_pct, 2),
            },
        )

    holdings_count = len(post_holdings)
    if holdings_count > limits.max_holdings:
        raise AppError(
            "LIMIT_VIOLATION",
            f"Portfolio cannot exceed {limits.max_holdings} holdings (would become {holdings_count}).",
            status_code=409,
            details={
                "rule": "max_holdings",
                "limit": limits.max_holdings,
                "actual": holdings_count,
            },
        )

    if side == "sell" and pre_holdings_count >= limits.min_holdings and 0 < holdings_count < limits.min_holdings:
        raise AppError(
            "LIMIT_VIOLATION",
            f"Selling this full position reduces diversification to {holdings_count} holdings (minimum {limits.min_holdings}).",
            status_code=409,
            details={
                "rule": "min_holdings",
                "limit": limits.min_holdings,
                "actual": holdings_count,
            },
        )

    if side == "buy":
        sector_totals: Dict[str, float] = {}
        for ticker, info in post_holdings.items():
            mv = float(info["market_value"])
            sec = str(info["sector"])
            w_pct = (mv / total_value) * 100.0
            if w_pct > limits.max_stock_pct + 1e-6:
                raise AppError(
                    "LIMIT_VIOLATION",
                    f"Single-stock weight for {ticker} would reach {w_pct:.1f}%, exceeding the {limits.max_stock_pct:.0f}% limit.",
                    status_code=409,
                    details={
                        "rule": "max_stock_pct",
                        "ticker": ticker,
                        "limit": limits.max_stock_pct,
                        "actual": round(w_pct, 2),
                    },
                )
            sector_totals[sec] = sector_totals.get(sec, 0.0) + mv

        for sec, sec_val in sector_totals.items():
            sec_pct = (sec_val / total_value) * 100.0
            if sec_pct > limits.max_sector_pct + 1e-6:
                raise AppError(
                    "LIMIT_VIOLATION",
                    f"Sector exposure for {sec} would reach {sec_pct:.1f}%, exceeding the {limits.max_sector_pct:.0f}% limit.",
                    status_code=409,
                    details={
                        "rule": "max_sector_pct",
                        "sector": sec,
                        "limit": limits.max_sector_pct,
                        "actual": round(sec_pct, 2),
                    },
                )
