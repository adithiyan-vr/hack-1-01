import asyncio
import json
import logging
import queue
import threading
from typing import AsyncGenerator, Literal, Optional

from fastapi import APIRouter, Depends, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from app.auth.jwt import AuthenticatedUser
from app.config.settings import Settings, get_settings
from app.errors import AppError
from app.ops.rate_limit import rate_limit_user
from app.shock.engine import ShockEngine, ShockResultResponse, shock_store

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/shock", tags=["shock"])


class ShockRequest(BaseModel):
    preset: Optional[Literal["rate_hike", "fake_fraud", "poisoned_doc"]] = None
    text: Optional[str] = None
    url: Optional[str] = None


def _format_sse(event: str, data: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


@router.post("")
async def run_shock_sse(
    body: ShockRequest,
    request: Request,
    user: AuthenticatedUser = Depends(rate_limit_user),
    settings: Settings = Depends(get_settings),
) -> StreamingResponse:
    """Classify and execute a market shock simulation, streaming SSE events."""
    if not body.preset and not (body.text and body.text.strip()) and not (body.url and body.url.strip()):
        raise AppError(
            "VALIDATION_ERROR",
            "Provide a preset, text, or url for shock simulation.",
            status_code=422,
        )

    request_id = getattr(request.state, "request_id", None)
    event_queue: queue.Queue[Optional[tuple[str, dict]]] = queue.Queue()

    def _emit(evt: str, data: dict) -> None:
        event_queue.put((evt, data))

    def _worker() -> None:
        try:
            engine = ShockEngine(settings=settings)
            engine.run_shock(
                user_id=user.id,
                preset=body.preset,
                text=body.text,
                url=body.url,
                request_id=request_id,
                emit=_emit,
            )
        except AppError as exc:
            _emit("error", {"code": exc.code, "message": exc.message})
        except Exception as exc:
            logger.exception("Shock stream failed: %s", exc)
            _emit("error", {"code": "INTERNAL", "message": "Shock simulation failed."})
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


@router.get("/{shock_id}", response_model=ShockResultResponse)
def get_shock_result(
    shock_id: str,
    user: AuthenticatedUser = Depends(rate_limit_user),
) -> ShockResultResponse:
    """Retrieve a stored shock event result."""
    rec = shock_store.get(shock_id, user_id=user.id)
    if rec is None:
        raise AppError("NOT_FOUND", "Shock event not found.", status_code=404)
    return rec
