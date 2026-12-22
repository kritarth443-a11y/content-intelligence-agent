from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
import uuid

from fastapi import status as http_status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.schemas import (
    AnalysisImportantTimestampResponse,
    AnalysisKeyMomentResponse,
    AnalysisRepeatedSectionResponse,
    AnalysisTopicResponse,
    AnalysisUnnecessarySectionResponse,
    AnalyzeContentRequest,
    ContentAnalysisDetailResponse,
    ContentAnalysisSummaryResponse,
    ContentAnalysisTriggerResponse,
    FindingReviewEntryResponse,
    FindingReviewRequest,
    FindingReviewResponse,
    LLMUsageRecordResponse,
    LLMUsageStageBreakdownResponse,
    LLMUsageSummaryResponse,
)
from app.core.config import Settings
from app.core.exceptions import AppError, ConflictError, NotFoundError
from app.domain.ingestion import (
    AnalysisStatus,
    PipelineJobStatus,
    ReviewDecisionStatus,
    TranscriptStatus,
)
from app.domain.jobs import AnalyzeContentJobPayload, JobDispatcher
from app.domain.tenant import TenantContext
from app.infrastructure.db.models import (
    ContentAnalysis,
    JobEvent,
    LLMUsageRecord,
    ProcessingJob,
    Project,
    Transcript,
    Video,
)
from app.infrastructure.storage.base import StorageBackend
from app.services.project_service import ProjectService
from app.services.quotas import QuotaService

_ACTIVE_JOB_STATUSES: tuple[str, ...] = (
    PipelineJobStatus.QUEUED.value,
    PipelineJobStatus.PROCESSING.value,
    PipelineJobStatus.RETRYING.value,
)


def _find_reviewable_finding_ids(analysis: ContentAnalysis) -> set[str]:
    ids: set[str] = set()
    for bucket in (
        analysis.repeated_sections,
        analysis.unnecessary_sections,
        analysis.key_moments,
    ):
        for entry in bucket:
            raw_id = entry.get("id")
            if isinstance(raw_id, str) and raw_id:
                ids.add(raw_id)
    return ids


class IntelligenceService:
    """Orchestrates Phase 6 analysis triggers, retrieval, human review, and LLM cost tracking."""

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

    async def trigger_analysis(
        self,
        video_id: uuid.UUID,
        payload: AnalyzeContentRequest,
    ) -> ContentAnalysisTriggerResponse:
        video, workspace_id = await self._require_owned_video(video_id)
        if self._tenant is not None:
            await QuotaService(self._session).check_llm_budget(workspace_id)

        transcript_stmt = (
            select(Transcript)
            .where(Transcript.video_id == video.id)
            .order_by(Transcript.created_at.desc())
            .limit(1)
        )
        transcript = (await self._session.execute(transcript_stmt)).scalar_one_or_none()
        if transcript is None or transcript.status != TranscriptStatus.COMPLETED.value:
            raise ConflictError(
                code="transcript_not_ready",
                message="A completed transcript is required before running content intelligence.",
            )
        if transcript.segment_count <= 0:
            raise AppError(
                code="empty_transcript",
                message="Transcript contains zero speech segments to analyze.",
                status_code=http_status.HTTP_422_UNPROCESSABLE_ENTITY,
            )

        active_job_stmt = (
            select(ProcessingJob)
            .where(
                ProcessingJob.video_id == video.id,
                ProcessingJob.job_type == "analyze_content",
                ProcessingJob.status.in_(_ACTIVE_JOB_STATUSES),
            )
            .order_by(ProcessingJob.created_at.desc())
            .limit(1)
        )
        active_job = (await self._session.execute(active_job_stmt)).scalar_one_or_none()

        latest_analysis = await self._get_latest_analysis_or_none(video.id)
        if active_job is not None and latest_analysis is not None:
            return ContentAnalysisTriggerResponse(
                analysis_id=latest_analysis.id,
                transcript_id=transcript.id,
                video_id=video.id,
                project_id=video.project_id,
                job_id=active_job.id,
                arq_job_id=active_job.arq_job_id,
                status=AnalysisStatus(latest_analysis.status),
                job_status=PipelineJobStatus(active_job.status),
                already_active=True,
            )

        if latest_analysis is None or payload.force_rerun:
            analysis = ContentAnalysis(
                workspace_id=workspace_id,
                project_id=video.project_id,
                video_id=video.id,
                transcript_id=transcript.id,
                status=AnalysisStatus.QUEUED.value,
            )
            self._session.add(analysis)
        else:
            analysis = latest_analysis
            analysis.transcript_id = transcript.id
            analysis.status = AnalysisStatus.QUEUED.value
            analysis.is_complete = False
            analysis.error_code = None
            analysis.error_message = None

        job = ProcessingJob(
            project_id=video.project_id,
            video_id=video.id,
            job_type="analyze_content",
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
                message="Content intelligence job queued for completed transcript.",
                detail_json={
                    "analysis_id": str(analysis.id),
                    "transcript_id": str(transcript.id),
                },
            )
        )
        await self._session.commit()

        dispatched = await self._dispatcher.enqueue_analyze_content(
            AnalyzeContentJobPayload(
                job_id=job.id,
                analysis_id=analysis.id,
                transcript_id=transcript.id,
                video_id=video.id,
                project_id=video.project_id,
                workspace_id=workspace_id,
            )
        )
        job.arq_job_id = dispatched.job_id
        await self._session.commit()

        return ContentAnalysisTriggerResponse(
            analysis_id=analysis.id,
            transcript_id=transcript.id,
            video_id=video.id,
            project_id=video.project_id,
            job_id=job.id,
            arq_job_id=job.arq_job_id,
            status=AnalysisStatus(analysis.status),
            job_status=PipelineJobStatus(job.status),
            already_active=False,
        )

    async def get_analysis_status(self, video_id: uuid.UUID) -> ContentAnalysisSummaryResponse:
        video, _ = await self._require_owned_video(video_id)
        analysis = await self._require_latest_analysis(video.id)
        latest_job = await self._get_latest_analysis_job(video.id)
        return self._build_summary(analysis, latest_job)

    async def get_full_analysis(self, video_id: uuid.UUID) -> ContentAnalysisDetailResponse:
        video, _ = await self._require_owned_video(video_id)
        analysis = await self._require_latest_analysis(video.id)
        latest_job = await self._get_latest_analysis_job(video.id)
        summary = self._build_summary(analysis, latest_job)

        review_map: dict[str, FindingReviewEntryResponse] = {}
        for fid, raw_entry in (analysis.human_review_state or {}).items():
            review_map[fid] = FindingReviewEntryResponse.model_validate(raw_entry)

        return ContentAnalysisDetailResponse(
            **summary.model_dump(),
            topics=[AnalysisTopicResponse.model_validate(t) for t in (analysis.topics or [])],
            key_moments=[
                AnalysisKeyMomentResponse.model_validate(k) for k in (analysis.key_moments or [])
            ],
            repeated_sections=[
                AnalysisRepeatedSectionResponse.model_validate(r)
                for r in (analysis.repeated_sections or [])
            ],
            unnecessary_sections=[
                AnalysisUnnecessarySectionResponse.model_validate(u)
                for u in (analysis.unnecessary_sections or [])
            ],
            important_timestamps=[
                AnalysisImportantTimestampResponse.model_validate(ts)
                for ts in (analysis.important_timestamps or [])
            ],
            human_review_state=review_map,
        )

    async def review_finding(
        self,
        video_id: uuid.UUID,
        finding_id: str,
        payload: FindingReviewRequest,
    ) -> FindingReviewResponse:
        video, _ = await self._require_owned_video(video_id)
        analysis = await self._require_latest_analysis(video.id)
        if analysis.status != AnalysisStatus.COMPLETED.value:
            raise ConflictError(
                code="analysis_not_completed",
                message="Findings can only be reviewed once content analysis completes.",
            )

        valid_ids = _find_reviewable_finding_ids(analysis)
        if finding_id not in valid_ids:
            raise NotFoundError(
                code="finding_not_found",
                message=f"Finding {finding_id!r} was not found in this analysis.",
            )

        now_iso = datetime.now(timezone.utc).isoformat()
        updated_state = dict(analysis.human_review_state or {})
        cleaned_note = payload.note.strip() if payload.note else None
        updated_state[finding_id] = {
            "decision": payload.decision.value,
            "note": cleaned_note,
            "updated_at": now_iso,
        }
        # Re-assign new dict so SQLAlchemy tracks mutation deterministically.
        analysis.human_review_state = updated_state
        await self._session.commit()

        return FindingReviewResponse(
            analysis_id=analysis.id,
            finding_id=finding_id,
            decision=ReviewDecisionStatus(payload.decision),
            note=cleaned_note,
            updated_at=now_iso,
        )

    async def get_usage_summary(self, video_id: uuid.UUID) -> LLMUsageSummaryResponse:
        video, _ = await self._require_owned_video(video_id)
        analysis = await self._get_latest_analysis_or_none(video.id)
        if analysis is None:
            return LLMUsageSummaryResponse(video_id=video.id, analysis_id=None)

        stmt = (
            select(LLMUsageRecord)
            .where(LLMUsageRecord.analysis_id == analysis.id)
            .order_by(LLMUsageRecord.created_at.asc())
        )
        records = list((await self._session.execute(stmt)).scalars().all())

        total_in = 0
        total_out = 0
        total_cost = Decimal("0.00000000")
        stage_buckets: dict[str, dict[str, object]] = {}

        for rec in records:
            total_in += rec.input_tokens
            total_out += rec.output_tokens
            rec_cost = Decimal(str(rec.estimated_cost_usd))
            total_cost += rec_cost

            bucket = stage_buckets.setdefault(
                rec.stage,
                {
                    "call_count": 0,
                    "input_tokens": 0,
                    "output_tokens": 0,
                    "estimated_cost_usd": Decimal("0.00000000"),
                },
            )
            bucket["call_count"] = int(bucket["call_count"]) + 1  # type: ignore[arg-type]
            bucket["input_tokens"] = int(bucket["input_tokens"]) + rec.input_tokens  # type: ignore[arg-type]
            bucket["output_tokens"] = int(bucket["output_tokens"]) + rec.output_tokens  # type: ignore[arg-type]
            bucket["estimated_cost_usd"] = Decimal(str(bucket["estimated_cost_usd"])) + rec_cost

        return LLMUsageSummaryResponse(
            video_id=video.id,
            analysis_id=analysis.id,
            call_count=len(records),
            total_input_tokens=total_in,
            total_output_tokens=total_out,
            total_estimated_cost_usd=total_cost.quantize(Decimal("0.00000001")),
            by_stage=[
                LLMUsageStageBreakdownResponse(
                    stage=stage_name,
                    call_count=int(vals["call_count"]),  # type: ignore[arg-type]
                    input_tokens=int(vals["input_tokens"]),  # type: ignore[arg-type]
                    output_tokens=int(vals["output_tokens"]),  # type: ignore[arg-type]
                    estimated_cost_usd=Decimal(str(vals["estimated_cost_usd"])).quantize(
                        Decimal("0.00000001")
                    ),
                )
                for stage_name, vals in stage_buckets.items()
            ],
            records=[
                LLMUsageRecordResponse(
                    id=r.id,
                    stage=r.stage,
                    provider=r.provider,
                    model=r.model,
                    input_tokens=r.input_tokens,
                    output_tokens=r.output_tokens,
                    estimated_cost_usd=Decimal(str(r.estimated_cost_usd)).quantize(
                        Decimal("0.00000001")
                    ),
                    latency_ms=r.latency_ms,
                    status=r.status,
                    error_code=r.error_code,
                    created_at=r.created_at,
                )
                for r in records
            ],
        )

    def _build_summary(
        self,
        analysis: ContentAnalysis,
        latest_job: ProcessingJob | None,
    ) -> ContentAnalysisSummaryResponse:
        return ContentAnalysisSummaryResponse(
            id=analysis.id,
            workspace_id=analysis.workspace_id,
            project_id=analysis.project_id,
            video_id=analysis.video_id,
            transcript_id=analysis.transcript_id,
            status=AnalysisStatus(analysis.status),
            provider=analysis.provider,
            model=analysis.model,
            prompt_version=analysis.prompt_version,
            schema_version=analysis.schema_version,
            overall_summary=analysis.overall_summary,
            overall_confidence=analysis.overall_confidence,
            uncertainty_notes=list(analysis.uncertainty_notes or []),
            validation_warnings=list(analysis.validation_warnings or []),
            topics_count=len(analysis.topics or []),
            key_moments_count=len(analysis.key_moments or []),
            repeated_sections_count=len(analysis.repeated_sections or []),
            unnecessary_sections_count=len(analysis.unnecessary_sections or []),
            important_timestamps_count=len(analysis.important_timestamps or []),
            is_complete=analysis.is_complete,
            error_code=analysis.error_code,
            error_message=analysis.error_message,
            active_job_id=latest_job.id if latest_job is not None else None,
            active_job_status=PipelineJobStatus(latest_job.status)
            if latest_job is not None
            else None,
            created_at=analysis.created_at,
            updated_at=analysis.updated_at,
        )

    async def _require_owned_video(self, video_id: uuid.UUID) -> tuple[Video, uuid.UUID]:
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
        return video, workspace_id

    async def _get_latest_analysis_or_none(self, video_id: uuid.UUID) -> ContentAnalysis | None:
        stmt = (
            select(ContentAnalysis)
            .where(ContentAnalysis.video_id == video_id)
            .order_by(ContentAnalysis.created_at.desc())
            .limit(1)
        )
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def _require_latest_analysis(self, video_id: uuid.UUID) -> ContentAnalysis:
        analysis = await self._get_latest_analysis_or_none(video_id)
        if analysis is None:
            raise NotFoundError(
                code="analysis_not_found",
                message="No content intelligence analysis exists for this video yet.",
            )
        return analysis

    async def _get_latest_analysis_job(self, video_id: uuid.UUID) -> ProcessingJob | None:
        stmt = (
            select(ProcessingJob)
            .where(
                ProcessingJob.video_id == video_id,
                ProcessingJob.job_type == "analyze_content",
            )
            .order_by(ProcessingJob.created_at.desc())
            .limit(1)
        )
        return (await self._session.execute(stmt)).scalar_one_or_none()
