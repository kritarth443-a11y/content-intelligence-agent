from __future__ import annotations

import copy
from datetime import datetime, timezone
from decimal import Decimal
import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.schemas import (
    ApprovePublishingRequest,
    CaptionSetSchema,
    CTAOptionSchema,
    DescriptionDraftSchema,
    GeneratePublishingRequest,
    HashtagSetSchema,
    HookOptionSchema,
    LLMUsageRecordResponse,
    LLMUsageStageBreakdownResponse,
    PublishingPackageListResponse,
    PublishingPackageResponse,
    PublishingPackageTriggerResponse,
    PublishingRevisionListResponse,
    PublishingRevisionResponse,
    PublishingUsageSummaryResponse,
    RegeneratePublishingRequest,
    RevertPublishingRequest,
    TitleOptionSchema,
    UpdatePublishingDraftRequest,
)
from app.core.config import Settings
from app.core.exceptions import ConflictError, NotFoundError
from app.domain.ingestion import (
    AnalysisStatus,
    ClipReviewStatus,
    PipelineJobStatus,
    PublishingApprovalStatus,
    PublishingChangeType,
    PublishingStatus,
    PublishingTone,
    PublishingVideoPurpose,
    TranscriptStatus,
)
from app.domain.jobs import GeneratePublishingJobPayload, JobDispatcher
from app.domain.publishing_rules import validate_and_recompute_publishing_draft
from app.domain.tenant import TenantContext
from app.infrastructure.db.models import (
    ClipCandidate,
    ContentAnalysis,
    JobEvent,
    LLMUsageRecord,
    ProcessingJob,
    Project,
    PublishingPackage,
    PublishingRevision,
    Transcript,
    TranscriptSegment,
    Video,
)
from app.infrastructure.storage.base import StorageBackend
from app.services.project_service import ProjectService
from app.services.publishing_export import (
    PublishingExportFormat,
    export_project_bundle,
    export_single_package,
)

_ACTIVE_JOB_STATUSES: tuple[str, ...] = (
    PipelineJobStatus.QUEUED.value,
    PipelineJobStatus.PROCESSING.value,
    PipelineJobStatus.RETRYING.value,
)
_ALL_SECTION_KEYS: tuple[str, ...] = (
    "hooks",
    "titles",
    "captions",
    "description",
    "hashtags",
    "ctas",
)


class PublishingService:
    """Orchestrates Phase 8 publishing package generation, editing, approvals, revisions, and exports."""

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

    async def trigger_generate_publishing(
        self,
        clip_id: uuid.UUID,
        payload: GeneratePublishingRequest,
    ) -> PublishingPackageTriggerResponse:
        clip, video, _, workspace_id = await self._require_owned_clip(clip_id)
        if self._tenant is not None:
            from app.services.quotas import QuotaService

            await QuotaService(self._session).check_llm_budget(workspace_id)
        if clip.review_status != ClipReviewStatus.APPROVED.value:
            raise ConflictError(
                code="clip_not_approved",
                message="Only approved clip candidates (review_status='approved') can generate publishing copy.",
            )

        transcript = await self._require_completed_transcript(video.id)
        analysis = await self._get_latest_completed_analysis(video.id)

        active_job = await self._get_active_publishing_job(video.id, clip.id)
        existing_pkg = await self._get_latest_package_row(clip.id)
        if active_job is not None and existing_pkg is not None:
            return PublishingPackageTriggerResponse(
                publishing_package_id=existing_pkg.id,
                clip_id=clip.id,
                video_id=video.id,
                project_id=video.project_id,
                job_id=active_job.id,
                status=PublishingStatus(existing_pkg.status),
                mode="full",
                already_queued=True,
            )

        platforms = [p.value for p in payload.target_platforms]
        if existing_pkg is None:
            pkg = PublishingPackage(
                workspace_id=workspace_id,
                project_id=video.project_id,
                video_id=video.id,
                transcript_id=transcript.id,
                clip_id=clip.id,
                analysis_id=analysis.id if analysis is not None else None,
                status=PublishingStatus.QUEUED.value,
                approval_status=PublishingApprovalStatus.DRAFT.value,
                video_purpose=payload.video_purpose.value,
                target_platforms=platforms,
                tone=payload.tone.value,
                audience=payload.audience.strip() if payload.audience else None,
                provider=(self._settings.llm_provider or "gemini"),
                model="pending",
            )
            self._session.add(pkg)
            await self._session.flush()
        else:
            pkg = existing_pkg
            pkg.status = PublishingStatus.QUEUED.value
            pkg.video_purpose = payload.video_purpose.value
            pkg.target_platforms = platforms
            pkg.tone = payload.tone.value
            pkg.audience = payload.audience.strip() if payload.audience else None
            pkg.error_code = None
            pkg.error_message = None

        job = ProcessingJob(
            project_id=video.project_id,
            video_id=video.id,
            job_type="generate_publishing",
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
                message="Queued Phase 8 publishing package generation job.",
                detail_json={
                    "publishing_package_id": str(pkg.id),
                    "clip_id": str(clip.id),
                    "mode": "full",
                    "overwrite_user_edits": True,
                    "use_heuristic_fallback": payload.use_heuristic_fallback,
                },
            )
        )
        await self._session.commit()

        arq_payload = GeneratePublishingJobPayload(
            job_id=job.id,
            publishing_package_id=pkg.id,
            clip_id=clip.id,
            video_id=video.id,
            project_id=video.project_id,
            workspace_id=workspace_id,
            transcript_id=transcript.id,
            analysis_id=pkg.analysis_id,
            mode="full",
            video_purpose=pkg.video_purpose,
            target_platforms=list(pkg.target_platforms),
            tone=pkg.tone,
            audience=pkg.audience,
            instruction_note=payload.instruction_note,
            overwrite_user_edits=True,
            use_heuristic_fallback=payload.use_heuristic_fallback,
        )
        await self._dispatcher.enqueue_generate_publishing(arq_payload)
        return PublishingPackageTriggerResponse(
            publishing_package_id=pkg.id,
            clip_id=clip.id,
            video_id=video.id,
            project_id=video.project_id,
            job_id=job.id,
            status=PublishingStatus.QUEUED,
            mode="full",
            already_queued=False,
        )

    async def regenerate_publishing(
        self,
        clip_id: uuid.UUID,
        payload: RegeneratePublishingRequest,
    ) -> PublishingPackageTriggerResponse:
        clip, video, _, workspace_id = await self._require_owned_clip(clip_id)
        if clip.review_status != ClipReviewStatus.APPROVED.value:
            raise ConflictError(
                code="clip_not_approved",
                message="Only approved clip candidates (review_status='approved') can regenerate publishing copy.",
            )
        pkg = await self._require_latest_package(clip.id)
        transcript = await self._require_completed_transcript(video.id)

        edited = set(pkg.user_edited_sections or [])
        if payload.section == "all":
            if edited and not payload.overwrite_user_edits:
                raise ConflictError(
                    code="user_edits_conflict",
                    message=(
                        "Edited sections ("
                        + ", ".join(sorted(edited))
                        + ") would be overwritten. Pass overwrite_user_edits=true to confirm."
                    ),
                )
        elif payload.section in edited and not payload.overwrite_user_edits:
            raise ConflictError(
                code="user_edits_conflict",
                message=(
                    f"Section '{payload.section}' contains manual creator edits. "
                    "Pass overwrite_user_edits=true to confirm overwriting."
                ),
            )

        active_job = await self._get_active_publishing_job(video.id, clip.id)
        if active_job is not None:
            return PublishingPackageTriggerResponse(
                publishing_package_id=pkg.id,
                clip_id=clip.id,
                video_id=video.id,
                project_id=video.project_id,
                job_id=active_job.id,
                status=PublishingStatus(pkg.status),
                mode="full" if payload.section == "all" else "section",
                section_key=None if payload.section == "all" else payload.section,
                already_queued=True,
            )

        if payload.video_purpose is not None:
            pkg.video_purpose = payload.video_purpose.value
        if payload.target_platforms is not None:
            pkg.target_platforms = [p.value for p in payload.target_platforms]
        if payload.tone is not None:
            pkg.tone = payload.tone.value
        if payload.audience is not None:
            pkg.audience = payload.audience.strip() or None
        pkg.status = PublishingStatus.QUEUED.value
        pkg.error_code = None
        pkg.error_message = None

        mode: str = "full" if payload.section == "all" else "section"
        section_key = None if payload.section == "all" else payload.section

        job = ProcessingJob(
            project_id=video.project_id,
            video_id=video.id,
            job_type="generate_publishing",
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
                message=f"Queued publishing regeneration ({payload.section}).",
                detail_json={
                    "publishing_package_id": str(pkg.id),
                    "clip_id": str(clip.id),
                    "mode": mode,
                    "section_key": section_key,
                    "overwrite_user_edits": payload.overwrite_user_edits,
                    "use_heuristic_fallback": payload.use_heuristic_fallback,
                },
            )
        )
        await self._session.commit()

        arq_payload = GeneratePublishingJobPayload(
            job_id=job.id,
            publishing_package_id=pkg.id,
            clip_id=clip.id,
            video_id=video.id,
            project_id=video.project_id,
            workspace_id=workspace_id,
            transcript_id=transcript.id,
            analysis_id=pkg.analysis_id,
            mode=mode,
            section_key=section_key,
            video_purpose=pkg.video_purpose,
            target_platforms=list(pkg.target_platforms or ["youtube_shorts"]),
            tone=pkg.tone,
            audience=pkg.audience,
            instruction_note=payload.instruction_note,
            overwrite_user_edits=payload.overwrite_user_edits,
            use_heuristic_fallback=payload.use_heuristic_fallback,
        )
        await self._dispatcher.enqueue_generate_publishing(arq_payload)
        return PublishingPackageTriggerResponse(
            publishing_package_id=pkg.id,
            clip_id=clip.id,
            video_id=video.id,
            project_id=video.project_id,
            job_id=job.id,
            status=PublishingStatus.QUEUED,
            mode="full" if section_key is None else "section",
            section_key=section_key,
            already_queued=False,
        )

    async def get_latest_for_clip(self, clip_id: uuid.UUID) -> PublishingPackageResponse:
        clip, video, _, _ = await self._require_owned_clip(clip_id)
        pkg = await self._require_latest_package(clip.id)
        job = await self._get_latest_publishing_job(video.id, clip.id)
        return self._to_package_response(pkg, clip_title=clip.title_hint, job=job)

    async def list_project_packages(
        self,
        project_id: uuid.UUID,
        *,
        video_id: uuid.UUID | None = None,
        approval_status: PublishingApprovalStatus | None = None,
    ) -> PublishingPackageListResponse:
        project = await self._require_owned_project(project_id)
        stmt = (
            select(PublishingPackage)
            .where(PublishingPackage.project_id == project.id)
            .order_by(PublishingPackage.updated_at.desc())
        )
        if video_id is not None:
            stmt = stmt.where(PublishingPackage.video_id == video_id)
        if approval_status is not None:
            stmt = stmt.where(PublishingPackage.approval_status == approval_status.value)
        rows = list((await self._session.execute(stmt)).scalars().all())

        clip_ids = [row.clip_id for row in rows]
        clip_titles: dict[uuid.UUID, str] = {}
        if clip_ids:
            c_rows = (
                await self._session.execute(
                    select(ClipCandidate.id, ClipCandidate.title_hint).where(
                        ClipCandidate.id.in_(clip_ids)
                    )
                )
            ).all()
            clip_titles = {cid: str(title or "") for cid, title in c_rows}

        items = [
            self._to_package_response(row, clip_title=clip_titles.get(row.clip_id, ""), job=None)
            for row in rows
        ]
        approved_count = sum(
            1
            for item in items
            if item.approval_status == PublishingApprovalStatus.APPROVED
            and item.status == PublishingStatus.COMPLETED
        )
        return PublishingPackageListResponse(
            project_id=project.id,
            total=len(items),
            approved_count=approved_count,
            items=items,
        )

    async def list_revisions(self, clip_id: uuid.UUID) -> PublishingRevisionListResponse:
        clip, _, _, _ = await self._require_owned_clip(clip_id)
        pkg = await self._require_latest_package(clip.id)
        stmt = (
            select(PublishingRevision)
            .where(PublishingRevision.publishing_package_id == pkg.id)
            .order_by(PublishingRevision.revision_number.desc(), PublishingRevision.created_at.desc())
        )
        rows = list((await self._session.execute(stmt)).scalars().all())
        return PublishingRevisionListResponse(
            publishing_package_id=pkg.id,
            clip_id=clip.id,
            total=len(rows),
            items=[
                PublishingRevisionResponse(
                    id=r.id,
                    publishing_package_id=r.publishing_package_id,
                    revision_number=r.revision_number,
                    change_type=PublishingChangeType(r.change_type),
                    changed_sections=list(r.changed_sections or []),
                    snapshot=dict(r.snapshot or {}),
                    note=r.note,
                    created_at=r.created_at,
                )
                for r in rows
            ],
        )

    async def save_draft(
        self,
        clip_id: uuid.UUID,
        payload: UpdatePublishingDraftRequest,
    ) -> PublishingPackageResponse:
        clip, video, _, workspace_id = await self._require_owned_clip(clip_id)
        pkg = await self._require_latest_package(clip.id)
        source_corpus = await self._build_source_corpus(clip, pkg.analysis_id)

        changed_sections: list[str] = []
        raw_hooks = list(pkg.hooks or [])
        raw_titles = list(pkg.titles or [])
        raw_captions = dict(pkg.captions or {})
        raw_description = dict(pkg.description or {})
        raw_hashtags = dict(pkg.hashtags or {})
        raw_ctas = list(pkg.ctas or [])

        if payload.hooks is not None:
            raw_hooks = [item.model_dump(mode="json") for item in payload.hooks]
            changed_sections.append("hooks")
        if payload.titles is not None:
            raw_titles = [item.model_dump(mode="json") for item in payload.titles]
            changed_sections.append("titles")
        if payload.captions is not None:
            raw_captions = payload.captions.model_dump(mode="json")
            changed_sections.append("captions")
        if payload.description is not None:
            raw_description = payload.description.model_dump(mode="json")
            changed_sections.append("description")
        if payload.hashtags is not None:
            raw_hashtags = payload.hashtags.model_dump(mode="json")
            changed_sections.append("hashtags")
        if payload.ctas is not None:
            raw_ctas = [item.model_dump(mode="json") for item in payload.ctas]
            changed_sections.append("ctas")

        recomputed = validate_and_recompute_publishing_draft(
            hooks=raw_hooks,
            titles=raw_titles,
            captions=raw_captions,
            description=raw_description,
            hashtags=raw_hashtags,
            ctas=raw_ctas,
            target_platforms=list(pkg.target_platforms or ["youtube_shorts"]),
            source_corpus=source_corpus,
        )

        edited = list(pkg.user_edited_sections or [])
        for sec in changed_sections:
            if sec not in edited:
                edited.append(sec)

        pkg.hooks = recomputed["hooks"]
        pkg.titles = recomputed["titles"]
        pkg.captions = recomputed["captions"]
        pkg.description = recomputed["description"]
        pkg.hashtags = recomputed["hashtags"]
        pkg.ctas = recomputed["ctas"]
        pkg.validation_warnings = recomputed["validation_warnings"]
        pkg.user_edited_sections = edited
        pkg.is_edited = True
        pkg.approval_status = PublishingApprovalStatus.DRAFT.value
        pkg.approved_at = None
        pkg.warnings_acknowledged = False
        pkg.revision_number = int(pkg.revision_number or 1) + 1
        pkg.updated_at = datetime.now(timezone.utc)

        snapshot = self._snapshot_from_package(pkg)
        self._session.add(
            PublishingRevision(
                publishing_package_id=pkg.id,
                workspace_id=workspace_id,
                revision_number=pkg.revision_number,
                change_type=PublishingChangeType.USER_SAVED.value,
                changed_sections=changed_sections,
                snapshot=snapshot,
                note=payload.note or f"Creator saved draft ({', '.join(changed_sections)})",
            )
        )
        await self._session.commit()
        await self._session.refresh(pkg)
        job = await self._get_latest_publishing_job(video.id, clip.id)
        return self._to_package_response(pkg, clip_title=clip.title_hint, job=job)

    async def update_approval(
        self,
        clip_id: uuid.UUID,
        payload: ApprovePublishingRequest,
    ) -> PublishingPackageResponse:
        clip, video, _, workspace_id = await self._require_owned_clip(clip_id)
        pkg = await self._require_latest_package(clip.id)
        claim_flags = list((pkg.description or {}).get("unsupported_claim_flags") or [])

        now = datetime.now(timezone.utc)
        if payload.approval_status == PublishingApprovalStatus.APPROVED:
            if pkg.status != PublishingStatus.COMPLETED.value:
                raise ConflictError(
                    code="publishing_not_completed",
                    message="Publishing package must finish generating before approval.",
                )
            if claim_flags and not payload.acknowledge_warnings:
                raise ConflictError(
                    code="unacknowledged_claim_warnings",
                    message=(
                        "Package contains ungrounded numeric or claim warnings; "
                        "confirm acknowledge_warnings=true to approve."
                    ),
                )
            pkg.approval_status = PublishingApprovalStatus.APPROVED.value
            pkg.approved_at = now
            pkg.warnings_acknowledged = bool(payload.acknowledge_warnings or not claim_flags)
            change_type = PublishingChangeType.APPROVED.value
        else:
            pkg.approval_status = payload.approval_status.value
            pkg.approved_at = None
            pkg.warnings_acknowledged = False
            change_type = PublishingChangeType.USER_SAVED.value

        pkg.revision_number = int(pkg.revision_number or 1) + 1
        pkg.updated_at = now
        self._session.add(
            PublishingRevision(
                publishing_package_id=pkg.id,
                workspace_id=workspace_id,
                revision_number=pkg.revision_number,
                change_type=change_type,
                changed_sections=[],
                snapshot=self._snapshot_from_package(pkg),
                note=payload.note or f"Approval updated to {pkg.approval_status}",
            )
        )
        await self._session.commit()
        await self._session.refresh(pkg)
        job = await self._get_latest_publishing_job(video.id, clip.id)
        return self._to_package_response(pkg, clip_title=clip.title_hint, job=job)

    async def revert_package(
        self,
        clip_id: uuid.UUID,
        payload: RevertPublishingRequest,
    ) -> PublishingPackageResponse:
        clip, video, _, workspace_id = await self._require_owned_clip(clip_id)
        pkg = await self._require_latest_package(clip.id)

        if payload.target == "ai_baseline":
            source_snapshot = copy.deepcopy(pkg.ai_baseline_snapshot or {})
            if not source_snapshot:
                raise ConflictError(
                    code="ai_baseline_unavailable",
                    message="No AI baseline snapshot is stored for this publishing package.",
                )
            target_label = "AI baseline"
        else:
            rev_stmt = select(PublishingRevision).where(
                PublishingRevision.id == payload.revision_id,
                PublishingRevision.publishing_package_id == pkg.id,
            )
            rev = (await self._session.execute(rev_stmt)).scalar_one_or_none()
            if rev is None:
                raise NotFoundError(
                    code="publishing_revision_not_found",
                    message=f"Publishing revision '{payload.revision_id}' was not found.",
                )
            source_snapshot = copy.deepcopy(rev.snapshot or {})
            target_label = f"revision v{rev.revision_number}"

        sections_to_restore = (
            [payload.section] if payload.section is not None else list(_ALL_SECTION_KEYS)
        )
        raw_hooks = (
            source_snapshot.get("hooks", pkg.hooks) if "hooks" in sections_to_restore else pkg.hooks
        )
        raw_titles = (
            source_snapshot.get("titles", pkg.titles)
            if "titles" in sections_to_restore
            else pkg.titles
        )
        raw_captions = (
            source_snapshot.get("captions", pkg.captions)
            if "captions" in sections_to_restore
            else pkg.captions
        )
        raw_description = (
            source_snapshot.get("description", pkg.description)
            if "description" in sections_to_restore
            else pkg.description
        )
        raw_hashtags = (
            source_snapshot.get("hashtags", pkg.hashtags)
            if "hashtags" in sections_to_restore
            else pkg.hashtags
        )
        raw_ctas = (
            source_snapshot.get("ctas", pkg.ctas) if "ctas" in sections_to_restore else pkg.ctas
        )

        source_corpus = await self._build_source_corpus(clip, pkg.analysis_id)
        recomputed = validate_and_recompute_publishing_draft(
            hooks=list(raw_hooks or []),
            titles=list(raw_titles or []),
            captions=dict(raw_captions or {}),
            description=dict(raw_description or {}),
            hashtags=dict(raw_hashtags or {}),
            ctas=list(raw_ctas or []),
            target_platforms=list(pkg.target_platforms or ["youtube_shorts"]),
            source_corpus=source_corpus,
        )

        remaining_edits = [
            sec for sec in (pkg.user_edited_sections or []) if sec not in set(sections_to_restore)
        ]
        if payload.target == "revision":
            remaining_edits = list(dict.fromkeys(pkg.user_edited_sections or []))
        pkg.hooks = recomputed["hooks"]
        pkg.titles = recomputed["titles"]
        pkg.captions = recomputed["captions"]
        pkg.description = recomputed["description"]
        pkg.hashtags = recomputed["hashtags"]
        pkg.ctas = recomputed["ctas"]
        pkg.validation_warnings = recomputed["validation_warnings"]
        pkg.user_edited_sections = remaining_edits
        pkg.is_edited = len(remaining_edits) > 0
        pkg.approval_status = PublishingApprovalStatus.DRAFT.value
        pkg.approved_at = None
        pkg.warnings_acknowledged = False
        pkg.revision_number = int(pkg.revision_number or 1) + 1
        pkg.updated_at = datetime.now(timezone.utc)

        self._session.add(
            PublishingRevision(
                publishing_package_id=pkg.id,
                workspace_id=workspace_id,
                revision_number=pkg.revision_number,
                change_type=PublishingChangeType.REVERTED.value,
                changed_sections=sections_to_restore,
                snapshot=self._snapshot_from_package(pkg),
                note=payload.note or f"Reverted {', '.join(sections_to_restore)} to {target_label}",
            )
        )
        await self._session.commit()
        await self._session.refresh(pkg)
        job = await self._get_latest_publishing_job(video.id, clip.id)
        return self._to_package_response(pkg, clip_title=clip.title_hint, job=job)

    async def export_clip_package(
        self,
        clip_id: uuid.UUID,
        *,
        fmt: PublishingExportFormat,
    ) -> tuple[str, str, str]:
        clip, _, _, _ = await self._require_owned_clip(clip_id)
        pkg = await self._require_latest_package(clip.id)
        pkg_dict = self._package_to_export_dict(pkg, clip_title=clip.title_hint)
        return export_single_package(pkg_dict, fmt)

    async def export_project_bundle(
        self,
        project_id: uuid.UUID,
        *,
        fmt: PublishingExportFormat,
    ) -> tuple[str, str, str]:
        project = await self._require_owned_project(project_id)
        stmt = (
            select(PublishingPackage)
            .where(
                PublishingPackage.project_id == project.id,
                PublishingPackage.status == PublishingStatus.COMPLETED.value,
                PublishingPackage.approval_status == PublishingApprovalStatus.APPROVED.value,
            )
            .order_by(PublishingPackage.updated_at.desc())
        )
        rows = list((await self._session.execute(stmt)).scalars().all())
        if not rows:
            raise ConflictError(
                code="no_approved_publishing_packages",
                message="Approve at least one publishing package in this project before exporting the project bundle.",
            )

        clip_ids = [r.clip_id for r in rows]
        c_rows = (
            await self._session.execute(
                select(ClipCandidate.id, ClipCandidate.title_hint).where(ClipCandidate.id.in_(clip_ids))
            )
        ).all()
        clip_titles = {cid: str(title or "") for cid, title in c_rows}
        payloads = [
            self._package_to_export_dict(row, clip_title=clip_titles.get(row.clip_id, ""))
            for row in rows
        ]
        return export_project_bundle(project.title, payloads, fmt)

    async def get_clip_usage_summary(
        self, clip_id: uuid.UUID
    ) -> PublishingUsageSummaryResponse:
        clip, video, _, _ = await self._require_owned_clip(clip_id)
        pkg = await self._get_latest_package_row(clip.id)
        if pkg is None:
            return PublishingUsageSummaryResponse(
                project_id=video.project_id,
                clip_id=clip.id,
                publishing_package_id=None,
            )
        rows = list(
            (
                await self._session.execute(
                    select(LLMUsageRecord)
                    .where(LLMUsageRecord.publishing_package_id == pkg.id)
                    .order_by(LLMUsageRecord.created_at.asc())
                )
            )
            .scalars()
            .all()
        )
        return self._aggregate_usage(
            project_id=video.project_id,
            clip_id=clip.id,
            publishing_package_id=pkg.id,
            rows=rows,
        )

    async def get_project_usage_summary(
        self, project_id: uuid.UUID
    ) -> PublishingUsageSummaryResponse:
        project = await self._require_owned_project(project_id)
        pkg_ids = list(
            (
                await self._session.execute(
                    select(PublishingPackage.id).where(PublishingPackage.project_id == project.id)
                )
            )
            .scalars()
            .all()
        )
        if not pkg_ids:
            return PublishingUsageSummaryResponse(project_id=project.id)
        rows = list(
            (
                await self._session.execute(
                    select(LLMUsageRecord)
                    .where(LLMUsageRecord.publishing_package_id.in_(pkg_ids))
                    .order_by(LLMUsageRecord.created_at.asc())
                )
            )
            .scalars()
            .all()
        )
        return self._aggregate_usage(
            project_id=project.id,
            clip_id=None,
            publishing_package_id=None,
            rows=rows,
        )

    async def _require_owned_project(self, project_id: uuid.UUID) -> Project:
        _, workspace_id = await ProjectService(
            self._session, self._storage, tenant=self._tenant
        ).resolve_workspace_ids()
        proj = (
            await self._session.execute(
                select(Project).where(
                    Project.id == project_id,
                    Project.workspace_id == workspace_id,
                )
            )
        ).scalar_one_or_none()
        if proj is None:
            raise NotFoundError(
                code="project_not_found",
                message=f"Project '{project_id}' was not found.",
            )
        return proj

    async def _require_owned_clip(
        self, clip_id: uuid.UUID
    ) -> tuple[ClipCandidate, Video, Project, uuid.UUID]:
        _, workspace_id = await ProjectService(
            self._session, self._storage, tenant=self._tenant
        ).resolve_workspace_ids()
        clip = (
            await self._session.execute(
                select(ClipCandidate).where(
                    ClipCandidate.id == clip_id,
                    ClipCandidate.workspace_id == workspace_id,
                )
            )
        ).scalar_one_or_none()
        if clip is None:
            raise NotFoundError(
                code="clip_candidate_not_found",
                message=f"Clip candidate '{clip_id}' was not found.",
            )
        video = (
            await self._session.execute(select(Video).where(Video.id == clip.video_id))
        ).scalar_one_or_none()
        project = (
            await self._session.execute(select(Project).where(Project.id == clip.project_id))
        ).scalar_one_or_none()
        if video is None or project is None:
            raise NotFoundError(
                code="clip_parent_not_found",
                message="Parent video or project for clip candidate was not found.",
            )
        return clip, video, project, workspace_id

    async def _require_completed_transcript(self, video_id: uuid.UUID) -> Transcript:
        tr = (
            await self._session.execute(
                select(Transcript)
                .where(Transcript.video_id == video_id)
                .order_by(Transcript.created_at.desc())
                .limit(1)
            )
        ).scalar_one_or_none()
        if tr is None or tr.status != TranscriptStatus.COMPLETED.value:
            raise ConflictError(
                code="transcript_not_ready",
                message="A completed transcript is required before generating publishing content.",
            )
        return tr

    async def _get_latest_completed_analysis(self, video_id: uuid.UUID) -> ContentAnalysis | None:
        return (
            await self._session.execute(
                select(ContentAnalysis)
                .where(
                    ContentAnalysis.video_id == video_id,
                    ContentAnalysis.status == AnalysisStatus.COMPLETED.value,
                )
                .order_by(ContentAnalysis.created_at.desc())
                .limit(1)
            )
        ).scalar_one_or_none()

    async def _get_latest_package_row(self, clip_id: uuid.UUID) -> PublishingPackage | None:
        return (
            await self._session.execute(
                select(PublishingPackage)
                .where(PublishingPackage.clip_id == clip_id)
                .order_by(PublishingPackage.created_at.desc())
                .limit(1)
            )
        ).scalar_one_or_none()

    async def _require_latest_package(self, clip_id: uuid.UUID) -> PublishingPackage:
        pkg = await self._get_latest_package_row(clip_id)
        if pkg is None:
            raise NotFoundError(
                code="publishing_package_not_found",
                message=f"No publishing package found for clip '{clip_id}'.",
            )
        return pkg

    async def _find_clip_publishing_job_ids(
        self, video_id: uuid.UUID, clip_id: uuid.UUID
    ) -> list[uuid.UUID]:
        events = list(
            (
                await self._session.execute(
                    select(JobEvent)
                    .where(JobEvent.video_id == video_id)
                    .order_by(JobEvent.created_at.desc())
                )
            )
            .scalars()
            .all()
        )
        target_clip = str(clip_id)
        matched_ids: list[uuid.UUID] = []
        for ev in events:
            detail = ev.detail_json or {}
            if str(detail.get("clip_id") or "") == target_clip and ev.job_id not in matched_ids:
                matched_ids.append(ev.job_id)
        return matched_ids

    async def _get_active_publishing_job(
        self, video_id: uuid.UUID, clip_id: uuid.UUID
    ) -> ProcessingJob | None:
        clip_job_ids = await self._find_clip_publishing_job_ids(video_id, clip_id)
        if not clip_job_ids:
            return None
        jobs = list(
            (
                await self._session.execute(
                    select(ProcessingJob)
                    .where(
                        ProcessingJob.id.in_(clip_job_ids),
                        ProcessingJob.video_id == video_id,
                        ProcessingJob.job_type == "generate_publishing",
                        ProcessingJob.status.in_(_ACTIVE_JOB_STATUSES),
                    )
                    .order_by(ProcessingJob.created_at.desc())
                )
            )
            .scalars()
            .all()
        )
        return jobs[0] if jobs else None

    async def _get_latest_publishing_job(
        self, video_id: uuid.UUID, clip_id: uuid.UUID
    ) -> ProcessingJob | None:
        clip_job_ids = await self._find_clip_publishing_job_ids(video_id, clip_id)
        if not clip_job_ids:
            return None
        return (
            await self._session.execute(
                select(ProcessingJob)
                .where(
                    ProcessingJob.id.in_(clip_job_ids),
                    ProcessingJob.video_id == video_id,
                    ProcessingJob.job_type == "generate_publishing",
                )
                .order_by(ProcessingJob.created_at.desc())
                .limit(1)
            )
        ).scalar_one_or_none()

    async def _build_source_corpus(
        self, clip: ClipCandidate, analysis_id: uuid.UUID | None
    ) -> str:
        seg_texts: list[str] = []
        if clip.segment_ids:
            seg_rows = (
                await self._session.execute(
                    select(TranscriptSegment.id, TranscriptSegment.text).where(
                        TranscriptSegment.transcript_id.in_(
                            select(Transcript.id).where(Transcript.video_id == clip.video_id)
                        )
                    )
                )
            ).all()
            wanted = set(str(s) for s in clip.segment_ids)
            seg_texts = [str(txt) for sid, txt in seg_rows if str(sid) in wanted]
        analysis_summary = ""
        if analysis_id is not None:
            an = (
                await self._session.execute(
                    select(ContentAnalysis.overall_summary).where(ContentAnalysis.id == analysis_id)
                )
            ).scalar_one_or_none()
            if an:
                analysis_summary = str(an)
        return "\n".join(
            part
            for part in (
                " ".join(seg_texts),
                clip.transcript_excerpt or "",
                clip.opening_hook_excerpt or "",
                clip.title_hint or "",
                analysis_summary,
            )
            if part
        )

    @staticmethod
    def _snapshot_from_package(pkg: PublishingPackage) -> dict[str, object]:
        return {
            "hooks": list(pkg.hooks or []),
            "titles": list(pkg.titles or []),
            "captions": dict(pkg.captions or {}),
            "description": dict(pkg.description or {}),
            "hashtags": dict(pkg.hashtags or {}),
            "ctas": list(pkg.ctas or []),
            "validation_warnings": list(pkg.validation_warnings or []),
        }

    @staticmethod
    def _package_to_export_dict(
        pkg: PublishingPackage, *, clip_title: str
    ) -> dict[str, object]:
        return {
            "publishing_package_id": str(pkg.id),
            "clip_id": str(pkg.clip_id),
            "clip_title": clip_title,
            "approval_status": pkg.approval_status,
            "video_purpose": pkg.video_purpose,
            "target_platforms": list(pkg.target_platforms or []),
            "tone": pkg.tone,
            "audience": pkg.audience,
            "provider": pkg.provider,
            "model": pkg.model,
            "prompt_version": pkg.prompt_version,
            "schema_version": pkg.schema_version,
            "revision_number": pkg.revision_number,
            "hooks": list(pkg.hooks or []),
            "titles": list(pkg.titles or []),
            "captions": dict(pkg.captions or {}),
            "description": dict(pkg.description or {}),
            "hashtags": dict(pkg.hashtags or {}),
            "ctas": list(pkg.ctas or []),
            "validation_warnings": list(pkg.validation_warnings or []),
        }

    @staticmethod
    def _to_package_response(
        pkg: PublishingPackage,
        *,
        clip_title: str,
        job: ProcessingJob | None,
    ) -> PublishingPackageResponse:
        hooks = [HookOptionSchema.model_validate(item) for item in (pkg.hooks or [])]
        titles = [TitleOptionSchema.model_validate(item) for item in (pkg.titles or [])]
        captions = (
            CaptionSetSchema.model_validate(pkg.captions)
            if pkg.captions and "short" in pkg.captions
            else None
        )
        description = (
            DescriptionDraftSchema.model_validate(pkg.description)
            if pkg.description and "text" in pkg.description
            else None
        )
        hashtags = (
            HashtagSetSchema.model_validate(pkg.hashtags)
            if pkg.hashtags is not None and ("tags" in pkg.hashtags or pkg.hashtags == {})
            else None
        )
        ctas = [CTAOptionSchema.model_validate(item) for item in (pkg.ctas or [])]
        claim_flags = list((pkg.description or {}).get("unsupported_claim_flags") or [])

        return PublishingPackageResponse(
            id=pkg.id,
            workspace_id=pkg.workspace_id,
            project_id=pkg.project_id,
            video_id=pkg.video_id,
            transcript_id=pkg.transcript_id,
            clip_id=pkg.clip_id,
            clip_title=clip_title,
            analysis_id=pkg.analysis_id,
            status=PublishingStatus(pkg.status),
            approval_status=PublishingApprovalStatus(pkg.approval_status),
            approved_at=pkg.approved_at,
            warnings_acknowledged=bool(pkg.warnings_acknowledged),
            video_purpose=PublishingVideoPurpose(pkg.video_purpose),
            target_platforms=list(pkg.target_platforms or []),
            tone=PublishingTone(pkg.tone),
            audience=pkg.audience,
            provider=pkg.provider,
            model=pkg.model,
            prompt_version=pkg.prompt_version,
            schema_version=pkg.schema_version,
            revision_number=int(pkg.revision_number or 1),
            hooks=hooks,
            titles=titles,
            captions=captions,
            description=description,
            hashtags=hashtags,
            ctas=ctas,
            user_edited_sections=list(pkg.user_edited_sections or []),
            validation_warnings=list(pkg.validation_warnings or []),
            unsupported_claim_flags=claim_flags,
            is_edited=bool(pkg.is_edited),
            ai_baseline_available=bool(pkg.ai_baseline_snapshot),
            error_code=pkg.error_code,
            error_message=pkg.error_message,
            job_id=job.id if job is not None else None,
            job_status=PipelineJobStatus(job.status) if job is not None else None,
            job_stage=job.stage if job is not None else None,
            job_percent=job.percent if job is not None else None,
            created_at=pkg.created_at,
            updated_at=pkg.updated_at,
        )

    @staticmethod
    def _aggregate_usage(
        *,
        project_id: uuid.UUID,
        clip_id: uuid.UUID | None,
        publishing_package_id: uuid.UUID | None,
        rows: list[LLMUsageRecord],
    ) -> PublishingUsageSummaryResponse:
        total_in = 0
        total_out = 0
        total_cost = Decimal("0.00000000")
        by_stage_map: dict[str, dict[str, object]] = {}
        records: list[LLMUsageRecordResponse] = []

        for row in rows:
            cost = Decimal(str(row.estimated_cost_usd or "0"))
            total_in += int(row.input_tokens or 0)
            total_out += int(row.output_tokens or 0)
            total_cost += cost
            bucket = by_stage_map.setdefault(
                row.stage,
                {
                    "stage": row.stage,
                    "call_count": 0,
                    "input_tokens": 0,
                    "output_tokens": 0,
                    "estimated_cost_usd": Decimal("0.00000000"),
                },
            )
            bucket["call_count"] = int(bucket["call_count"]) + 1
            bucket["input_tokens"] = int(bucket["input_tokens"]) + int(row.input_tokens or 0)
            bucket["output_tokens"] = int(bucket["output_tokens"]) + int(row.output_tokens or 0)
            bucket["estimated_cost_usd"] = Decimal(str(bucket["estimated_cost_usd"])) + cost
            records.append(
                LLMUsageRecordResponse(
                    id=row.id,
                    stage=row.stage,
                    provider=row.provider,
                    model=row.model,
                    input_tokens=int(row.input_tokens or 0),
                    output_tokens=int(row.output_tokens or 0),
                    estimated_cost_usd=cost,
                    latency_ms=int(row.latency_ms or 0),
                    status=row.status,
                    error_code=row.error_code,
                    created_at=row.created_at,
                )
            )

        return PublishingUsageSummaryResponse(
            project_id=project_id,
            clip_id=clip_id,
            publishing_package_id=publishing_package_id,
            call_count=len(rows),
            total_input_tokens=total_in,
            total_output_tokens=total_out,
            total_estimated_cost_usd=total_cost,
            by_stage=[
                LLMUsageStageBreakdownResponse(
                    stage=str(b["stage"]),
                    call_count=int(b["call_count"]),
                    input_tokens=int(b["input_tokens"]),
                    output_tokens=int(b["output_tokens"]),
                    estimated_cost_usd=Decimal(str(b["estimated_cost_usd"])),
                )
                for b in by_stage_map.values()
            ],
            records=records,
        )
