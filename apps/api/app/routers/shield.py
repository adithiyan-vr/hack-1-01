import io
from typing import List, Optional

from fastapi import APIRouter, Depends, File, Request, UploadFile
from pydantic import BaseModel

from app.auth.jwt import AuthenticatedUser
from app.config.settings import Settings, get_settings
from app.errors import AppError
from app.ops.rate_limit import rate_limit_user
from app.shield.pipeline import (
    ShieldAnalysisResponse,
    ShieldFlaggedItem,
    ShieldPipeline,
    shield_flagged_store,
)

router = APIRouter(prefix="/api/v1/shield", tags=["shield"])


class ShieldAnalyzeRequest(BaseModel):
    text: Optional[str] = None
    url: Optional[str] = None


def _extract_pdf_text(raw_bytes: bytes) -> str:
    try:
        from pypdf import PdfReader

        reader = PdfReader(io.BytesIO(raw_bytes))
        pages = [page.extract_text() or "" for page in reader.pages[:25]]
        return "\n".join(pages).strip()
    except Exception as exc:
        raise AppError(
            "VALIDATION_ERROR",
            f"Unable to parse PDF file: {exc}",
            status_code=422,
        ) from exc


@router.post("/analyze", response_model=ShieldAnalysisResponse)
def analyze_shield(
    body: ShieldAnalyzeRequest,
    request: Request,
    user: AuthenticatedUser = Depends(rate_limit_user),
    settings: Settings = Depends(get_settings),
) -> ShieldAnalysisResponse:
    """Scan submitted text or URL for prompt injections, hype, and trusted-domain verification."""
    if not (body.text and body.text.strip()) and not (body.url and body.url.strip()):
        raise AppError("VALIDATION_ERROR", "Provide either 'text' or 'url' to analyze.", status_code=422)

    if body.text and len(body.text) > 50_000:
        raise AppError("VALIDATION_ERROR", "Input text exceeds 50,000 character limit.", status_code=422)

    pipeline = ShieldPipeline(settings=settings)
    return pipeline.analyze(
        text=body.text,
        url=body.url,
        source_label=body.url or "Direct text submission",
        user_id=user.id,
        request_id=getattr(request.state, "request_id", None),
    )


@router.post("/analyze-file", response_model=ShieldAnalysisResponse)
async def analyze_shield_file(
    request: Request,
    file: UploadFile = File(...),
    user: AuthenticatedUser = Depends(rate_limit_user),
    settings: Settings = Depends(get_settings),
) -> ShieldAnalysisResponse:
    """Analyze an uploaded .txt or .pdf document with size/type limits and Shield quarantine."""
    filename = (file.filename or "").strip()
    lower = filename.lower()
    if not (lower.endswith(".txt") or lower.endswith(".pdf")):
        raise AppError(
            "VALIDATION_ERROR",
            "Only .txt and .pdf files are supported for Shield inspection.",
            status_code=422,
        )

    raw_bytes = await file.read()
    if len(raw_bytes) > settings.upload_max_bytes:
        raise AppError(
            "VALIDATION_ERROR",
            f"Uploaded file exceeds maximum limit of {settings.upload_max_bytes} bytes.",
            status_code=422,
        )
    if not raw_bytes:
        raise AppError("VALIDATION_ERROR", "Uploaded file is empty.", status_code=422)

    if lower.endswith(".pdf"):
        extracted = _extract_pdf_text(raw_bytes)
    else:
        try:
            extracted = raw_bytes.decode("utf-8")
        except UnicodeDecodeError:
            extracted = raw_bytes.decode("latin-1", errors="ignore")

    if not extracted.strip():
        raise AppError("VALIDATION_ERROR", "No readable text found in uploaded document.", status_code=422)

    pipeline = ShieldPipeline(settings=settings)
    return pipeline.analyze(
        text=extracted,
        source_label=filename or "Uploaded file",
        user_id=user.id,
        request_id=getattr(request.state, "request_id", None),
    )


@router.get("/flagged", response_model=List[ShieldFlaggedItem])
def list_flagged_items(
    user: AuthenticatedUser = Depends(rate_limit_user),
) -> List[ShieldFlaggedItem]:
    """Return quarantined prompt injections, hype bursts, and unverified/fake claims."""
    return shield_flagged_store.list_flagged(user_id=user.id)
