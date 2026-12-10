import logging
import threading
import uuid
from datetime import datetime, timezone
from typing import Dict, List, Literal, Optional

from app.db.client import get_supabase_client
from app.schemas import ActivityLogItem

logger = logging.getLogger(__name__)

_LOCK = threading.RLock()
_IN_MEMORY_ACTIVITY: List[tuple[Optional[str], ActivityLogItem]] = []


def record_activity(
    *,
    user_id: Optional[str],
    request_id: Optional[str],
    agent: str,
    action: str,
    model: str = "deterministic",
    tokens_in: int = 0,
    tokens_out: int = 0,
    latency_ms: int = 0,
    cache_hit: bool = False,
    status: Literal["ok", "flagged", "error"] = "ok",
    summary: str = "",
) -> ActivityLogItem:
    """Persist an AI/engine activity record to ai_activity_log (Supabase + in-memory ring buffer)."""
    item = ActivityLogItem(
        id=str(uuid.uuid4()),
        request_id=request_id or str(uuid.uuid4()),
        agent=agent,  # type: ignore[arg-type]
        action=action,
        model=model,
        tokens_in=max(0, int(tokens_in)),
        tokens_out=max(0, int(tokens_out)),
        latency_ms=max(0, int(latency_ms)),
        cache_hit=bool(cache_hit),
        status=status,
        summary=summary[:500],
        created_at=datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
    )

    with _LOCK:
        _IN_MEMORY_ACTIVITY.insert(0, (user_id, item))
        del _IN_MEMORY_ACTIVITY[300:]

    client = get_supabase_client()
    if client is not None:
        try:
            client.table("ai_activity_log").insert(
                {
                    "id": item.id,
                    "user_id": user_id,
                    "request_id": item.request_id,
                    "agent": item.agent,
                    "action": item.action,
                    "model": item.model,
                    "tokens_in": item.tokens_in,
                    "tokens_out": item.tokens_out,
                    "latency_ms": item.latency_ms,
                    "cache_hit": item.cache_hit,
                    "status": item.status,
                    "summary": item.summary,
                    "created_at": item.created_at,
                }
            ).execute()
        except Exception as exc:
            logger.debug("Supabase ai_activity_log insert skipped: %s", exc)

    return item


def list_activity(user_id: str, limit: int = 10) -> List[ActivityLogItem]:
    """Return recent AI activity records for the authenticated user."""
    bounded = max(1, min(limit, 100))
    by_id: Dict[str, ActivityLogItem] = {}

    with _LOCK:
        for owner, item in _IN_MEMORY_ACTIVITY:
            if owner is None or owner == user_id:
                by_id[item.id] = item

    client = get_supabase_client()
    if client is not None:
        try:
            res = (
                client.table("ai_activity_log")
                .select(
                    "id,request_id,agent,action,model,tokens_in,tokens_out,latency_ms,cache_hit,status,summary,created_at"
                )
                .eq("user_id", user_id)
                .order("created_at", desc=True)
                .limit(bounded)
                .execute()
            )
            for row in res.data or []:
                item = ActivityLogItem(
                    id=str(row["id"]),
                    request_id=str(row.get("request_id") or ""),
                    agent=row.get("agent") or "boss",
                    action=row.get("action") or "action",
                    model=row.get("model") or "deterministic",
                    tokens_in=int(row.get("tokens_in") or 0),
                    tokens_out=int(row.get("tokens_out") or 0),
                    latency_ms=int(row.get("latency_ms") or 0),
                    cache_hit=bool(row.get("cache_hit") or False),
                    status=row.get("status") or "ok",
                    summary=row.get("summary") or "",
                    created_at=str(row.get("created_at") or ""),
                )
                by_id.setdefault(item.id, item)
        except Exception as exc:
            logger.debug("Supabase ai_activity_log read skipped: %s", exc)

    items = sorted(by_id.values(), key=lambda x: x.created_at, reverse=True)
    return items[:bounded]
