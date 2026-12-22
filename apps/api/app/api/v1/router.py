from __future__ import annotations

from fastapi import APIRouter

from app.api.v1.auth import router as auth_router
from app.api.v1.billing import router as billing_router
from app.api.v1.clips import router as clips_router
from app.api.v1.exports import router as exports_router
from app.api.v1.health import router as health_router
from app.api.v1.intelligence import router as intelligence_router
from app.api.v1.jobs import router as jobs_router
from app.api.v1.ops_cost_feedback import router as ops_cost_feedback_router
from app.api.v1.projects import router as projects_router
from app.api.v1.publishing import router as publishing_router
from app.api.v1.style_coach import router as style_coach_router
from app.api.v1.transcripts import router as transcripts_router
from app.api.v1.uploads import router as uploads_router
from app.api.v1.users import router as users_router
from app.api.v1.videos import router as videos_router
from app.api.v1.workspaces import router as workspaces_router

api_v1_router = APIRouter(prefix="/api/v1")
api_v1_router.include_router(health_router)
api_v1_router.include_router(auth_router)
api_v1_router.include_router(users_router)
api_v1_router.include_router(workspaces_router)
api_v1_router.include_router(billing_router)
api_v1_router.include_router(projects_router)
api_v1_router.include_router(uploads_router)
api_v1_router.include_router(videos_router)
api_v1_router.include_router(transcripts_router)
api_v1_router.include_router(intelligence_router)
api_v1_router.include_router(clips_router)
api_v1_router.include_router(publishing_router)
api_v1_router.include_router(exports_router)
api_v1_router.include_router(style_coach_router)
api_v1_router.include_router(jobs_router)
api_v1_router.include_router(ops_cost_feedback_router)
