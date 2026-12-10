import asyncio
import json
import logging
import queue
import threading
from typing import AsyncGenerator, List, Optional

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import StreamingResponse

from app.agents.boss import BossAgent
from app.agents.schemas import (
    EvidenceExplorerRow,
    ResearchReportResponse,
    ResearchSummaryItem,
)
from app.agents.store import research_store
from app.auth.jwt import AuthenticatedUser, current_user
from app.config.settings import Settings, get_settings
from app.errors import AppError
from app.market.nifty50 import normalize_ticker

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1", tags=["research"])


def _format_sse(event: str, data: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


@router.post("/research/{ticker}")
async def start_research(
    ticker: str,
    request: Request,
    user: AuthenticatedUser = Depends(current_user),
    settings: Settings = Depends(get_settings),
) -> StreamingResponse:
    """Run Research + Shield + Citation Verifier + Boss report writer and stream SSE events."""
    request_id = getattr(request.state, "request_id", None)
    event_queue: queue.Queue[Optional[tuple[str, dict]]] = queue.Queue()

    def _emit(evt: str, data: dict) -> None:
        event_queue.put((evt, data))

    def _worker() -> None:
        try:
            boss = BossAgent(settings=settings)
            boss.run_research(
                ticker,
                user_id=user.id,
                request_id=request_id,
                emit=_emit,
            )
        except AppError as exc:
            _emit("error", {"code": exc.code, "message": exc.message})
        except Exception as exc:
            logger.exception("Research stream error for ticker=%s: %s", ticker, exc)
            _emit("error", {"code": "INTERNAL", "message": "Research generation failed."})
        finally:
            event_queue.put(None)

    threading.Thread(target=_worker, daemon=True).start()

    async def _stream() -> AsyncGenerator[str, None]:
        while True:
            if await request.is_disconnected():
                break
            try:
                item = await asyncio.to_thread(event_queue.get, True, 15.0)
            except queue.Empty:
                yield _format_sse("ping", {})
                continue
            if item is None:
                break
            evt, data = item
            yield _format_sse(evt, data)

    return StreamingResponse(
        _stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.get("/research", response_model=List[ResearchSummaryItem])
def list_research_reports(
    ticker: Optional[str] = Query(default=None),
    user: AuthenticatedUser = Depends(current_user),
) -> List[ResearchSummaryItem]:
    """List research reports generated for the authenticated user."""
    norm = normalize_ticker(ticker) if ticker else None
    return research_store.list_reports(user_id=user.id, ticker=norm)


@router.get("/research/{report_id}", response_model=ResearchReportResponse)
def get_research_report(
    report_id: str,
    user: AuthenticatedUser = Depends(current_user),
) -> ResearchReportResponse:
    """Return full research report, verified/unverified claims, evidence, and citation score."""
    report = research_store.get_report(report_id, user_id=user.id)
    if report is None:
        raise AppError("NOT_FOUND", "Research report not found.", status_code=404)
    return report


@router.get("/evidence/claims", response_model=List[EvidenceExplorerRow])
def list_evidence_claims(
    report_id: Optional[str] = Query(default=None),
    status: Optional[str] = Query(default=None, pattern="^(verified|unverified)$"),
    user: AuthenticatedUser = Depends(current_user),
) -> List[EvidenceExplorerRow]:
    """Return Evidence Explorer rows joining claims with cited evidence passages."""
    return research_store.list_evidence_claims(
        user_id=user.id,
        report_id=report_id,
        status=status,
    )
