from typing import List

from fastapi import APIRouter, Depends, Query

from app.auth.jwt import AuthenticatedUser
from app.ops.activity import list_activity
from app.ops.rate_limit import rate_limit_user
from app.schemas import ActivityLogItem

router = APIRouter(prefix="/api/v1/activity", tags=["activity"])


@router.get("", response_model=List[ActivityLogItem])
def get_activity_feed(
    limit: int = Query(default=10, ge=1, le=100),
    user: AuthenticatedUser = Depends(rate_limit_user),
) -> List[ActivityLogItem]:
    """Return recent AI and engine activity logs for the authenticated user."""
    return list_activity(user_id=user.id, limit=limit)
