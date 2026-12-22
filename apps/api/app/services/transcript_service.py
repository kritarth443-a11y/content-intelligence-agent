from __future__ import annotations

from typing import Literal
import uuid

from fastapi import status as http_status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.schemas import (
    TranscribeRequest,
    TranscriptDetailResponse,
    TranscriptSegmentResponse,
    TranscriptTriggerResponse,
)
from app.core.config import Settings
from app.core.exceptions import AppError, ConflictError, NotFoundError
from app.domain.ingestion import (
    PipelineJobStatus,
    TranscriptStatus,
    VideoAssetKind,
    VideoStatus,
)
from app.domain.jobs import JobDispatcher, TranscribeAudioJobPayload
from app.domain.tenant import TenantContext
from app.domain.transcript_export import (
    ExportableSegment,
    escape_like_pattern,
    sanitize_download_filename,
    serialize_transcript_json,
    serialize_transcript_srt,
    serialize_transcript_txt,
)
from app.infrastructure.db.models import (
    JobEvent,
    ProcessingJob,
    Project,
    Transcript,
    TranscriptSegment,
    Video,
    VideoAsset,
)
from app.infrastructure.storage.base import StorageBackend
from app.services.project_service import ProjectService

_ACTIVE_JOB_STATUSES: tuple[str, ...] = (
    PipelineJobStatus.QUEUED.value,
    PipelineJobStatus.PROCESSING.value,
    PipelineJobStatus.RETRYING.value,
)


class TranscriptService:
    """Orchestrates transcript creation/dispatch, searchable queries, and exports."""

    def __init__(
        self,
        session: AsyncSession,
        storage: StorageBackend,
        dispatcher: JobDispatcher,
        settings: Settings,
        tenant: TenantContext | None = None,
    ) -> None:
        self._session = session
        self._storage = storage
        self._dispatcher = dispatcher
        self._settings = settings
        self._tenant = tenant

    async def trigger_transcription(
        self,
        video_id: uuid.UUID,
        payload: TranscribeRequest,
    ) -> TranscriptTriggerResponse:
        video = await self._require_owned_video(video_id)
        if video.status != VideoStatus.COMPLETED.value:
            raise ConflictError(
                code="media_not_ready",
                message="Video media processing must complete before running transcription.",
            )
        if video.has_audio is False:
            raise AppError(
                code="missing_audio_asset",
                message="Video does not contain an audio track to transcribe.",
                status_code=http_status.HTTP_422_UNPROCESSABLE_ENTITY,
            )

        audio_stmt = (
            select(VideoAsset)
            .where(VideoAsset.video_id == video.id, VideoAsset.asset_kind == VideoAssetKind.AUDIO.value)
            .limit(1)
        )
        audio_asset = (await self._session.execute(audio_stmt)).scalar_one_or_none()
        if audio_asset is None:
            raise AppError(
                code="missing_audio_asset",
                message="Normalized 16 kHz audio asset is not ready for this video.",
                status_code=http_status.HTTP_422_UNPROCESSABLE_ENTITY,
            )

        transcript_stmt = (
            select(Transcript)
            .where(Transcript.video_id == video.id)
            .order_by(Transcript.created_at.desc())
            .limit(1)
        )
        transcript = (await self._session.execute(transcript_stmt)).scalar_one_or_none()

        active_job_stmt = (
            select(ProcessingJob)
            .where(
                ProcessingJob.video_id == video.id,
                ProcessingJob.job_type == "transcribe_audio",
                ProcessingJob.status.in_(_ACTIVE_JOB_STATUSES),
            )
            .order_by(ProcessingJob.created_at.desc())
            .limit(1)
        )
        active_job = (await self._session.execute(active_job_stmt)).scalar_one_or_none()
        if active_job is not None and transcript is not None:
            return TranscriptTriggerResponse(
                transcript_id=transcript.id,
                video_id=video.id,
                project_id=video.project_id,
                job_id=active_job.id,
                arq_job_id=active_job.arq_job_id,
                status=TranscriptStatus(transcript.status),
                job_status=PipelineJobStatus(active_job.status),
                already_active=True,
            )

        if transcript is None:
            transcript = Transcript(
                project_id=video.project_id,
                video_id=video.id,
                audio_asset_id=audio_asset.id,
                provider="faster_whisper",
                model_name="base",
                status=TranscriptStatus.QUEUED.value,
            )
            self._session.add(transcript)
        else:
            transcript.audio_asset_id = audio_asset.id
            transcript.status = TranscriptStatus.QUEUED.value
            transcript.error_code = None
            transcript.error_message = None

        job = ProcessingJob(
            project_id=video.project_id,
            video_id=video.id,
            job_type="transcribe_audio",
            status=PipelineJobStatus.QUEUED.value,
            stage="queued",
            percent=0,
            attempt=1,
            max_attempts=self._settings.arq_max_tries,
        )
        self._session.add(job)
        await self._session.flush()

        self._session.add(
            JobEvent(
                job_id=job.id,
                video_id=video.id,
                status=PipelineJobStatus.QUEUED.value,
                stage="queued",
                message="Speech transcription job queued against extracted WAV audio.",
                detail_json={
                    "transcript_id": str(transcript.id),
                    "audio_asset_id": str(audio_asset.id),
                },
            )
        )
        await self._session.commit()

        dispatched = await self._dispatcher.enqueue_transcribe_video_audio(
            TranscribeAudioJobPayload(
                job_id=job.id,
                transcript_id=transcript.id,
                video_id=video.id,
                project_id=video.project_id,
                audio_asset_id=audio_asset.id,
                audio_storage_key=audio_asset.storage_key,
                language_hint=payload.language_hint.strip() if payload.language_hint else None,
                vad_filter=payload.vad_filter,
                workspace_id=self._tenant.workspace_id if self._tenant is not None else None,
            )
        )
        job.arq_job_id = dispatched.job_id
        await self._session.commit()

        return TranscriptTriggerResponse(
            transcript_id=transcript.id,
            video_id=video.id,
            project_id=video.project_id,
            job_id=job.id,
            arq_job_id=job.arq_job_id,
            status=TranscriptStatus(transcript.status),
            job_status=PipelineJobStatus(job.status),
            already_active=False,
        )

    async def get_transcript(
        self,
        video_id: uuid.UUID,
        *,
        q: str | None = None,
        offset: int = 0,
        limit: int = 50,
        start_ms: int | None = None,
        end_ms: int | None = None,
    ) -> TranscriptDetailResponse:
        if start_ms is not None and end_ms is not None and end_ms < start_ms:
            raise AppError(
                code="invalid_time_range",
                message="end_ms must be greater than or equal to start_ms.",
                status_code=http_status.HTTP_422_UNPROCESSABLE_ENTITY,
            )

        video = await self._require_owned_video(video_id)
        transcript = await self._require_latest_transcript(video.id)

        latest_job_stmt = (
            select(ProcessingJob)
            .where(
                ProcessingJob.video_id == video.id,
                ProcessingJob.job_type == "transcribe_audio",
            )
            .order_by(ProcessingJob.created_at.desc())
            .limit(1)
        )
        latest_job = (await self._session.execute(latest_job_stmt)).scalar_one_or_none()

        filters = [TranscriptSegment.transcript_id == transcript.id]
        trimmed_q = q.strip() if q else ""
        if trimmed_q:
            escaped_q = escape_like_pattern(trimmed_q)
            filters.append(TranscriptSegment.text.ilike(f"%{escaped_q}%", escape="\\"))
        if start_ms is not None:
            filters.append(TranscriptSegment.end_ms >= start_ms)
        if end_ms is not None:
            filters.append(TranscriptSegment.start_ms <= end_ms)

        count_stmt = select(func.count(TranscriptSegment.id)).where(*filters)
        total_segments = int((await self._session.execute(count_stmt)).scalar_one())

        seg_stmt = (
            select(TranscriptSegment)
            .where(*filters)
            .order_by(TranscriptSegment.segment_index.asc())
            .offset(offset)
            .limit(limit)
        )
        segments = list((await self._session.execute(seg_stmt)).scalars().all())

        return TranscriptDetailResponse(
            id=transcript.id,
            project_id=transcript.project_id,
            video_id=transcript.video_id,
            audio_asset_id=transcript.audio_asset_id,
            provider=transcript.provider,
            model_name=transcript.model_name,
            language=transcript.language,
            language_probability=transcript.language_probability,
            status=TranscriptStatus(transcript.status),
            duration_ms=transcript.duration_ms,
            segment_count=transcript.segment_count,
            word_count=transcript.word_count,
            warnings=list(transcript.warnings_json or []),
            limitation_note=transcript.limitation_note,
            error_code=transcript.error_code,
            error_message=transcript.error_message,
            active_job_id=latest_job.id if latest_job is not None else None,
            active_job_status=PipelineJobStatus(latest_job.status)
            if latest_job is not None
            else None,
            created_at=transcript.created_at,
            updated_at=transcript.updated_at,
            segments=[
                TranscriptSegmentResponse(
                    id=seg.id,
                    segment_index=seg.segment_index,
                    start_ms=seg.start_ms,
                    end_ms=seg.end_ms,
                    text=seg.text,
                    language=seg.language,
                    avg_logprob=seg.avg_logprob,
                    confidence=seg.confidence,
                    no_speech_prob=seg.no_speech_prob,
                    speaker_label=seg.speaker_label,
                )
                for seg in segments
            ],
            total_segments=total_segments,
            limit=limit,
            offset=offset,
        )

    async def export_transcript(
        self,
        video_id: uuid.UUID,
        *,
        fmt: Literal["srt", "txt", "json"],
    ) -> tuple[str, str, str]:
        video = await self._require_owned_video(video_id)
        transcript = await self._require_latest_transcript(video.id)
        if transcript.status != TranscriptStatus.COMPLETED.value:
            raise ConflictError(
                code="transcript_not_ready",
                message=f"Transcript cannot be exported while status is {transcript.status!r}.",
            )

        seg_stmt = (
            select(TranscriptSegment)
            .where(TranscriptSegment.transcript_id == transcript.id)
            .order_by(TranscriptSegment.segment_index.asc())
        )
        raw_segments = list((await self._session.execute(seg_stmt)).scalars().all())
        exportable = [
            ExportableSegment(
                segment_index=s.segment_index,
                start_ms=s.start_ms,
                end_ms=s.end_ms,
                text=s.text,
                language=s.language,
                avg_logprob=s.avg_logprob,
                confidence=s.confidence,
                no_speech_prob=s.no_speech_prob,
                speaker_label=s.speaker_label,
            )
            for s in raw_segments
        ]

        filename = sanitize_download_filename(video.original_filename, video.id, fmt)
        if fmt == "srt":
            return serialize_transcript_srt(exportable), "application/x-subrip; charset=utf-8", filename
        if fmt == "txt":
            return serialize_transcript_txt(exportable), "text/plain; charset=utf-8", filename

        content = serialize_transcript_json(
            transcript_id=transcript.id,
            video_id=transcript.video_id,
            project_id=transcript.project_id,
            provider=transcript.provider,
            model_name=transcript.model_name,
            language=transcript.language,
            language_probability=transcript.language_probability,
            status=transcript.status,
            duration_ms=transcript.duration_ms,
            segment_count=transcript.segment_count,
            word_count=transcript.word_count,
            warnings=list(transcript.warnings_json or []),
            limitation_note=transcript.limitation_note,
            segments=exportable,
        )
        return content, "application/json; charset=utf-8", filename

    async def _require_owned_video(self, video_id: uuid.UUID) -> Video:
        project_service = ProjectService(self._session, self._storage, tenant=self._tenant)
        _, workspace_id = await project_service.resolve_workspace_ids()
        stmt = (
            select(Video)
            .join(Project, Video.project_id == Project.id)
            .where(Video.id == video_id, Project.workspace_id == workspace_id)
        )
        video = (await self._session.execute(stmt)).scalar_one_or_none()
        if video is None:
            raise NotFoundError(code="video_not_found", message="Video not found.")
        return video

    async def _require_latest_transcript(self, video_id: uuid.UUID) -> Transcript:
        stmt = (
            select(Transcript)
            .where(Transcript.video_id == video_id)
            .order_by(Transcript.created_at.desc())
            .limit(1)
        )
        transcript = (await self._session.execute(stmt)).scalar_one_or_none()
        if transcript is None:
            raise NotFoundError(
                code="transcript_not_found",
                message="No transcript has been created for this video yet.",
            )
        return transcript
