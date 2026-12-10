import asyncio
import json
import logging
import queue
import threading
from typing import AsyncGenerator, List, Literal, Optional

from fastapi import APIRouter, Depends, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from app.agents.debate import (
    DebateOrchestrator,
    DebateRecordModel,
    debate_store,
)
from app.auth.jwt import AuthenticatedUser
from app.config.settings import Settings, get_settings
from app.errors import AppError
from app.ops.rate_limit import rate_limit_user

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/debates", tags=["debates"])


class CreateDebateRequest(BaseModel):
    ticker: str
    mode: Literal["thesis", "claim_check"] = "thesis"
    claim_text: Optional[str] = None


class CreateDebateResponse(BaseModel):
    debate_id: str


def _format_sse(event: str, data: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


@router.post("", response_model=CreateDebateResponse)
def create_debate(
    body: CreateDebateRequest,
    user: AuthenticatedUser = Depends(rate_limit_user),
) -> CreateDebateResponse:
    """Create a multi-agent debate session (thesis or claim_check)."""
    if not body.ticker or not body.ticker.strip():
        raise AppError("VALIDATION_ERROR", "Ticker is required.", status_code=422)
    if body.mode == "claim_check" and not (body.claim_text and body.claim_text.strip()):
        raise AppError(
            "VALIDATION_ERROR",
            "claim_text is required when mode is 'claim_check'.",
            status_code=422,
        )
    rec = debate_store.create(
        user_id=user.id,
        ticker=body.ticker,
        mode=body.mode,
        claim_text=body.claim_text,
    )
    return CreateDebateResponse(debate_id=rec.id)


@router.get("/{debate_id}/stream")
async def stream_debate(
    debate_id: str,
    request: Request,
    user: AuthenticatedUser = Depends(rate_limit_user),
    settings: Settings = Depends(get_settings),
) -> StreamingResponse:
    """Run 2-round Bull/Bear/Neutral debate + Judge and stream SSE events."""
    existing = debate_store.get(debate_id, user_id=user.id)
    if existing is None:
        raise AppError("NOT_FOUND", "Debate not found.", status_code=404)

    request_id = getattr(request.state, "request_id", None)
    event_queue: queue.Queue[Optional[tuple[str, dict]]] = queue.Queue()

    def _emit(evt: str, data: dict) -> None:
        event_queue.put((evt, data))

    def _worker() -> None:
        try:
            orch = DebateOrchestrator(settings=settings)
            orch.run_debate(
                debate_id,
                user_id=user.id,
                request_id=request_id,
                emit=_emit,
            )
        except AppError as exc:
            _emit("error", {"code": exc.code, "message": exc.message})
        except Exception as exc:
            logger.exception("Debate stream failed for id=%s: %s", debate_id, exc)
            _emit("error", {"code": "INTERNAL", "message": "Debate execution failed."})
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


@router.get("", response_model=List[DebateRecordModel])
def list_debates(
    user: AuthenticatedUser = Depends(rate_limit_user),
) -> List[DebateRecordModel]:
    """List saved debate history for the authenticated user."""
    return debate_store.list_debates(user_id=user.id)


@router.get("/{debate_id}", response_model=DebateRecordModel)
def get_debate(
    debate_id: str,
    user: AuthenticatedUser = Depends(rate_limit_user),
) -> DebateRecordModel:
    """Retrieve full transcript and Judge verdict for a debate."""
    rec = debate_store.get(debate_id, user_id=user.id)
    if rec is None:
        raise AppError("NOT_FOUND", "Debate not found.", status_code=404)
    return rec
