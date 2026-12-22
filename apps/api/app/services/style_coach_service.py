from __future__ import annotations

from collections.abc import AsyncIterator
from datetime import datetime, timezone
from decimal import Decimal
import hashlib
import re
from typing import TYPE_CHECKING
import uuid

from fastapi import status as http_status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload
from sqlalchemy.orm.attributes import flag_modified

from app.api.v1.style_coach_schemas import (
    GenerateTemplateFromBlueprintResponse,
    StyleBlueprintCreateRequest,
    StyleBlueprintListResponse,
    StyleBlueprintResponse,
    StyleBlueprintUpdateRequest,
    StyleCoachingActionUpdateRequest,
    StyleCoachingReportListResponse,
    StyleCoachingReportResponse,
    StyleCoachingTriggerRequest,
    StyleCoachingTriggerResponse,
    StyleExtractTriggerRequest,
    StyleExtractTriggerResponse,
    StyleReferenceVideoResponse,
    StyleUsageRecordItemResponse,
    StyleUsageSummaryResponse,
)
from app.core.exceptions import (
    AppError,
    ConflictError,
    NotFoundError,
    PayloadTooLargeError,
)
from app.domain.ingestion import (
    ExportAspectRatio,
    ExportBackgroundStyle,
    ExportLogoPlacement,
    PipelineJobStatus,
    StyleBlueprintStatus,
    StyleCoachingStatus,
    StyleReferenceVideoStatus,
    TranscriptStatus,
)
from app.domain.jobs import (
    ExtractStyleBlueprintJobPayload,
    GenerateStyleCoachingJobPayload,
    JobDispatcher,
)
from app.domain.tenant import TenantContext
from app.domain.validation import (
    UploadValidationError,
    validate_declared_upload,
    validate_video_magic_bytes,
)
from app.infrastructure.db.models import (
    ExportTemplate,
    JobEvent,
    LLMUsageRecord,
    ProcessingJob,
    Project,
    SecurityAuditLog,
    StyleBlueprint,
    StyleCoachingReport,
    StyleReferenceVideo,
    Transcript,
    Video,
)
from app.infrastructure.storage.base import StorageBackend
from app.infrastructure.storage.keys import generate_style_reference_storage_key
from app.security.tenant_storage import assert_storage_key_belongs_to_workspace
from app.services.malware_scan import (
    MalwareDetectedError,
    MalwareScanner,
    MalwareScannerUnavailableError,
    NoOpDevMalwareScanner,
)
from app.services.quotas import QuotaService

if TYPE_CHECKING:
    from app.core.config import Settings

MAX_REFERENCES_PER_BLUEPRINT = 5
MAX_STYLE_REFERENCE_BYTES = 500 * 1024 * 1024
_ALLOWED_TEMPLATE_FONTS = frozenset(
    {"DejaVu Sans", "Liberation Sans", "Noto Sans", "Arial", "Inter"}
)
_HEX_COLOR_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")
_ACTIVE_COACHING_STATUSES = frozenset(
    {
        StyleCoachingStatus.QUEUED.value,
        StyleCoachingStatus.PROCESSING.value,
        StyleCoachingStatus.RETRYING.value,
    }
)


def _to_reference_response(ref: StyleReferenceVideo) -> StyleReferenceVideoResponse:
    return StyleReferenceVideoResponse(
        id=ref.id,
        workspace_id=ref.workspace_id,
        blueprint_id=ref.blueprint_id,
        original_filename=ref.original_filename,
        storage_key=ref.storage_key,
        is_source_deleted=ref.is_source_deleted,
        sha256=ref.sha256,
        file_size_bytes=ref.file_size_bytes,
        duration_ms=ref.duration_ms,
        width=ref.width,
        height=ref.height,
        fps=ref.fps,
        has_audio=ref.has_audio,
        status=StyleReferenceVideoStatus(ref.status),
        extracted_metrics=dict(ref.extracted_metrics or {}),
        error_code=ref.error_code,
        created_at=ref.created_at,
        updated_at=ref.updated_at,
    )


def _to_blueprint_response(
    bp: StyleBlueprint,
    *,
    references: list[StyleReferenceVideo] | None = None,
) -> StyleBlueprintResponse:
    ref_items = references if references is not None else list(bp.references or [])
    return StyleBlueprintResponse(
        id=bp.id,
        workspace_id=bp.workspace_id,
        created_by_user_id=bp.created_by_user_id,
        name=bp.name,
        description=bp.description,
        creator_label=bp.creator_label,
        status=StyleBlueprintStatus(bp.status),
        inspiration_attestation_accepted=bp.inspiration_attestation_accepted,
        auto_delete_references_after_extract=bp.auto_delete_references_after_extract,
        reference_count=bp.reference_count,
        quantitative_profile=dict(bp.quantitative_profile or {}),
        narrative_profile=dict(bp.narrative_profile or {}),
        generated_export_template_id=bp.generated_export_template_id,
        provider=bp.provider,
        model=bp.model,
        prompt_version=bp.prompt_version,
        schema_version=bp.schema_version,
        limitations_disclosure=bp.limitations_disclosure,
        validation_warnings=list(bp.validation_warnings or []),
        error_code=bp.error_code,
        references=[_to_reference_response(r) for r in ref_items],
        created_at=bp.created_at,
        updated_at=bp.updated_at,
    )


def _to_report_response(report: StyleCoachingReport) -> StyleCoachingReportResponse:
    return StyleCoachingReportResponse(
        id=report.id,
        workspace_id=report.workspace_id,
        project_id=report.project_id,
        video_id=report.video_id,
        transcript_id=report.transcript_id,
        blueprint_id=report.blueprint_id,
        created_by_user_id=report.created_by_user_id,
        status=StyleCoachingStatus(report.status),
        user_video_metrics=dict(report.user_video_metrics or {}),
        gap_analysis=list(report.gap_analysis or []),
        alignment_score=report.alignment_score,
        dimension_scores=dict(report.dimension_scores or {}),
        timestamped_actions=list(report.timestamped_actions or []),
        phase_handoff_presets=dict(report.phase_handoff_presets or {}),
        generated_export_template_id=report.generated_export_template_id,
        provider=report.provider,
        model=report.model,
        prompt_version=report.prompt_version,
        schema_version=report.schema_version,
        limitations_disclosure=report.limitations_disclosure or "",
        validation_warnings=list(report.validation_warnings or []),
        error_code=report.error_code,
        created_at=report.created_at,
        updated_at=report.updated_at,
    )


def _safe_hex_color(raw: object, default: str) -> str:
    val = str(raw or "").strip().upper()
    return val if _HEX_COLOR_RE.match(val) else default


class StyleCoachService:
    """Tenant-isolated service for Phase 11.5 style blueprints, reference ingestion, and coaching."""

    def __init__(
        self,
        session: AsyncSession,
        storage: StorageBackend,
        dispatcher: JobDispatcher,
        settings: Settings,
        tenant: TenantContext,
        malware_scanner: MalwareScanner | None = None,
    ) -> None:
        self._session = session
        self._storage = storage
        self._dispatcher = dispatcher
        self._settings = settings
        self._tenant = tenant
        self._malware_scanner = malware_scanner or NoOpDevMalwareScanner()

    async def _require_blueprint(self, blueprint_id: uuid.UUID) -> StyleBlueprint:
        stmt = (
            select(StyleBlueprint)
            .options(selectinload(StyleBlueprint.references))
            .where(
                StyleBlueprint.id == blueprint_id,
                StyleBlueprint.workspace_id == self._tenant.workspace_id,
            )
        )
        bp = (await self._session.execute(stmt)).scalar_one_or_none()
        if bp is None:
            raise NotFoundError(
                code="style_blueprint_not_found",
                message="Style blueprint not found in this workspace.",
            )
        return bp

    async def create_blueprint(
        self, payload: StyleBlueprintCreateRequest
    ) -> StyleBlueprintResponse:
        if not payload.inspiration_attestation_accepted:
            raise AppError(
                code="attestation_required",
                message="You must accept the structural pacing & editing inspiration attestation before creating a blueprint.",
                status_code=http_status.HTTP_422_UNPROCESSABLE_ENTITY,
            )

        bp = StyleBlueprint(
            workspace_id=self._tenant.workspace_id,
            created_by_user_id=self._tenant.user_id,
            name=payload.name,
            description=payload.description.strip() if payload.description else None,
            creator_label=payload.creator_label.strip() if payload.creator_label else None,
            status=StyleBlueprintStatus.DRAFT.value,
            inspiration_attestation_accepted=True,
            auto_delete_references_after_extract=payload.auto_delete_references_after_extract,
            reference_count=0,
            quantitative_profile={},
            narrative_profile={},
            validation_warnings=[],
            limitations_disclosure=(
                "Scope disclosure (v1): Coaches structural pacing, cut rhythm, dead air, speaking cadence, "
                "hook timing, loudness, narrative structure, and subtitle styling."
            ),
        )
        self._session.add(bp)
        await self._session.commit()
        await self._session.refresh(bp)
        return _to_blueprint_response(bp, references=[])

    async def list_blueprints(self) -> StyleBlueprintListResponse:
        stmt = (
            select(StyleBlueprint)
            .options(selectinload(StyleBlueprint.references))
            .where(StyleBlueprint.workspace_id == self._tenant.workspace_id)
            .order_by(StyleBlueprint.created_at.desc())
        )
        rows = list((await self._session.execute(stmt)).scalars().all())
        return StyleBlueprintListResponse(
            total=len(rows),
            items=[_to_blueprint_response(bp) for bp in rows],
        )

    async def get_blueprint(self, blueprint_id: uuid.UUID) -> StyleBlueprintResponse:
        bp = await self._require_blueprint(blueprint_id)
        return _to_blueprint_response(bp)

    async def update_blueprint(
        self,
        blueprint_id: uuid.UUID,
        payload: StyleBlueprintUpdateRequest,
    ) -> StyleBlueprintResponse:
        bp = await self._require_blueprint(blueprint_id)
        if payload.name is not None:
            bp.name = " ".join(payload.name.strip().split())
        if payload.description is not None:
            bp.description = payload.description.strip() or None
        if payload.creator_label is not None:
            bp.creator_label = payload.creator_label.strip() or None
        if payload.auto_delete_references_after_extract is not None:
            bp.auto_delete_references_after_extract = payload.auto_delete_references_after_extract
        if payload.status is not None:
            if payload.status not in {StyleBlueprintStatus.DRAFT, StyleBlueprintStatus.ARCHIVED}:
                raise AppError(
                    code="invalid_blueprint_status",
                    message="Blueprint status can only be manually toggled between draft and archived.",
                    status_code=http_status.HTTP_422_UNPROCESSABLE_ENTITY,
                )
            bp.status = payload.status.value
        await self._session.commit()
        await self._session.refresh(bp)
        return _to_blueprint_response(bp)

    async def delete_blueprint(self, blueprint_id: uuid.UUID) -> None:
        bp = await self._require_blueprint(blueprint_id)
        quotas = QuotaService(self._session)
        released_bytes = 0
        for ref in list(bp.references or []):
            if not ref.is_source_deleted and ref.storage_key:
                assert_storage_key_belongs_to_workspace(
                    ref.storage_key,
                    self._tenant.workspace_id,
                    allow_legacy_prefixes=False,
                )
                await self._storage.delete(ref.storage_key)
                released_bytes += int(ref.file_size_bytes or 0)
        if released_bytes > 0:
            await quotas.release_storage_bytes(self._tenant.workspace_id, released_bytes)
        await self._session.delete(bp)
        await self._session.commit()

    async def upload_reference_video(
        self,
        blueprint_id: uuid.UUID,
        *,
        filename: str,
        content_type: str | None,
        declared_size_bytes: int | None,
        chunks: AsyncIterator[bytes],
    ) -> StyleReferenceVideoResponse:
        bp = await self._require_blueprint(blueprint_id)
        if len(bp.references) >= MAX_REFERENCES_PER_BLUEPRINT:
            raise AppError(
                code="max_references_exceeded",
                message=f"A style blueprint supports at most {MAX_REFERENCES_PER_BLUEPRINT} reference videos.",
                status_code=http_status.HTTP_422_UNPROCESSABLE_ENTITY,
            )

        max_bytes = min(int(self._settings.max_upload_bytes), MAX_STYLE_REFERENCE_BYTES)
        try:
            ext, mime = validate_declared_upload(
                filename=filename,
                content_type=content_type,
                declared_size_bytes=declared_size_bytes,
                max_upload_bytes=max_bytes,
            )
        except UploadValidationError as exc:
            raise AppError(
                code=exc.code, message=exc.message, status_code=exc.status_code
            ) from exc

        quotas = QuotaService(self._session)
        await quotas.check_storage_capacity(self._tenant.workspace_id, declared_size_bytes or 0)

        ref_id = uuid.uuid4()
        storage_key = generate_style_reference_storage_key(
            self._tenant.workspace_id, bp.id, ref_id, ext
        )
        assert_storage_key_belongs_to_workspace(
            storage_key, self._tenant.workspace_id, allow_legacy_prefixes=False
        )

        header_buf = bytearray()
        header_checked = False
        scan_buf = bytearray()
        scan_cap = 1024 * 1024
        hasher = hashlib.sha256()
        total_bytes = 0

        async def _validated_chunks() -> AsyncIterator[bytes]:
            nonlocal header_checked, total_bytes
            async for chunk in chunks:
                if not chunk:
                    continue
                total_bytes += len(chunk)
                if total_bytes > max_bytes:
                    raise PayloadTooLargeError(
                        f"Reference video exceeded max size limit of {max_bytes} bytes."
                    )
                if not header_checked:
                    header_buf.extend(chunk[: 64 - len(header_buf)])
                    if len(header_buf) >= 12:
                        validate_video_magic_bytes(bytes(header_buf), ext)
                        header_checked = True
                if len(scan_buf) < scan_cap:
                    scan_buf.extend(chunk[: scan_cap - len(scan_buf)])
                hasher.update(chunk)
                yield chunk

            if total_bytes <= 0:
                raise UploadValidationError(
                    code="empty_upload",
                    message="Reference upload contains 0 bytes.",
                    status_code=http_status.HTTP_422_UNPROCESSABLE_ENTITY,
                )
            if not header_checked:
                validate_video_magic_bytes(bytes(header_buf), ext)

        try:
            await self._storage.put_stream(storage_key, _validated_chunks(), content_type=mime)
        except UploadValidationError as exc:
            await self._storage.delete(storage_key)
            raise AppError(
                code=exc.code, message=exc.message, status_code=exc.status_code
            ) from exc
        except AppError:
            await self._storage.delete(storage_key)
            raise

        try:
            await self._malware_scanner.scan_bytes(bytes(scan_buf), filename=filename)
        except MalwareDetectedError as exc:
            await self._storage.delete(storage_key)
            self._session.add(
                SecurityAuditLog(
                    workspace_id=self._tenant.workspace_id,
                    actor_user_id=self._tenant.user_id,
                    action="style_reference.malware_detected",
                    target_type="style_blueprint",
                    target_id=str(bp.id),
                    metadata_json={"signature": exc.signature, "filename": filename[:120]},
                )
            )
            await self._session.commit()
            raise AppError(
                code="malware_detected",
                message="Uploaded style reference video failed malware security scanning.",
                status_code=http_status.HTTP_422_UNPROCESSABLE_ENTITY,
            ) from exc
        except MalwareScannerUnavailableError as exc:
            if not getattr(self._settings, "allow_unscanned_uploads_in_prod", False) and str(
                getattr(self._settings, "env", "development")
            ) in {"staging", "production"}:
                await self._storage.delete(storage_key)
                raise AppError(
                    code="malware_scanner_unavailable",
                    message="Security malware scanner is temporarily unavailable.",
                    status_code=http_status.HTTP_503_SERVICE_UNAVAILABLE,
                ) from exc

        digest = hasher.hexdigest()
        dup_stmt = select(StyleReferenceVideo).where(
            StyleReferenceVideo.blueprint_id == bp.id,
            StyleReferenceVideo.sha256 == digest,
        )
        duplicate = (await self._session.execute(dup_stmt)).scalar_one_or_none()
        if duplicate is not None:
            await self._storage.delete(storage_key)
            raise ConflictError(
                code="duplicate_reference_video",
                message="An identical reference video (matching SHA-256) is already attached to this blueprint.",
                details={"existing_reference_id": str(duplicate.id), "sha256": digest},
            )

        await quotas.check_storage_capacity(self._tenant.workspace_id, total_bytes)
        await quotas.reserve_storage_bytes(self._tenant.workspace_id, total_bytes)

        ref = StyleReferenceVideo(
            id=ref_id,
            workspace_id=self._tenant.workspace_id,
            blueprint_id=bp.id,
            original_filename=filename.strip()[:255] or f"reference{ext}",
            storage_key=storage_key,
            is_source_deleted=False,
            sha256=digest,
            file_size_bytes=total_bytes,
            status=StyleReferenceVideoStatus.UPLOADED.value,
        )
        self._session.add(ref)
        bp.reference_count = len(bp.references) + 1
        await self._session.commit()
        await self._session.refresh(ref)
        return _to_reference_response(ref)

    async def delete_reference_video(
        self, blueprint_id: uuid.UUID, reference_id: uuid.UUID
    ) -> None:
        bp = await self._require_blueprint(blueprint_id)
        stmt = select(StyleReferenceVideo).where(
            StyleReferenceVideo.id == reference_id,
            StyleReferenceVideo.blueprint_id == bp.id,
            StyleReferenceVideo.workspace_id == self._tenant.workspace_id,
        )
        ref = (await self._session.execute(stmt)).scalar_one_or_none()
        if ref is None:
            raise NotFoundError(
                code="style_reference_not_found",
                message="Style reference video not found in this blueprint.",
            )
        if not ref.is_source_deleted and ref.storage_key:
            assert_storage_key_belongs_to_workspace(
                ref.storage_key,
                self._tenant.workspace_id,
                allow_legacy_prefixes=False,
            )
            await self._storage.delete(ref.storage_key)
            await QuotaService(self._session).release_storage_bytes(
                self._tenant.workspace_id, int(ref.file_size_bytes or 0)
            )
        await self._session.delete(ref)
        bp.reference_count = max(0, len([r for r in bp.references if r.id != ref.id]))
        await self._session.commit()

    async def trigger_extraction(
        self,
        blueprint_id: uuid.UUID,
        payload: StyleExtractTriggerRequest,
    ) -> StyleExtractTriggerResponse:
        bp = await self._require_blueprint(blueprint_id)
        if bp.status in {
            StyleBlueprintStatus.QUEUED.value,
            StyleBlueprintStatus.PROCESSING.value,
        }:
            return StyleExtractTriggerResponse(
                blueprint_id=bp.id,
                status=StyleBlueprintStatus(bp.status),
                arq_job_id=f"style-bp-{bp.id}",
                already_active=True,
            )

        active_refs = [
            r for r in bp.references if not r.is_source_deleted and r.storage_key
        ]
        if not active_refs:
            raise AppError(
                code="no_reference_videos",
                message="Upload at least one reference video before extracting a style blueprint.",
                status_code=http_status.HTTP_422_UNPROCESSABLE_ENTITY,
            )

        if not payload.use_heuristic_fallback:
            await QuotaService(self._session).check_llm_budget(self._tenant.workspace_id)

        bp.status = StyleBlueprintStatus.QUEUED.value
        bp.error_code = None
        for r in active_refs:
            r.status = StyleReferenceVideoStatus.QUEUED.value
        await self._session.commit()

        dispatched = await self._dispatcher.enqueue_extract_style_blueprint(
            ExtractStyleBlueprintJobPayload(
                blueprint_id=bp.id,
                workspace_id=self._tenant.workspace_id,
                use_heuristic_fallback=payload.use_heuristic_fallback,
            )
        )
        return StyleExtractTriggerResponse(
            blueprint_id=bp.id,
            status=StyleBlueprintStatus.QUEUED,
            arq_job_id=dispatched.job_id,
            already_active=False,
        )

    async def generate_export_template(
        self, blueprint_id: uuid.UUID
    ) -> GenerateTemplateFromBlueprintResponse:
        bp = await self._require_blueprint(blueprint_id)
        if bp.status != StyleBlueprintStatus.READY.value:
            raise AppError(
                code="blueprint_not_ready",
                message="Style blueprint must finish extraction before generating an export template.",
                status_code=http_status.HTTP_422_UNPROCESSABLE_ENTITY,
            )

        q_prof = dict(bp.quantitative_profile or {})
        n_prof = dict(bp.narrative_profile or {})
        aspect = str(q_prof.get("dominant_aspect_ratio") or ExportAspectRatio.VERTICAL_9_16.value)
        if aspect not in {
            ExportAspectRatio.VERTICAL_9_16.value,
            ExportAspectRatio.LANDSCAPE_16_9.value,
            ExportAspectRatio.SQUARE_1_1.value,
        }:
            aspect = ExportAspectRatio.VERTICAL_9_16.value

        hints = n_prof.get("caption_style_hints")
        hints_dict = dict(hints) if isinstance(hints, dict) else {}
        font_family = str(hints_dict.get("suggested_font_family") or "DejaVu Sans").strip()
        if font_family not in _ALLOWED_TEMPLATE_FONTS:
            font_family = "DejaVu Sans"
        primary_color = _safe_hex_color(hints_dict.get("suggested_primary_color"), "#FFFFFF")
        outline_color = _safe_hex_color(hints_dict.get("suggested_outline_color"), "#000000")
        alignment = str(hints_dict.get("preferred_alignment") or "bottom")
        if alignment not in {"bottom", "middle", "top"}:
            alignment = "bottom"
        density = str(hints_dict.get("density") or "punchy")
        max_chars = int(hints_dict.get("max_chars_per_line") or 26)
        max_chars = max(14, min(60, max_chars))

        caption_style = {
            "font_family": font_family,
            "font_size": 56 if density == "punchy" else 48,
            "bold": density != "compact",
            "uppercase": bool(hints_dict.get("uppercase", False)),
            "primary_color": primary_color,
            "outline_color": outline_color,
            "back_color": "#09090B",
            "outline_width": 3,
            "shadow": 1,
            "alignment": alignment,
            "margin_v": 140 if aspect == ExportAspectRatio.VERTICAL_9_16.value else 90,
            "max_chars_per_line": max_chars,
            "max_lines": 2,
        }
        has_loudness = q_prof.get("integrated_lufs") is not None
        tpl_name = f"{bp.name[:96]} Preset"[:120]

        template = ExportTemplate(
            workspace_id=self._tenant.workspace_id,
            is_system=False,
            name=tpl_name,
            description=(
                f"Generated from Phase 11.5 blueprint '{bp.name[:60]}' ({aspect} target)."
            )[:500],
            aspect_ratio=aspect,
            background_style=ExportBackgroundStyle.CROP_FILL.value,
            background_color="#09090B",
            caption_style=caption_style,
            logo_placement=ExportLogoPlacement.NONE.value,
            logo_opacity=0.85,
            logo_scale_pct=14,
            logo_margin_px=24,
            audio_normalize=has_loudness,
            audio_fade_ms=150,
        )
        self._session.add(template)
        await self._session.flush()
        bp.generated_export_template_id = template.id
        await self._session.commit()

        return GenerateTemplateFromBlueprintResponse(
            blueprint_id=bp.id,
            export_template_id=template.id,
            name=template.name,
            aspect_ratio=template.aspect_ratio,
            audio_normalize=template.audio_normalize,
        )

    async def trigger_coaching(
        self,
        project_id: uuid.UUID,
        payload: StyleCoachingTriggerRequest,
    ) -> StyleCoachingTriggerResponse:
        # Enforce strict single-tenant ownership on Project, Video, Transcript, and StyleBlueprint
        proj_video_stmt = (
            select(Project, Video)
            .join(Video, Video.project_id == Project.id)
            .where(
                Project.id == project_id,
                Project.workspace_id == self._tenant.workspace_id,
                Video.id == payload.video_id,
            )
        )
        pv_row = (await self._session.execute(proj_video_stmt)).first()
        if pv_row is None:
            raise NotFoundError(
                code="video_not_found",
                message="Project or video not found in this workspace.",
            )
        project, video = pv_row

        bp = await self._require_blueprint(payload.blueprint_id)
        if bp.status != StyleBlueprintStatus.READY.value:
            raise AppError(
                code="blueprint_not_ready",
                message="Selected style blueprint must be in 'ready' status before running coaching.",
                status_code=http_status.HTTP_422_UNPROCESSABLE_ENTITY,
            )

        tr_stmt = (
            select(Transcript)
            .where(
                Transcript.video_id == video.id,
                Transcript.status == TranscriptStatus.COMPLETED.value,
            )
            .order_by(Transcript.created_at.desc())
            .limit(1)
        )
        transcript = (await self._session.execute(tr_stmt)).scalar_one_or_none()
        if transcript is None:
            raise AppError(
                code="transcript_not_ready",
                message="A completed transcript is required before running style coaching.",
                status_code=http_status.HTTP_422_UNPROCESSABLE_ENTITY,
            )

        active_stmt = (
            select(StyleCoachingReport)
            .where(
                StyleCoachingReport.workspace_id == self._tenant.workspace_id,
                StyleCoachingReport.video_id == video.id,
                StyleCoachingReport.blueprint_id == bp.id,
                StyleCoachingReport.status.in_(tuple(_ACTIVE_COACHING_STATUSES)),
            )
            .limit(1)
        )
        existing_active = (await self._session.execute(active_stmt)).scalar_one_or_none()
        if existing_active is not None:
            return StyleCoachingTriggerResponse(
                report_id=existing_active.id,
                job_id=existing_active.id,
                arq_job_id=None,
                status=StyleCoachingStatus(existing_active.status),
                already_active=True,
            )

        if not payload.use_heuristic_fallback:
            await QuotaService(self._session).check_llm_budget(self._tenant.workspace_id)

        job_id = uuid.uuid4()
        report_id = uuid.uuid4()
        job = ProcessingJob(
            id=job_id,
            project_id=project.id,
            video_id=video.id,
            job_type="style_coaching",
            status=PipelineJobStatus.QUEUED.value,
            stage="queued",
            percent=0,
        )
        event = JobEvent(
            id=uuid.uuid4(),
            job_id=job_id,
            video_id=video.id,
            status=PipelineJobStatus.QUEUED.value,
            stage="queued",
            message=f"Queued Phase 11.5 style coaching against blueprint {bp.name}.",
            detail_json={
                "report_id": str(report_id),
                "blueprint_id": str(bp.id),
                "transcript_id": str(transcript.id),
                "use_heuristic_fallback": payload.use_heuristic_fallback,
            },
        )
        report = StyleCoachingReport(
            id=report_id,
            workspace_id=self._tenant.workspace_id,
            project_id=project.id,
            video_id=video.id,
            transcript_id=transcript.id,
            blueprint_id=bp.id,
            created_by_user_id=self._tenant.user_id,
            status=StyleCoachingStatus.QUEUED.value,
            generated_export_template_id=bp.generated_export_template_id,
            limitations_disclosure=bp.limitations_disclosure,
        )
        self._session.add(job)
        self._session.add(event)
        self._session.add(report)
        await self._session.commit()

        dispatched = await self._dispatcher.enqueue_generate_style_coaching(
            GenerateStyleCoachingJobPayload(
                job_id=job_id,
                report_id=report_id,
                project_id=project.id,
                video_id=video.id,
                transcript_id=transcript.id,
                blueprint_id=bp.id,
                workspace_id=self._tenant.workspace_id,
                use_heuristic_fallback=payload.use_heuristic_fallback,
            )
        )
        return StyleCoachingTriggerResponse(
            report_id=report_id,
            job_id=job_id,
            arq_job_id=dispatched.job_id,
            status=StyleCoachingStatus.QUEUED,
            already_active=False,
        )

    async def list_project_coaching_reports(
        self, project_id: uuid.UUID
    ) -> StyleCoachingReportListResponse:
        proj_exists = (
            await self._session.execute(
                select(Project.id).where(
                    Project.id == project_id,
                    Project.workspace_id == self._tenant.workspace_id,
                )
            )
        ).scalar_one_or_none()
        if proj_exists is None:
            raise NotFoundError(
                code="project_not_found",
                message="Project not found in this workspace.",
            )

        stmt = (
            select(StyleCoachingReport)
            .where(
                StyleCoachingReport.project_id == project_id,
                StyleCoachingReport.workspace_id == self._tenant.workspace_id,
            )
            .order_by(StyleCoachingReport.created_at.desc())
        )
        rows = list((await self._session.execute(stmt)).scalars().all())
        return StyleCoachingReportListResponse(
            total=len(rows),
            items=[_to_report_response(r) for r in rows],
        )

    async def get_coaching_report(
        self, report_id: uuid.UUID
    ) -> StyleCoachingReportResponse:
        stmt = select(StyleCoachingReport).where(
            StyleCoachingReport.id == report_id,
            StyleCoachingReport.workspace_id == self._tenant.workspace_id,
        )
        report = (await self._session.execute(stmt)).scalar_one_or_none()
        if report is None:
            raise NotFoundError(
                code="coaching_report_not_found",
                message="Style coaching report not found in this workspace.",
            )
        return _to_report_response(report)

    async def update_coaching_action_status(
        self,
        report_id: uuid.UUID,
        action_id: str,
        payload: StyleCoachingActionUpdateRequest,
    ) -> StyleCoachingReportResponse:
        stmt = select(StyleCoachingReport).where(
            StyleCoachingReport.id == report_id,
            StyleCoachingReport.workspace_id == self._tenant.workspace_id,
        )
        report = (await self._session.execute(stmt)).scalar_one_or_none()
        if report is None:
            raise NotFoundError(
                code="coaching_report_not_found",
                message="Style coaching report not found in this workspace.",
            )

        actions = list(report.timestamped_actions or [])
        found = False
        updated_actions: list[dict[str, object]] = []
        for item in actions:
            copy_item = dict(item)
            if str(copy_item.get("id")) == action_id:
                copy_item["status"] = payload.status.value
                found = True
            updated_actions.append(copy_item)

        if not found:
            raise NotFoundError(
                code="action_not_found",
                message=f"Coaching action {action_id!r} was not found in this report.",
            )

        report.timestamped_actions = updated_actions
        report.updated_at = datetime.now(timezone.utc)
        flag_modified(report, "timestamped_actions")
        await self._session.commit()
        await self._session.refresh(report)
        return _to_report_response(report)

    async def get_blueprint_usage(
        self, blueprint_id: uuid.UUID
    ) -> StyleUsageSummaryResponse:
        bp = await self._require_blueprint(blueprint_id)
        stmt = (
            select(LLMUsageRecord)
            .where(
                LLMUsageRecord.style_blueprint_id == bp.id,
                LLMUsageRecord.workspace_id == self._tenant.workspace_id,
            )
            .order_by(LLMUsageRecord.created_at.desc())
        )
        records = list((await self._session.execute(stmt)).scalars().all())
        total_in = sum(r.input_tokens for r in records)
        total_out = sum(r.output_tokens for r in records)
        total_cost = sum(
            (Decimal(str(r.estimated_cost_usd)) for r in records),
            Decimal("0.00000000"),
        )
        return StyleUsageSummaryResponse(
            blueprint_id=bp.id,
            total_calls=len(records),
            total_input_tokens=total_in,
            total_output_tokens=total_out,
            total_estimated_cost_usd=total_cost,
            records=[
                StyleUsageRecordItemResponse(
                    id=r.id,
                    stage=r.stage,
                    provider=r.provider,
                    model=r.model,
                    input_tokens=r.input_tokens,
                    output_tokens=r.output_tokens,
                    estimated_cost_usd=Decimal(str(r.estimated_cost_usd)),
                    latency_ms=r.latency_ms,
                    status=r.status,
                    error_code=r.error_code,
                    created_at=r.created_at,
                )
                for r in records
            ],
        )
