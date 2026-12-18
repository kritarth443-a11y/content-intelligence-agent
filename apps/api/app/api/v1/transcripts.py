from __future__ import annotations

from typing import Literal
import uuid

from fastapi import APIRouter, Body, Depends, Query, Response, status

from app.api.deps import get_transcript_service
from app.api.v1.schemas import (
    TranscribeRequest,
    TranscriptDetailResponse,
    TranscriptTriggerResponse,
)
from app.services.transcript_service import TranscriptService

router = APIRouter(prefix="/videos", tags=["transcripts"])


@router.post(
    "/{video_id}/transcribe",
    response_model=TranscriptTriggerResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
async def trigger_transcription(
    video_id: uuid.UUID,
    payload: TranscribeRequest | None = Body(default=None),
    service: TranscriptService = Depends(get_transcript_service),
) -> TranscriptTriggerResponse:
    return await service.trigger_transcription(video_id, payload or TranscribeRequest())


@router.get(
    "/{video_id}/transcript",
    response_model=TranscriptDetailResponse,
    status_code=status.HTTP_200_OK,
)
async def get_video_transcript(
    video_id: uuid.UUID,
    q: str | None = Query(default=None, max_length=200),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=200),
    start_ms: int | None = Query(default=None, ge=0),
    end_ms: int | None = Query(default=None, ge=0),
    service: TranscriptService = Depends(get_transcript_service),
) -> TranscriptDetailResponse:
    return await service.get_transcript(
        video_id,
        q=q,
        offset=offset,
        limit=limit,
        start_ms=start_ms,
        end_ms=end_ms,
    )


@router.get(
    "/{video_id}/transcript/export",
    status_code=status.HTTP_200_OK,
)
async def export_video_transcript(
    video_id: uuid.UUID,
    format: Literal["srt", "txt", "json"] = Query(default="srt"),
    service: TranscriptService = Depends(get_transcript_service),
) -> Response:
    content, media_type, filename = await service.export_transcript(video_id, fmt=format)
    return Response(
        content=content.encode("utf-8"),
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
