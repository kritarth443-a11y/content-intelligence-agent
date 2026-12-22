from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
import re
from typing import Literal
import uuid

from fastapi import status as http_status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.schemas import (
    ClipCandidateListResponse,
    ClipCandidateResponse,
    ClipRubricSignalsResponse,
    ClipRunSummaryResponse,
    ClipRunTriggerResponse,
    ClipRunUsageSummaryResponse,
    ClipStructureMarkersResponse,
    DiscoverClipsRequest,
    LLMUsageRecordResponse,
    LLMUsageStageBreakdownResponse,
    ReviewClipRequest,
    UpdateClipBoundariesRequest,
)
from app.core.config import Settings
from app.core.exceptions import AppError, ConflictError, NotFoundError
from app.domain.clip_scoring import (
    CLIP_RUBRIC_WEIGHTS,
    compute_duration_suitability,
    compute_overlap_warnings,
    compute_weighted_overall_score,
)
from app.domain.ingestion import (
    AnalysisStatus,
    ClipReviewStatus,
    ClipRunStatus,
    ClipSourceType,
    PipelineJobStatus,
    TranscriptStatus,
)
from app.domain.jobs import DiscoverClipsJobPayload, JobDispatcher
from app.domain.tenant import TenantContext
from app.infrastructure.db.models import (
    ClipCandidate,
    ClipRun,
    ContentAnalysis,
    JobEvent,
    LLMUsageRecord,
    ProcessingJob,
    Project,
    Transcript,
    TranscriptSegment,
    Video,
)
from app.infrastructure.storage.base import StorageBackend
from app.services.project_service import ProjectService

_ACTIVE_JOB_STATUSES: tuple[str, ...] = (
    PipelineJobStatus.QUEUED.value,
    PipelineJobStatus.PROCESSING.value,
    PipelineJobStatus.RETRYING.value,
)
_TERMINAL_PUNCT_RE = re.compile(r"[.!?…][\"')\]]*$")


def _default_markers(start_ms: int, end_ms: int) -> ClipStructureMarkersResponse:
    total = max(1, end_ms - start_ms)
    opening_end = min(end_ms, start_ms + max(1, int(total * 0.18)))
    context_end = min(end_ms, max(opening_end + 1, start_ms + max(2, int(total * 0.35))))
    main_end = min(end_ms, max(context_end + 1, start_ms + max(3, int(total * 0.82))))
    ending_start = min(main_end, max(start_ms, end_ms - max(1, int(total * 0.18))))
    return ClipStructureMarkersResponse(
        opening_start_ms=start_ms,
        opening_end_ms=opening_end,
        context_start_ms=opening_end if opening_end < context_end else start_ms,
        context_end_ms=context_end,
        main_point_start_ms=context_end if context_end < main_end else start_ms,
        main_point_end_ms=main_end,
        ending_start_ms=ending_start,
        ending_end_ms=end_ms,
    )


class ClipService:
    """Orchestrates Phase 7 clip discovery, listing, boundary editing, review, and cost telemetry."""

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

    async def trigger_clip_discovery(
        self,
        video_id: uuid.UUID,
        payload: DiscoverClipsRequest,
    ) -> ClipRunTriggerResponse:
        video, workspace_id = await self._require_owned_video(video_id)
        if self._tenant is not None:
            from app.services.quotas import QuotaService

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
                message="A completed transcript is required before running clip discovery.",
            )
        if transcript.segment_count <= 0:
            raise AppError(
                code="empty_transcript",
                message="Transcript contains zero speech segments to evaluate for clips.",
                status_code=http_status.HTTP_422_UNPROCESSABLE_ENTITY,
            )

        active_job_stmt = (
            select(ProcessingJob)
            .where(
                ProcessingJob.video_id == video.id,
                ProcessingJob.job_type == "discover_clips",
                ProcessingJob.status.in_(_ACTIVE_JOB_STATUSES),
            )
            .order_by(ProcessingJob.created_at.desc())
            .limit(1)
        )
        active_job = (await self._session.execute(active_job_stmt)).scalar_one_or_none()
        latest_run = await self._get_latest_run_or_none(video.id)
        if active_job is not None and latest_run is not None:
            return ClipRunTriggerResponse(
                clip_run_id=latest_run.id,
                transcript_id=transcript.id,
                analysis_id=latest_run.analysis_id,
                video_id=video.id,
                project_id=video.project_id,
                job_id=active_job.id,
                arq_job_id=active_job.arq_job_id,
                status=ClipRunStatus(latest_run.status),
                job_status=PipelineJobStatus(active_job.status),
                already_active=True,
            )

        resolved_analysis: ContentAnalysis | None = None
        if payload.analysis_id is not None:
            an_stmt = select(ContentAnalysis).where(
                ContentAnalysis.id == payload.analysis_id,
                ContentAnalysis.video_id == video.id,
            )
            resolved_analysis = (await self._session.execute(an_stmt)).scalar_one_or_none()
            if resolved_analysis is None:
                raise NotFoundError(
                    code="analysis_not_found",
                    message=f"ContentAnalysis '{payload.analysis_id}' was not found for video '{video.id}'.",
                )
        else:
            an_stmt = (
                select(ContentAnalysis)
                .where(
                    ContentAnalysis.video_id == video.id,
                    ContentAnalysis.status == AnalysisStatus.COMPLETED.value,
                )
                .order_by(ContentAnalysis.created_at.desc())
                .limit(1)
            )
            resolved_analysis = (await self._session.execute(an_stmt)).scalar_one_or_none()

        clip_run = ClipRun(
            workspace_id=workspace_id,
            project_id=video.project_id,
            video_id=video.id,
            transcript_id=transcript.id,
            analysis_id=resolved_analysis.id if resolved_analysis is not None else None,
            status=ClipRunStatus.QUEUED.value,
            source_mode=(
                "analysis_plus_transcript"
                if resolved_analysis is not None
                else "transcript_fallback"
            ),
            target_min_duration_ms=payload.target_min_duration_ms,
            target_max_duration_ms=payload.target_max_duration_ms,
            max_candidates=payload.max_candidates,
            rubric_weights_json=dict(CLIP_RUBRIC_WEIGHTS),
        )
        self._session.add(clip_run)
        await self._session.flush()

        job = ProcessingJob(
            project_id=video.project_id,
            video_id=video.id,
            job_type="discover_clips",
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
                message="Short-form clip discovery job queued.",
                detail_json={
                    "clip_run_id": str(clip_run.id),
                    "transcript_id": str(transcript.id),
                    "analysis_id": str(resolved_analysis.id) if resolved_analysis else None,
                },
            )
        )
        await self._session.commit()

        try:
            dispatched = await self._dispatcher.enqueue_discover_clips(
                DiscoverClipsJobPayload(
                    job_id=job.id,
                    clip_run_id=clip_run.id,
                    transcript_id=transcript.id,
                    video_id=video.id,
                    project_id=video.project_id,
                    workspace_id=workspace_id,
                    analysis_id=resolved_analysis.id if resolved_analysis else None,
                    target_min_duration_ms=payload.target_min_duration_ms,
                    target_max_duration_ms=payload.target_max_duration_ms,
                    max_candidates=payload.max_candidates,
                )
            )
        except Exception as exc:
            clip_run.status = ClipRunStatus.FAILED.value
            clip_run.error_code = "queue_dispatch_failed"
            clip_run.error_message = f"Failed to enqueue clip discovery job: {type(exc).__name__}"
            job.status = PipelineJobStatus.FAILED.value
            job.stage = "failed"
            job.error_code = "queue_dispatch_failed"
            job.error_message = clip_run.error_message
            await self._session.commit()
            raise

        job.arq_job_id = dispatched.job_id
        await self._session.commit()

        return ClipRunTriggerResponse(
            clip_run_id=clip_run.id,
            transcript_id=transcript.id,
            analysis_id=clip_run.analysis_id,
            video_id=video.id,
            project_id=video.project_id,
            job_id=job.id,
            arq_job_id=job.arq_job_id,
            status=ClipRunStatus(clip_run.status),
            job_status=PipelineJobStatus(job.status),
            already_active=False,
        )

    async def get_clip_run_status(
        self, video_id: uuid.UUID, *, run_id: uuid.UUID | None = None
    ) -> ClipRunSummaryResponse:
        video, _ = await self._require_owned_video(video_id)
        clip_run = await self._require_run(video.id, run_id=run_id)
        latest_job = await self._get_latest_clip_job(video.id)
        return self._build_run_summary(clip_run, latest_job)

    async def list_clips(
        self,
        video_id: uuid.UUID,
        *,
        run_id: uuid.UUID | None = None,
        review_status: ClipReviewStatus | None = None,
        include_suppressed: bool = False,
        min_score: float | None = None,
        sort_by: Literal["rank_order", "overall_score", "start_ms"] = "rank_order",
    ) -> ClipCandidateListResponse:
        video, _ = await self._require_owned_video(video_id)
        clip_run = await self._require_run(video.id, run_id=run_id)
        latest_job = await self._get_latest_clip_job(video.id)
        run_summary = self._build_run_summary(clip_run, latest_job)

        stmt = select(ClipCandidate).where(ClipCandidate.clip_run_id == clip_run.id)
        if not include_suppressed:
            stmt = stmt.where(ClipCandidate.is_suppressed.is_(False))
        if review_status is not None:
            stmt = stmt.where(ClipCandidate.review_status == review_status.value)
        if min_score is not None:
            stmt = stmt.where(ClipCandidate.overall_score >= float(min_score))

        if sort_by == "overall_score":
            stmt = stmt.order_by(ClipCandidate.overall_score.desc(), ClipCandidate.rank_order.asc())
        elif sort_by == "start_ms":
            stmt = stmt.order_by(ClipCandidate.start_ms.asc(), ClipCandidate.rank_order.asc())
        else:
            stmt = stmt.order_by(ClipCandidate.rank_order.asc(), ClipCandidate.candidate_index.asc())

        rows = (await self._session.execute(stmt)).scalars().all()
        all_rows_stmt = select(ClipCandidate.is_suppressed).where(
            ClipCandidate.clip_run_id == clip_run.id
        )
        sup_flags = (await self._session.execute(all_rows_stmt)).scalars().all()
        total_active = sum(1 for flag in sup_flags if not flag)
        total_suppressed = sum(1 for flag in sup_flags if flag)

        return ClipCandidateListResponse(
            run=run_summary,
            total_active=total_active,
            total_suppressed=total_suppressed,
            items=[self._to_candidate_response(row) for row in rows],
        )

    async def update_clip_boundaries(
        self,
        video_id: uuid.UUID,
        clip_id: uuid.UUID,
        payload: UpdateClipBoundariesRequest,
    ) -> ClipCandidateResponse:
        video, _ = await self._require_owned_video(video_id)
        candidate = await self._require_owned_candidate(video.id, clip_id)
        clip_run = await self._require_run(video.id, run_id=candidate.clip_run_id)

        max_duration_ms = await self._resolve_video_duration_ms(video, clip_run.transcript_id)
        if payload.end_ms > max_duration_ms:
            raise AppError(
                code="invalid_clip_boundaries",
                message=f"end_ms ({payload.end_ms}) exceeds video/transcript duration ({max_duration_ms}ms).",
                status_code=http_status.HTTP_422_UNPROCESSABLE_ENTITY,
            )

        new_start_ms = payload.start_ms
        new_end_ms = payload.end_ms

        segments = await self._load_transcript_segments(clip_run.transcript_id)
        if payload.snap_to_segments and segments:
            overlapping = [
                seg for seg in segments if seg.end_ms > new_start_ms and seg.start_ms < new_end_ms
            ]
            if overlapping:
                new_start_ms = max(0, overlapping[0].start_ms)
                new_end_ms = min(max_duration_ms, max(new_start_ms + 1, overlapping[-1].end_ms))

        return await self._apply_boundary_update(
            candidate=candidate,
            clip_run=clip_run,
            segments=segments,
            start_ms=new_start_ms,
            end_ms=new_end_ms,
            boundary_adjusted=(
                new_start_ms != candidate.original_start_ms
                or new_end_ms != candidate.original_end_ms
            ),
        )

    async def reset_clip_boundaries(
        self,
        video_id: uuid.UUID,
        clip_id: uuid.UUID,
    ) -> ClipCandidateResponse:
        video, _ = await self._require_owned_video(video_id)
        candidate = await self._require_owned_candidate(video.id, clip_id)
        clip_run = await self._require_run(video.id, run_id=candidate.clip_run_id)
        segments = await self._load_transcript_segments(clip_run.transcript_id)

        return await self._apply_boundary_update(
            candidate=candidate,
            clip_run=clip_run,
            segments=segments,
            start_ms=candidate.original_start_ms,
            end_ms=candidate.original_end_ms,
            boundary_adjusted=False,
        )

    async def review_clip(
        self,
        video_id: uuid.UUID,
        clip_id: uuid.UUID,
        payload: ReviewClipRequest,
    ) -> ClipCandidateResponse:
        video, _ = await self._require_owned_video(video_id)
        candidate = await self._require_owned_candidate(video.id, clip_id)
        candidate.review_status = payload.decision.value
        candidate.reviewed_at = datetime.now(timezone.utc)
        await self._session.commit()
        await self._session.refresh(candidate)
        return self._to_candidate_response(candidate)

    async def get_usage_summary(
        self, video_id: uuid.UUID, *, run_id: uuid.UUID | None = None
    ) -> ClipRunUsageSummaryResponse:
        video, _ = await self._require_owned_video(video_id)
        clip_run = await self._get_latest_run_or_none(video.id) if run_id is None else await self._require_run(video.id, run_id=run_id)
        if clip_run is None:
            return ClipRunUsageSummaryResponse(video_id=video.id)

        rows = (
            await self._session.execute(
                select(LLMUsageRecord)
                .where(LLMUsageRecord.clip_run_id == clip_run.id)
                .order_by(LLMUsageRecord.created_at.asc())
            )
        ).scalars().all()

        stage_map: dict[str, dict[str, object]] = {}
        total_in = 0
        total_out = 0
        total_cost = Decimal("0.00000000")
        record_dtos: list[LLMUsageRecordResponse] = []

        for r in rows:
            total_in += r.input_tokens
            total_out += r.output_tokens
            total_cost += r.estimated_cost_usd
            bucket = stage_map.setdefault(
                r.stage,
                {
                    "stage": r.stage,
                    "call_count": 0,
                    "input_tokens": 0,
                    "output_tokens": 0,
                    "estimated_cost_usd": Decimal("0.00000000"),
                },
            )
            bucket["call_count"] = int(bucket["call_count"]) + 1
            bucket["input_tokens"] = int(bucket["input_tokens"]) + r.input_tokens
            bucket["output_tokens"] = int(bucket["output_tokens"]) + r.output_tokens
            bucket["estimated_cost_usd"] = Decimal(bucket["estimated_cost_usd"]) + r.estimated_cost_usd

            record_dtos.append(
                LLMUsageRecordResponse(
                    id=r.id,
                    stage=r.stage,
                    provider=r.provider,
                    model=r.model,
                    input_tokens=r.input_tokens,
                    output_tokens=r.output_tokens,
                    estimated_cost_usd=r.estimated_cost_usd,
                    latency_ms=r.latency_ms,
                    status=r.status,
                    error_code=r.error_code,
                    created_at=r.created_at,
                )
            )

        return ClipRunUsageSummaryResponse(
            video_id=video.id,
            clip_run_id=clip_run.id,
            call_count=len(rows),
            total_input_tokens=total_in,
            total_output_tokens=total_out,
            total_estimated_cost_usd=total_cost,
            by_stage=[
                LLMUsageStageBreakdownResponse.model_validate(item)
                for item in stage_map.values()
            ],
            records=record_dtos,
        )

    async def _apply_boundary_update(
        self,
        *,
        candidate: ClipCandidate,
        clip_run: ClipRun,
        segments: list[TranscriptSegment],
        start_ms: int,
        end_ms: int,
        boundary_adjusted: bool,
    ) -> ClipCandidateResponse:
        new_duration_ms = max(1, end_ms - start_ms)
        dur_score, dur_reason = compute_duration_suitability(
            new_duration_ms,
            target_min_ms=clip_run.target_min_duration_ms,
            target_max_ms=clip_run.target_max_duration_ms,
        )

        scores = dict(candidate.scores_json or {})
        scores["duration_suitability"] = dur_score
        reasoning = dict(scores.get("score_reasoning") or {})
        reasoning["duration_suitability"] = dur_reason
        scores["score_reasoning"] = reasoning
        weights = {k: float(v) for k, v in (clip_run.rubric_weights_json or CLIP_RUBRIC_WEIGHTS).items()}
        new_overall = compute_weighted_overall_score(scores, weights=weights)

        covered = [seg for seg in segments if seg.end_ms > start_ms and seg.start_ms < end_ms]
        new_seg_ids = [str(seg.id) for seg in covered]
        boundary_warnings: list[str] = []
        if covered:
            joined = " ".join(seg.text.strip() for seg in covered if seg.text.strip())
            opening_hook = covered[0].text.strip()[:180]
            excerpt = joined[:700]
            if not _TERMINAL_PUNCT_RE.search(covered[-1].text.strip()):
                boundary_warnings.append(
                    "Edited ending does not close on terminal punctuation; verify exit phrasing."
                )
        else:
            opening_hook = candidate.opening_hook_excerpt
            excerpt = candidate.transcript_excerpt

        sibling_stmt = select(
            ClipCandidate.rank_order, ClipCandidate.start_ms, ClipCandidate.end_ms
        ).where(
            ClipCandidate.clip_run_id == clip_run.id,
            ClipCandidate.id != candidate.id,
            ClipCandidate.is_suppressed.is_(False),
        )
        siblings = [
            (int(r[0]), int(r[1]), int(r[2]))
            for r in (await self._session.execute(sibling_stmt)).all()
        ]
        overlap_warnings = compute_overlap_warnings(start_ms, end_ms, siblings)

        markers = _default_markers(start_ms, end_ms)

        candidate.start_ms = start_ms
        candidate.end_ms = end_ms
        candidate.duration_ms = new_duration_ms
        candidate.segment_ids = new_seg_ids or candidate.segment_ids
        candidate.opening_hook_excerpt = opening_hook
        candidate.transcript_excerpt = excerpt
        candidate.structure_markers = markers.model_dump()
        candidate.scores_json = scores
        candidate.overall_score = new_overall
        candidate.boundary_warnings = boundary_warnings
        candidate.overlap_warnings = overlap_warnings
        candidate.boundary_adjusted = boundary_adjusted

        await self._session.commit()
        await self._session.refresh(candidate)
        return self._to_candidate_response(candidate)

    async def _require_owned_video(self, video_id: uuid.UUID) -> tuple[Video, uuid.UUID]:
        _, workspace_id = await ProjectService(
            self._session, self._storage, tenant=self._tenant
        ).resolve_workspace_ids()
        stmt = (
            select(Video)
            .join(Project, Project.id == Video.project_id)
            .where(Video.id == video_id, Project.workspace_id == workspace_id)
        )
        video = (await self._session.execute(stmt)).scalar_one_or_none()
        if video is None:
            raise NotFoundError(
                code="video_not_found",
                message=f"Video '{video_id}' was not found.",
            )
        return video, workspace_id

    async def _get_latest_run_or_none(self, video_id: uuid.UUID) -> ClipRun | None:
        stmt = (
            select(ClipRun)
            .where(ClipRun.video_id == video_id)
            .order_by(ClipRun.created_at.desc())
            .limit(1)
        )
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def _require_run(
        self, video_id: uuid.UUID, *, run_id: uuid.UUID | None = None
    ) -> ClipRun:
        if run_id is not None:
            stmt = select(ClipRun).where(ClipRun.id == run_id, ClipRun.video_id == video_id)
            run = (await self._session.execute(stmt)).scalar_one_or_none()
        else:
            run = await self._get_latest_run_or_none(video_id)
        if run is None:
            raise NotFoundError(
                code="clip_run_not_found",
                message=f"No clip discovery run found for video '{video_id}'.",
            )
        return run

    async def _require_owned_candidate(
        self, video_id: uuid.UUID, clip_id: uuid.UUID
    ) -> ClipCandidate:
        stmt = select(ClipCandidate).where(
            ClipCandidate.id == clip_id,
            ClipCandidate.video_id == video_id,
        )
        candidate = (await self._session.execute(stmt)).scalar_one_or_none()
        if candidate is None:
            raise NotFoundError(
                code="clip_candidate_not_found",
                message=f"Clip candidate '{clip_id}' was not found for video '{video_id}'.",
            )
        return candidate

    async def _get_latest_clip_job(self, video_id: uuid.UUID) -> ProcessingJob | None:
        stmt = (
            select(ProcessingJob)
            .where(
                ProcessingJob.video_id == video_id,
                ProcessingJob.job_type == "discover_clips",
            )
            .order_by(ProcessingJob.created_at.desc())
            .limit(1)
        )
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def _load_transcript_segments(
        self, transcript_id: uuid.UUID
    ) -> list[TranscriptSegment]:
        stmt = (
            select(TranscriptSegment)
            .where(TranscriptSegment.transcript_id == transcript_id)
            .order_by(TranscriptSegment.segment_index.asc())
        )
        return list((await self._session.execute(stmt)).scalars().all())

    async def _resolve_video_duration_ms(
        self, video: Video, transcript_id: uuid.UUID
    ) -> int:
        if video.duration_ms is not None and video.duration_ms > 0:
            return int(video.duration_ms)
        tr = (
            await self._session.execute(select(Transcript).where(Transcript.id == transcript_id))
        ).scalar_one_or_none()
        if tr is not None and tr.duration_ms is not None and tr.duration_ms > 0:
            return int(tr.duration_ms)
        return 10_800_000

    @staticmethod
    def _build_run_summary(
        run: ClipRun, job: ProcessingJob | None
    ) -> ClipRunSummaryResponse:
        return ClipRunSummaryResponse(
            clip_run_id=run.id,
            workspace_id=run.workspace_id,
            project_id=run.project_id,
            video_id=run.video_id,
            transcript_id=run.transcript_id,
            analysis_id=run.analysis_id,
            status=ClipRunStatus(run.status),
            provider=run.provider,
            model=run.model,
            prompt_version=run.prompt_version,
            schema_version=run.schema_version,
            source_mode=run.source_mode,
            target_min_duration_ms=run.target_min_duration_ms,
            target_max_duration_ms=run.target_max_duration_ms,
            max_candidates=run.max_candidates,
            input_fingerprint=run.input_fingerprint,
            candidate_count=run.candidate_count,
            suppressed_count=run.suppressed_count,
            rubric_weights={k: float(v) for k, v in (run.rubric_weights_json or {}).items()},
            warnings=list(run.warnings_json or []),
            error_code=run.error_code,
            error_message=run.error_message,
            job_id=job.id if job is not None else None,
            job_status=PipelineJobStatus(job.status) if job is not None else None,
            job_stage=job.stage if job is not None else None,
            job_percent=job.percent if job is not None else None,
            created_at=run.created_at,
            updated_at=run.updated_at,
        )

    @staticmethod
    def _to_candidate_response(row: ClipCandidate) -> ClipCandidateResponse:
        markers = ClipStructureMarkersResponse.model_validate(
            row.structure_markers or _default_markers(row.start_ms, row.end_ms).model_dump()
        )
        signals = ClipRubricSignalsResponse.model_validate(
            row.scores_json
            or {
                "hook_strength": 0.0,
                "context_completeness": 0.0,
                "standalone_value": 0.0,
                "information_density": 0.0,
                "storytelling_quality": 0.0,
                "opening_and_ending_quality": 0.0,
                "duration_suitability": 0.0,
                "score_reasoning": {},
            }
        )
        return ClipCandidateResponse(
            id=row.id,
            clip_run_id=row.clip_run_id,
            video_id=row.video_id,
            project_id=row.project_id,
            rank_order=row.rank_order,
            candidate_index=row.candidate_index,
            source_type=ClipSourceType(row.source_type),
            start_ms=row.start_ms,
            end_ms=row.end_ms,
            original_start_ms=row.original_start_ms,
            original_end_ms=row.original_end_ms,
            duration_ms=row.duration_ms,
            title_hint=row.title_hint,
            opening_hook_excerpt=row.opening_hook_excerpt,
            transcript_excerpt=row.transcript_excerpt,
            segment_ids=list(row.segment_ids or []),
            structure_markers=markers,
            signals=signals,
            overall_score=row.overall_score,
            strengths=list(row.strengths or []),
            weaknesses=list(row.weaknesses or []),
            boundary_warnings=list(row.boundary_warnings or []),
            overlap_warnings=list(row.overlap_warnings or []),
            is_suppressed=row.is_suppressed,
            suppressed_by_candidate_id=row.suppressed_by_candidate_id,
            suppression_reason=row.suppression_reason,
            review_status=ClipReviewStatus(row.review_status),
            reviewed_at=row.reviewed_at,
            boundary_adjusted=row.boundary_adjusted,
            created_at=row.created_at,
            updated_at=row.updated_at,
        )
