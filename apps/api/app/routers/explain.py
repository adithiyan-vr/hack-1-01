from typing import List, Literal

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, Field

from app.agents.explainer import (
    ExplainBatchResponse,
    ExplainResponse,
    ExplainerAgent,
    GlossaryEntry,
    SupportedLanguage,
)
from app.auth.jwt import AuthenticatedUser
from app.config.settings import Settings, get_settings
from app.errors import AppError
from app.ops.rate_limit import rate_limit_user

router = APIRouter(prefix="/api/v1", tags=["explain"])


class ExplainRequest(BaseModel):
    text: str = Field(..., min_length=1, max_length=5000)
    language: SupportedLanguage = "en"
    level: Literal["new"] = "new"


class ExplainBatchRequest(BaseModel):
    texts: List[str] = Field(..., min_length=1, max_length=40)
    language: SupportedLanguage = "en"
    level: Literal["new"] = "new"


@router.post("/explain", response_model=ExplainResponse)
def explain_text(
    body: ExplainRequest,
    request: Request,
    user: AuthenticatedUser = Depends(rate_limit_user),
    settings: Settings = Depends(get_settings),
) -> ExplainResponse:
    """Translate financial text to plain language (en/hi/ml) while preserving all numbers."""
    if not body.text.strip():
        raise AppError("VALIDATION_ERROR", "Text to explain cannot be empty.", status_code=422)
    agent = ExplainerAgent(settings=settings)
    return agent.explain(
        text=body.text,
        language=body.language,
        user_id=user.id,
        request_id=getattr(request.state, "request_id", None),
    )


@router.post("/explain/batch", response_model=ExplainBatchResponse)
def explain_batch(
    body: ExplainBatchRequest,
    request: Request,
    user: AuthenticatedUser = Depends(rate_limit_user),
    settings: Settings = Depends(get_settings),
) -> ExplainBatchResponse:
    """Batch-translate dynamic UI/report/news strings into en/hi/ml."""
    agent = ExplainerAgent(settings=settings)
    return agent.explain_batch(
        texts=body.texts,
        language=body.language,
        user_id=user.id,
        request_id=getattr(request.state, "request_id", None),
    )


@router.get("/glossary/{term}", response_model=GlossaryEntry)
def get_glossary_term(
    term: str,
    lang: SupportedLanguage = Query(default="en"),
    _user: AuthenticatedUser = Depends(rate_limit_user),
    settings: Settings = Depends(get_settings),
) -> GlossaryEntry:
    """Return cached plain-language definition for a financial term."""
    if not term.strip():
        raise AppError("VALIDATION_ERROR", "Glossary term is required.", status_code=422)
    agent = ExplainerAgent(settings=settings)
    return agent.get_glossary(term=term, lang=lang)
