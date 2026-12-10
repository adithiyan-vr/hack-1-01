import logging
import threading
from datetime import datetime, timezone
from typing import Dict, List, Optional

from app.db.client import get_supabase_client
from app.schemas import Forecast, ForecastMetricsResponse

logger = logging.getLogger(__name__)


class ForecastStore:
    """Persists live and backtest forecasts + outcomes in Supabase with in-memory fallback."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._forecasts: Dict[str, Forecast] = {}
        self._outcomes: Dict[str, dict] = {}
        self._backtest_metrics: Optional[ForecastMetricsResponse] = None

    def clear(self) -> None:
        with self._lock:
            self._forecasts.clear()
            self._outcomes.clear()
            self._backtest_metrics = None

    def set_metrics(self, metrics: ForecastMetricsResponse) -> None:
        with self._lock:
            self._backtest_metrics = metrics

    def get_metrics(self) -> Optional[ForecastMetricsResponse]:
        with self._lock:
            return self._backtest_metrics

    def save_forecast(self, fc: Forecast, persist_supabase: bool = True) -> Forecast:
        with self._lock:
            self._forecasts[fc.id] = fc

        if persist_supabase:
            client = get_supabase_client()
            if client is not None:
                try:
                    client.table("forecasts").upsert(
                        {
                            "id": fc.id,
                            "ticker": fc.ticker,
                            "kind": fc.kind,
                            "horizon_days": fc.horizon_days,
                            "probability": fc.probability,
                            "baseline_probability": fc.baseline_probability,
                            "llm_adjustment_pp": fc.llm_adjustment_pp,
                            "adjustment_reason": fc.adjustment_reason,
                            "confidence": fc.confidence,
                            "status": fc.status,
                            "made_at": fc.made_at,
                            "resolves_at": fc.resolves_at,
                        }
                    ).execute()
                except Exception as exc:
                    logger.debug("Supabase forecasts upsert skipped: %s", exc)
        return fc

    def save_backtest_batch(self, items: List[Forecast], outcomes: Dict[str, dict]) -> None:
        with self._lock:
            # Replace prior synthetic/older backtest items in memory cleanly
            self._forecasts = {k: v for k, v in self._forecasts.items() if v.kind != "backtest"}
            for fc in items:
                self._forecasts[fc.id] = fc
            self._outcomes.update(outcomes)

        client = get_supabase_client()
        if client is not None and items:
            try:
                fc_rows = [
                    {
                        "id": fc.id,
                        "ticker": fc.ticker,
                        "kind": "backtest",
                        "horizon_days": fc.horizon_days,
                        "probability": fc.probability,
                        "baseline_probability": fc.baseline_probability,
                        "llm_adjustment_pp": 0,
                        "adjustment_reason": fc.adjustment_reason,
                        "confidence": fc.confidence,
                        "status": "resolved",
                        "made_at": fc.made_at,
                        "resolves_at": fc.resolves_at,
                    }
                    for fc in items
                ]
                client.table("forecasts").upsert(fc_rows).execute()
                out_rows = [outcomes[fc.id] for fc in items if fc.id in outcomes]
                if out_rows:
                    client.table("forecast_outcomes").upsert(out_rows).execute()
            except Exception as exc:
                logger.debug("Supabase backtest batch persist skipped: %s", exc)

    def list_forecasts(
        self,
        ticker: Optional[str] = None,
        kind: Optional[str] = None,
        limit: int = 100,
    ) -> List[Forecast]:
        by_id: Dict[str, Forecast] = {}
        with self._lock:
            for fc in self._forecasts.values():
                by_id[fc.id] = fc

        client = get_supabase_client()
        if client is not None:
            try:
                q = client.table("forecasts").select("*").order("made_at", desc=True).limit(limit)
                if ticker:
                    q = q.eq("ticker", ticker.upper())
                if kind:
                    q = q.eq("kind", kind)
                res = q.execute()
                rows = res.data or []
                ids = [str(r["id"]) for r in rows]
                outcome_map: Dict[str, bool] = {}
                if ids:
                    ores = client.table("forecast_outcomes").select("forecast_id,outperformed").in_("forecast_id", ids).execute()
                    for orow in ores.data or []:
                        outcome_map[str(orow["forecast_id"])] = bool(orow["outperformed"])
                for row in rows:
                    fid = str(row["id"])
                    by_id.setdefault(
                        fid,
                        Forecast(
                            id=fid,
                            ticker=row["ticker"],
                            kind=row["kind"],
                            horizon_days=int(row.get("horizon_days") or 20),
                            probability=float(row["probability"]),
                            baseline_probability=float(row["baseline_probability"]),
                            llm_adjustment_pp=float(row.get("llm_adjustment_pp") or 0.0),
                            adjustment_reason=row.get("adjustment_reason") or "",
                            confidence=row.get("confidence") or "medium",
                            status=row.get("status") or "awaiting_outcome",
                            made_at=str(row["made_at"]),
                            resolves_at=str(row["resolves_at"]),
                            actual_outperformed=outcome_map.get(fid),
                        ),
                    )
            except Exception as exc:
                logger.debug("Supabase list_forecasts skipped: %s", exc)

        items = list(by_id.values())
        if ticker:
            items = [f for f in items if f.ticker.upper() == ticker.upper()]
        if kind:
            items = [f for f in items if f.kind == kind]
        items.sort(key=lambda f: f.made_at, reverse=True)
        return items[:limit]

    def list_due_forecasts(self, now_utc: Optional[datetime] = None) -> List[Forecast]:
        now = now_utc or datetime.now(timezone.utc)
        now_iso = now.isoformat().replace("+00:00", "Z")
        due: Dict[str, Forecast] = {}

        with self._lock:
            for fc in self._forecasts.values():
                if fc.status == "awaiting_outcome":
                    try:
                        res_dt = datetime.fromisoformat(fc.resolves_at.replace("Z", "+00:00"))
                        if res_dt <= now:
                            due[fc.id] = fc
                    except Exception:
                        continue

        client = get_supabase_client()
        if client is not None:
            try:
                res = (
                    client.table("forecasts")
                    .select("*")
                    .eq("status", "awaiting_outcome")
                    .lte("resolves_at", now_iso)
                    .limit(100)
                    .execute()
                )
                for row in res.data or []:
                    fid = str(row["id"])
                    due.setdefault(
                        fid,
                        Forecast(
                            id=fid,
                            ticker=row["ticker"],
                            kind=row["kind"],
                            horizon_days=int(row.get("horizon_days") or 20),
                            probability=float(row["probability"]),
                            baseline_probability=float(row["baseline_probability"]),
                            llm_adjustment_pp=float(row.get("llm_adjustment_pp") or 0.0),
                            adjustment_reason=row.get("adjustment_reason") or "",
                            confidence=row.get("confidence") or "medium",
                            status="awaiting_outcome",
                            made_at=str(row["made_at"]),
                            resolves_at=str(row["resolves_at"]),
                            actual_outperformed=None,
                        ),
                    )
            except Exception as exc:
                logger.debug("Supabase list_due_forecasts skipped: %s", exc)

        return list(due.values())

    def mark_resolved(
        self,
        forecast_id: str,
        *,
        stock_return: float,
        index_return: float,
        outperformed: bool,
        brier: float,
        resolved_at: str,
    ) -> Optional[Forecast]:
        outcome = {
            "forecast_id": forecast_id,
            "stock_return": round(stock_return, 4),
            "index_return": round(index_return, 4),
            "outperformed": outperformed,
            "brier": round(brier, 6),
            "resolved_at": resolved_at,
        }
        updated: Optional[Forecast] = None
        with self._lock:
            self._outcomes[forecast_id] = outcome
            existing = self._forecasts.get(forecast_id)
            if existing is not None:
                updated = existing.model_copy(
                    update={"status": "resolved", "actual_outperformed": outperformed}
                )
                self._forecasts[forecast_id] = updated

        client = get_supabase_client()
        if client is not None:
            try:
                client.table("forecasts").update({"status": "resolved"}).eq("id", forecast_id).execute()
                client.table("forecast_outcomes").upsert(outcome).execute()
            except Exception as exc:
                logger.debug("Supabase mark_resolved skipped: %s", exc)

        return updated


forecast_store = ForecastStore()
