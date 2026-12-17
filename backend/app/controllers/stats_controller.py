"""Feature 20: GET /api/stats, live server numbers for load testing."""
from fastapi import APIRouter, Depends

from app.core.redis_client import get_queue
from app.dependencies import get_current_user
from app.models.user import User
from app.services import stats_service
from app.services.collab_service import hub

router = APIRouter(prefix="/api/stats", tags=["stats"])


@router.get("")
async def server_stats(_user: User = Depends(get_current_user)):
    """{"uptimeSeconds", "rooms": {open, connections, largestRoom, maxPerRoom},
    "runs": {available, waiting, running, workerSlots}}"""
    return await stats_service.snapshot(hub, get_queue())
