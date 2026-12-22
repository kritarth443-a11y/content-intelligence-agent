from __future__ import annotations

from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import datetime, timezone
import tempfile
import uuid

from fastapi import UploadFile
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.schemas import (
    BrandAssetListResponse,
    BrandAssetResponse,
    CaptionStyleSchema,
    ExportJobListResponse,
    ExportJobResponse,
    ExportJobTriggerResponse,
    ExportQualityReportSchema,
    ExportTemplateCreateRequest,
    ExportTemplateListResponse,
    ExportTemplateResponse,
    ExportTemplateUpdateRequest,
    SubtitleCueSchema,
    SubtitleTrackResponse,
    TriggerExportRequest,
    TrimSegmentSchema,
    UpdateSubtitleTrackRequest,
)
from app.core.config import Settings
from app.core.exceptions import AppError, ConflictError, NotFoundError, ServiceUnavailableError
from app.domain.editing_rules import (
    MAX_BUMPER_UPLOAD_BYTES,
    NON_RETRYABLE_EXPORT_ERROR_CODES,
    SYSTEM_TEMPLATE_PRESETS,
    RangeNotSatisfiableError,
    get_system_template_preset,
    parse_http_range_header,
    rebase_transcript_segments_to_cues,
    render_srt_document,
    sanitize_download_filename,
    validate_brand_asset_upload,
    validate_subtitle_cues,
)
from app.domain.ingestion import (
    BrandAssetType,
    ClipReviewStatus,
    ExportAspectRatio,
    ExportBackgroundStyle,
    ExportJobStatus,
    ExportLogoPlacement,
    ExportOutputFormat,
    ExportQualityPreset,
    ExportResolution,
    PipelineJobStatus,
)
from app.domain.jobs import JobDispatcher, RenderExportJobPayload
from app.domain.tenant import TenantContext
from app.domain.validation import UploadValidationError
from app.infrastructure.db.models import (
    BrandAsset,
    ClipCandidate,
    ExportJob,
    ExportTemplate,
    JobEvent,
    ProcessingJob,
    Project,
    SecurityAuditLog,
    SubtitleTrack,
    Transcript,
    TranscriptSegment,
    Video,
)
from app.infrastructure.storage.base import StorageBackend, StorageNotFoundError
from app.infrastructure.storage.keys import (
    generate_brand_asset_storage_key,
    generate_subtitle_storage_key,
)
from app.security.tenant_storage import assert_storage_key_belongs_to_workspace
from app.services.malware_scan import (
    MalwareDetectedError,
    MalwareScanner,
    MalwareScannerUnavailableError,
    NoOpDevMalwareScanner,
)
from app.services.project_service import ProjectService
from app.services.quotas import QuotaService

_ACTIVE_EXPORT_STATUSES: frozenset[str] = frozenset(
    {
        ExportJobStatus.QUEUED.value,
        ExportJobStatus.PROCESSING.value,
        ExportJobStatus.VERIFYING.value,
        ExportJobStatus.RETRYING.value,
    }
)

_EXPORT_MIME_BY_FORMAT: dict[str, str] = {
    ExportOutputFormat.MP4.value: "video/mp4",
    ExportOutputFormat.MOV.value: "video/quicktime",
    ExportOutputFormat.WEBM.value: "video/webm",
}


@dataclass(frozen=True, slots=True)
class DownloadStreamDescriptor:
    storage_key: str
    total_size: int
    media_type: str
    filename: str
    byte_range: tuple[int, int] | None


class ExportService:
    """Orchestrates Phase 9 brand assets, templates, subtitles, export jobs, and downloads."""

    def __init__(
        self,
        session: AsyncSession,
        storage: StorageBackend,
        dispatcher: JobDispatcher,
        settings: Settings,
        tenant: TenantContext | None = None,
        malware_scanner: MalwareScanner | None = None,
    ) -> None:
        self._session = session
        self._storage = storage
        self._dispatcher = dispatcher
        self._settings = settings
        self._tenant = tenant
        self._malware_scanner = malware_scanner or NoOpDevMalwareScanner()
        self._projects = ProjectService(session=session, storage=storage, tenant=tenant)

    async def _workspace_id(self) -> uuid.UUID:
        _, workspace_id = await self._projects.resolve_workspace_ids()
        return workspace_id

    # ------------------------------------------------------------------
    # Workspace & Record Lookup Helpers
    # ------------------------------------------------------------------

    async def _require_clip(self, clip_id: uuid.UUID) -> tuple[ClipCandidate, Video, uuid.UUID]:
        workspace_id = await self._workspace_id()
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
                message=f"Clip candidate {clip_id} was not found.",
            )
        video = (
            await self._session.execute(
                select(Video)
                .join(Project, Video.project_id == Project.id)
                .where(
                    Video.id == clip.video_id,
                    Project.workspace_id == workspace_id,
                )
            )
        ).scalar_one_or_none()
        if video is None:
            raise NotFoundError(
                code="video_not_found",
                message=f"Source video {clip.video_id} was not found.",
            )
        return clip, video, workspace_id

    async def _require_project(self, project_id: uuid.UUID) -> tuple[Project, uuid.UUID]:
        workspace_id = await self._workspace_id()
        project = (
            await self._session.execute(
                select(Project).where(
                    Project.id == project_id,
                    Project.workspace_id == workspace_id,
                )
            )
        ).scalar_one_or_none()
        if project is None:
            raise NotFoundError(
                code="project_not_found",
                message=f"Project {project_id} was not found.",
            )
        return project, workspace_id

    async def _require_brand_asset(
        self,
        asset_id: uuid.UUID | None,
        *,
        workspace_id: uuid.UUID,
        expected_type: BrandAssetType,
    ) -> BrandAsset | None:
        if asset_id is None:
            return None
        asset = (
            await self._session.execute(
                select(BrandAsset).where(
                    BrandAsset.id == asset_id,
                    BrandAsset.workspace_id == workspace_id,
                )
            )
        ).scalar_one_or_none()
        if asset is None:
            raise NotFoundError(
                code="brand_asset_not_found",
                message=f"Brand asset {asset_id} was not found in this workspace.",
            )
        if asset.asset_type != expected_type.value:
            raise AppError(
                code="invalid_brand_asset_type",
                message=f"Brand asset {asset_id} has type '{asset.asset_type}', expected '{expected_type.value}'.",
                status_code=422,
            )
        return asset

    async def _ensure_system_templates(self) -> list[ExportTemplate]:
        existing = (
            await self._session.execute(
                select(ExportTemplate).where(ExportTemplate.is_system.is_(True))
            )
        ).scalars().all()
        by_id = {row.id: row for row in existing}
        created_any = False
        for preset in SYSTEM_TEMPLATE_PRESETS:
            if preset.id in by_id:
                continue
            row = ExportTemplate(
                id=preset.id,
                workspace_id=None,
                is_system=True,
                name=preset.name,
                description=preset.description,
                aspect_ratio=preset.aspect_ratio,
                background_style=preset.background_style,
                background_color=preset.background_color,
                caption_style=dict(preset.caption_style),
                logo_placement=preset.logo_placement,
                logo_opacity=preset.logo_opacity,
                logo_scale_pct=preset.logo_scale_pct,
                logo_margin_px=preset.logo_margin_px,
                audio_normalize=preset.audio_normalize,
                audio_fade_ms=preset.audio_fade_ms,
            )
            self._session.add(row)
            by_id[preset.id] = row
            created_any = True
        if created_any:
            await self._session.flush()
        return [by_id[preset.id] for preset in SYSTEM_TEMPLATE_PRESETS]

    # ------------------------------------------------------------------
    # Brand Assets
    # ------------------------------------------------------------------

    async def upload_brand_asset(
        self,
        *,
        asset_type: BrandAssetType,
        name: str,
        project_id: uuid.UUID | None,
        upload_file: UploadFile,
    ) -> BrandAssetResponse:
        workspace_id = await self._workspace_id()
        if project_id is not None:
            await self._require_project(project_id)

        cleaned_name = name.strip()
        if not cleaned_name:
            raise AppError(
                code="invalid_brand_asset_name",
                message="Brand asset name must not be blank.",
                status_code=422,
            )

        filename = upload_file.filename or "asset"
        chunk_size = 256 * 1024
        max_cap = MAX_BUMPER_UPLOAD_BYTES + 1
        total_bytes = 0
        header_buf = bytearray()

        with tempfile.SpooledTemporaryFile(max_size=2 * 1024 * 1024) as spooled:
            while True:
                chunk = await upload_file.read(chunk_size)
                if not chunk:
                    break
                if len(header_buf) < 32:
                    header_buf.extend(chunk[: 32 - len(header_buf)])
                total_bytes += len(chunk)
                if total_bytes > max_cap:
                    raise AppError(
                        code="upload_too_large",
                        message="Brand asset exceeds maximum allowed upload size.",
                        status_code=413,
                    )
                spooled.write(chunk)

            try:
                ext, resolved_mime = validate_brand_asset_upload(
                    asset_type=asset_type,
                    filename=filename,
                    content_type=upload_file.content_type,
                    header_bytes=bytes(header_buf),
                    total_size_bytes=total_bytes,
                )
            except UploadValidationError as exc:
                raise AppError(
                    code=exc.code,
                    message=exc.message,
                    status_code=exc.status_code,
                ) from exc

            asset_id = uuid.uuid4()
            storage_key = generate_brand_asset_storage_key(workspace_id, asset_id, ext)
            spooled.seek(0)
            scan_probe = spooled.read(min(total_bytes, 1024 * 1024))
            try:
                await self._malware_scanner.scan_bytes(scan_probe, filename=filename)
            except MalwareDetectedError as exc:
                self._session.add(
                    SecurityAuditLog(
                        workspace_id=workspace_id,
                        actor_user_id=self._tenant.user_id if self._tenant is not None else None,
                        action="brand_asset.malware_detected",
                        target_type="brand_asset",
                        target_id=str(asset_id),
                        metadata_json={"signature": exc.signature, "filename": filename[:120]},
                    )
                )
                await self._session.commit()
                raise AppError(
                    code="malware_detected",
                    message="Uploaded brand asset failed malware security scanning.",
                    status_code=422,
                ) from exc
            except MalwareScannerUnavailableError as exc:
                if not getattr(self._settings, "allow_unscanned_uploads_in_prod", False) and str(
                    getattr(self._settings, "env", "development")
                ) in {"staging", "production"}:
                    raise AppError(
                        code="malware_scanner_unavailable",
                        message="Security malware scanner is temporarily unavailable.",
                        status_code=503,
                    ) from exc

            spooled.seek(0)

            async def _spooled_chunks() -> AsyncIterator[bytes]:
                while True:
                    piece = spooled.read(chunk_size)
                    if not piece:
                        break
                    yield piece

            stored_meta = await self._storage.put_stream(
                storage_key,
                _spooled_chunks(),
                content_type=resolved_mime,
            )

        row = BrandAsset(
            id=asset_id,
            workspace_id=workspace_id,
            project_id=project_id,
            asset_type=asset_type.value,
            name=cleaned_name[:160],
            storage_key=storage_key,
            mime_type=resolved_mime,
            file_size_bytes=stored_meta.size_bytes,
            sha256=stored_meta.sha256 or ("0" * 64),
        )
        self._session.add(row)
        await self._session.commit()
        await self._session.refresh(row)
        return self._to_brand_asset_response(row)

    async def list_brand_assets(
        self,
        *,
        asset_type: BrandAssetType | None = None,
        project_id: uuid.UUID | None = None,
    ) -> BrandAssetListResponse:
        workspace_id = await self._workspace_id()
        stmt = select(BrandAsset).where(BrandAsset.workspace_id == workspace_id)
        if asset_type is not None:
            stmt = stmt.where(BrandAsset.asset_type == asset_type.value)
        if project_id is not None:
            stmt = stmt.where(BrandAsset.project_id == project_id)
        stmt = stmt.order_by(BrandAsset.created_at.desc())
        rows = (await self._session.execute(stmt)).scalars().all()
        items = [self._to_brand_asset_response(row) for row in rows]
        return BrandAssetListResponse(total=len(items), items=items)

    async def delete_brand_asset(self, asset_id: uuid.UUID) -> None:
        workspace_id = await self._workspace_id()
        asset = (
            await self._session.execute(
                select(BrandAsset).where(
                    BrandAsset.id == asset_id,
                    BrandAsset.workspace_id == workspace_id,
                )
            )
        ).scalar_one_or_none()
        if asset is None:
            raise NotFoundError(
                code="brand_asset_not_found",
                message=f"Brand asset {asset_id} was not found.",
            )

        active_jobs = (
            await self._session.execute(
                select(ExportJob).where(
                    ExportJob.workspace_id == workspace_id,
                    ExportJob.status.in_(tuple(_ACTIVE_EXPORT_STATUSES)),
                )
            )
        ).scalars().all()
        target_str = str(asset_id)
        for job in active_jobs:
            snap = job.template_snapshot or {}
            if target_str in {
                str(snap.get("logo_asset_id") or ""),
                str(snap.get("intro_asset_id") or ""),
                str(snap.get("outro_asset_id") or ""),
            }:
                raise ConflictError(
                    code="brand_asset_in_use",
                    message="Brand asset is referenced by an active export job and cannot be deleted yet.",
                )

        templates = (
            await self._session.execute(
                select(ExportTemplate).where(ExportTemplate.workspace_id == workspace_id)
            )
        ).scalars().all()
        for tpl in templates:
            if tpl.logo_asset_id == asset_id:
                tpl.logo_asset_id = None
            if tpl.intro_asset_id == asset_id:
                tpl.intro_asset_id = None
            if tpl.outro_asset_id == asset_id:
                tpl.outro_asset_id = None

        await self._storage.delete(asset.storage_key)
        await self._session.delete(asset)
        await self._session.commit()

    # ------------------------------------------------------------------
    # Export Templates
    # ------------------------------------------------------------------

    async def list_templates(self) -> ExportTemplateListResponse:
        workspace_id = await self._workspace_id()
        system_rows = await self._ensure_system_templates()
        await self._session.commit()
        custom_rows = (
            await self._session.execute(
                select(ExportTemplate)
                .where(
                    ExportTemplate.workspace_id == workspace_id,
                    ExportTemplate.is_system.is_(False),
                )
                .order_by(ExportTemplate.created_at.desc())
            )
        ).scalars().all()
        all_rows = [*system_rows, *custom_rows]
        items = [self._to_template_response(row) for row in all_rows]
        return ExportTemplateListResponse(total=len(items), items=items)

    async def create_template(self, req: ExportTemplateCreateRequest) -> ExportTemplateResponse:
        workspace_id = await self._workspace_id()
        await self._require_brand_asset(
            req.logo_asset_id, workspace_id=workspace_id, expected_type=BrandAssetType.LOGO
        )
        await self._require_brand_asset(
            req.intro_asset_id, workspace_id=workspace_id, expected_type=BrandAssetType.INTRO
        )
        await self._require_brand_asset(
            req.outro_asset_id, workspace_id=workspace_id, expected_type=BrandAssetType.OUTRO
        )

        row = ExportTemplate(
            workspace_id=workspace_id,
            is_system=False,
            name=req.name,
            description=req.description.strip(),
            aspect_ratio=req.aspect_ratio.value,
            background_style=req.background_style.value,
            background_color=req.background_color,
            caption_style=req.caption_style.model_dump(mode="json"),
            logo_asset_id=req.logo_asset_id,
            logo_placement=req.logo_placement.value,
            logo_opacity=req.logo_opacity,
            logo_scale_pct=req.logo_scale_pct,
            logo_margin_px=req.logo_margin_px,
            intro_asset_id=req.intro_asset_id,
            outro_asset_id=req.outro_asset_id,
            audio_normalize=req.audio_normalize,
            audio_fade_ms=req.audio_fade_ms,
        )
        self._session.add(row)
        await self._session.commit()
        await self._session.refresh(row)
        return self._to_template_response(row)

    async def update_template(
        self, template_id: uuid.UUID, req: ExportTemplateUpdateRequest
    ) -> ExportTemplateResponse:
        workspace_id = await self._workspace_id()
        tpl = (
            await self._session.execute(
                select(ExportTemplate).where(ExportTemplate.id == template_id)
            )
        ).scalar_one_or_none()
        if tpl is None or (not tpl.is_system and tpl.workspace_id != workspace_id):
            raise NotFoundError(
                code="export_template_not_found",
                message=f"Export template {template_id} was not found.",
            )
        if tpl.is_system:
            raise ConflictError(
                code="system_template_readonly",
                message="Built-in system templates cannot be modified; save a custom template instead.",
            )

        fields_set = req.model_fields_set
        if "logo_asset_id" in fields_set:
            await self._require_brand_asset(
                req.logo_asset_id, workspace_id=workspace_id, expected_type=BrandAssetType.LOGO
            )
            tpl.logo_asset_id = req.logo_asset_id
        if "intro_asset_id" in fields_set:
            await self._require_brand_asset(
                req.intro_asset_id, workspace_id=workspace_id, expected_type=BrandAssetType.INTRO
            )
            tpl.intro_asset_id = req.intro_asset_id
        if "outro_asset_id" in fields_set:
            await self._require_brand_asset(
                req.outro_asset_id, workspace_id=workspace_id, expected_type=BrandAssetType.OUTRO
            )
            tpl.outro_asset_id = req.outro_asset_id

        if req.name is not None:
            tpl.name = req.name.strip()
        if req.description is not None:
            tpl.description = req.description.strip()
        if req.aspect_ratio is not None:
            tpl.aspect_ratio = req.aspect_ratio.value
        if req.background_style is not None:
            tpl.background_style = req.background_style.value
        if req.background_color is not None:
            tpl.background_color = req.background_color
        if req.caption_style is not None:
            tpl.caption_style = req.caption_style.model_dump(mode="json")
        if req.logo_placement is not None:
            tpl.logo_placement = req.logo_placement.value
        if req.logo_opacity is not None:
            tpl.logo_opacity = req.logo_opacity
        if req.logo_scale_pct is not None:
            tpl.logo_scale_pct = req.logo_scale_pct
        if req.logo_margin_px is not None:
            tpl.logo_margin_px = req.logo_margin_px
        if req.audio_normalize is not None:
            tpl.audio_normalize = req.audio_normalize
        if req.audio_fade_ms is not None:
            tpl.audio_fade_ms = req.audio_fade_ms

        await self._session.commit()
        await self._session.refresh(tpl)
        return self._to_template_response(tpl)

    async def delete_template(self, template_id: uuid.UUID) -> None:
        workspace_id = await self._workspace_id()
        tpl = (
            await self._session.execute(
                select(ExportTemplate).where(ExportTemplate.id == template_id)
            )
        ).scalar_one_or_none()
        if tpl is None or (not tpl.is_system and tpl.workspace_id != workspace_id):
            raise NotFoundError(
                code="export_template_not_found",
                message=f"Export template {template_id} was not found.",
            )
        if tpl.is_system:
            raise ConflictError(
                code="system_template_readonly",
                message="Built-in system templates cannot be deleted.",
            )
        await self._session.delete(tpl)
        await self._session.commit()

    # ------------------------------------------------------------------
    # Subtitle Tracks
    # ------------------------------------------------------------------

    async def _get_or_create_track_row(
        self, clip: ClipCandidate, workspace_id: uuid.UUID
    ) -> SubtitleTrack:
        track = (
            await self._session.execute(
                select(SubtitleTrack)
                .where(
                    SubtitleTrack.clip_id == clip.id,
                    SubtitleTrack.workspace_id == workspace_id,
                )
                .order_by(SubtitleTrack.created_at.desc())
            )
        ).scalar_one_or_none()
        if track is not None:
            return track

        transcript = (
            await self._session.execute(
                select(Transcript)
                .join(Project, Transcript.project_id == Project.id)
                .where(
                    Transcript.video_id == clip.video_id,
                    Project.workspace_id == workspace_id,
                )
                .order_by(Transcript.created_at.desc())
            )
        ).scalar_one_or_none()

        rebased_cues: list[dict[str, object]] = []
        language = "en"
        transcript_id: uuid.UUID | None = None
        if transcript is not None:
            transcript_id = transcript.id
            language = transcript.language or "en"
            segments = (
                await self._session.execute(
                    select(TranscriptSegment)
                    .where(TranscriptSegment.transcript_id == transcript.id)
                    .order_by(TranscriptSegment.start_ms.asc())
                )
            ).scalars().all()
            seg_dicts = [
                {
                    "start_ms": seg.start_ms,
                    "end_ms": seg.end_ms,
                    "text": seg.text,
                    "speaker": getattr(seg, "speaker_label", None),
                }
                for seg in segments
            ]
            rebased_cues = rebase_transcript_segments_to_cues(
                seg_dicts,
                clip_start_ms=clip.start_ms,
                clip_end_ms=clip.end_ms,
            )

        track_id = uuid.uuid4()
        srt_key = generate_subtitle_storage_key(workspace_id, clip.id, track_id)
        srt_text = render_srt_document(rebased_cues)
        if srt_text:
            await self._storage.put_stream(
                srt_key,
                self._iter_bytes(srt_text.encode("utf-8")),
                content_type="application/x-subrip",
            )
        else:
            srt_key = None

        track = SubtitleTrack(
            id=track_id,
            workspace_id=workspace_id,
            project_id=clip.project_id,
            video_id=clip.video_id,
            clip_id=clip.id,
            source_transcript_id=transcript_id,
            cues=rebased_cues,
            original_cues_snapshot=list(rebased_cues),
            is_edited=False,
            revision_number=1,
            language=language,
            srt_storage_key=srt_key,
        )
        self._session.add(track)
        await self._session.flush()
        return track

    async def get_subtitle_track(self, clip_id: uuid.UUID) -> SubtitleTrackResponse:
        clip, _, workspace_id = await self._require_clip(clip_id)
        track = await self._get_or_create_track_row(clip, workspace_id)
        await self._session.commit()
        await self._session.refresh(track)
        return self._to_subtitle_response(track, clip_duration_ms=max(1, clip.end_ms - clip.start_ms))

    async def save_subtitle_track(
        self, clip_id: uuid.UUID, req: UpdateSubtitleTrackRequest
    ) -> SubtitleTrackResponse:
        clip, _, workspace_id = await self._require_clip(clip_id)
        track = await self._get_or_create_track_row(clip, workspace_id)
        clip_duration_ms = max(1, clip.end_ms - clip.start_ms)

        try:
            validated_cues = validate_subtitle_cues(
                [cue.model_dump() for cue in req.cues],
                clip_duration_ms=clip_duration_ms,
            )
        except ValueError as exc:
            raise AppError(
                code="invalid_subtitle_cues",
                message=str(exc),
                status_code=422,
            ) from exc

        track.cues = validated_cues
        if req.language:
            track.language = req.language.strip().lower()
        track.is_edited = True
        track.revision_number += 1

        srt_text = render_srt_document(validated_cues)
        if srt_text:
            srt_key = track.srt_storage_key or generate_subtitle_storage_key(
                workspace_id, clip.id, track.id
            )
            await self._storage.put_stream(
                srt_key,
                self._iter_bytes(srt_text.encode("utf-8")),
                content_type="application/x-subrip",
            )
            track.srt_storage_key = srt_key

        await self._session.commit()
        await self._session.refresh(track)
        return self._to_subtitle_response(track, clip_duration_ms=clip_duration_ms)

    async def reset_subtitle_track(self, clip_id: uuid.UUID) -> SubtitleTrackResponse:
        clip, _, workspace_id = await self._require_clip(clip_id)
        track = await self._get_or_create_track_row(clip, workspace_id)
        clip_duration_ms = max(1, clip.end_ms - clip.start_ms)

        track.cues = list(track.original_cues_snapshot or [])
        track.is_edited = False
        track.revision_number += 1

        srt_text = render_srt_document(track.cues)
        if srt_text:
            srt_key = track.srt_storage_key or generate_subtitle_storage_key(
                workspace_id, clip.id, track.id
            )
            await self._storage.put_stream(
                srt_key,
                self._iter_bytes(srt_text.encode("utf-8")),
                content_type="application/x-subrip",
            )
            track.srt_storage_key = srt_key

        await self._session.commit()
        await self._session.refresh(track)
        return self._to_subtitle_response(track, clip_duration_ms=clip_duration_ms)

    async def export_clip_srt(self, clip_id: uuid.UUID) -> tuple[str, str]:
        clip, _, workspace_id = await self._require_clip(clip_id)
        track = await self._get_or_create_track_row(clip, workspace_id)
        await self._session.commit()
        srt_text = render_srt_document(track.cues or [])
        filename = sanitize_download_filename(
            clip.title_hint, fallback_id=clip.id, extension=".srt"
        )
        return srt_text, filename

    # ------------------------------------------------------------------
    # Export Jobs (Trigger, Query, Cancel, Retry, Delete, Download)
    # ------------------------------------------------------------------

    async def trigger_export(
        self, clip_id: uuid.UUID, req: TriggerExportRequest
    ) -> ExportJobTriggerResponse:
        clip, video, workspace_id = await self._require_clip(clip_id)
        if clip.review_status != ClipReviewStatus.APPROVED.value:
            raise ConflictError(
                code="clip_not_approved",
                message="Only clips with review_status='approved' can be exported to video.",
            )

        existing_active = (
            await self._session.execute(
                select(ExportJob).where(
                    ExportJob.clip_id == clip.id,
                    ExportJob.workspace_id == workspace_id,
                    ExportJob.status.in_(tuple(_ACTIVE_EXPORT_STATUSES)),
                )
            )
        ).scalar_one_or_none()
        if existing_active is not None:
            raise ConflictError(
                code="active_export_exists",
                message="An active export job is already running for this clip.",
                details={"export_job_id": str(existing_active.id)},
            )

        # Validate custom concat segments if requested
        concat_segments_payload: list[dict[str, int]] | None = None
        source_start_ms = clip.start_ms
        source_end_ms = clip.end_ms
        if req.concat_segments:
            concat_segments_payload = []
            for seg in req.concat_segments:
                if video.duration_ms and seg.end_ms > video.duration_ms:
                    raise AppError(
                        code="segment_out_of_bounds",
                        message=f"Concat segment end_ms ({seg.end_ms}ms) exceeds video duration ({video.duration_ms}ms).",
                        status_code=422,
                    )
                concat_segments_payload.append({"start_ms": seg.start_ms, "end_ms": seg.end_ms})
            source_start_ms = concat_segments_payload[0]["start_ms"]
            source_end_ms = concat_segments_payload[-1]["end_ms"]

        # Resolve template baseline + overrides
        resolved_template_id: uuid.UUID | None = req.template_id
        base_snap: dict[str, object] = {
            "name": "Custom Export",
            "aspect_ratio": ExportAspectRatio.VERTICAL_9_16.value,
            "background_style": ExportBackgroundStyle.CROP_FILL.value,
            "background_color": "#09090B",
            "caption_style": CaptionStyleSchema().model_dump(mode="json"),
            "logo_placement": ExportLogoPlacement.NONE.value,
            "logo_opacity": 0.85,
            "logo_scale_pct": 14,
            "logo_margin_px": 24,
            "logo_asset_id": None,
            "intro_asset_id": None,
            "outro_asset_id": None,
            "audio_normalize": True,
            "audio_fade_ms": 150,
        }
        if req.template_id is not None:
            preset = get_system_template_preset(req.template_id)
            tpl_row = (
                await self._session.execute(
                    select(ExportTemplate).where(ExportTemplate.id == req.template_id)
                )
            ).scalar_one_or_none()
            if tpl_row is None and preset is not None:
                await self._ensure_system_templates()
                tpl_row = (
                    await self._session.execute(
                        select(ExportTemplate).where(ExportTemplate.id == req.template_id)
                    )
                ).scalar_one_or_none()
            if tpl_row is None or (not tpl_row.is_system and tpl_row.workspace_id != workspace_id):
                raise NotFoundError(
                    code="export_template_not_found",
                    message=f"Export template {req.template_id} was not found.",
                )
            base_snap.update(
                {
                    "name": tpl_row.name,
                    "aspect_ratio": tpl_row.aspect_ratio,
                    "background_style": tpl_row.background_style,
                    "background_color": tpl_row.background_color,
                    "caption_style": dict(tpl_row.caption_style or {}),
                    "logo_placement": tpl_row.logo_placement,
                    "logo_opacity": tpl_row.logo_opacity,
                    "logo_scale_pct": tpl_row.logo_scale_pct,
                    "logo_margin_px": tpl_row.logo_margin_px,
                    "logo_asset_id": str(tpl_row.logo_asset_id) if tpl_row.logo_asset_id else None,
                    "intro_asset_id": str(tpl_row.intro_asset_id) if tpl_row.intro_asset_id else None,
                    "outro_asset_id": str(tpl_row.outro_asset_id) if tpl_row.outro_asset_id else None,
                    "audio_normalize": tpl_row.audio_normalize,
                    "audio_fade_ms": tpl_row.audio_fade_ms,
                }
            )
            resolved_template_id = tpl_row.id

        aspect_ratio = (
            req.aspect_ratio.value
            if req.aspect_ratio is not None
            else str(base_snap["aspect_ratio"])
        )
        base_snap["aspect_ratio"] = aspect_ratio
        if req.background_style is not None:
            base_snap["background_style"] = req.background_style.value
        if req.background_color is not None:
            base_snap["background_color"] = req.background_color
        if req.caption_style is not None:
            base_snap["caption_style"] = req.caption_style.model_dump(mode="json")
        if req.logo_placement is not None:
            base_snap["logo_placement"] = req.logo_placement.value
        if req.logo_opacity is not None:
            base_snap["logo_opacity"] = req.logo_opacity
        if req.logo_scale_pct is not None:
            base_snap["logo_scale_pct"] = req.logo_scale_pct
        if req.logo_margin_px is not None:
            base_snap["logo_margin_px"] = req.logo_margin_px
        if req.audio_normalize is not None:
            base_snap["audio_normalize"] = req.audio_normalize
        if req.audio_fade_ms is not None:
            base_snap["audio_fade_ms"] = req.audio_fade_ms

        fields_set = req.model_fields_set
        if "logo_asset_id" in fields_set:
            base_snap["logo_asset_id"] = str(req.logo_asset_id) if req.logo_asset_id else None
        if "intro_asset_id" in fields_set:
            base_snap["intro_asset_id"] = str(req.intro_asset_id) if req.intro_asset_id else None
        if "outro_asset_id" in fields_set:
            base_snap["outro_asset_id"] = str(req.outro_asset_id) if req.outro_asset_id else None

        # Validate workspace ownership & asset types for any referenced brand assets
        await self._require_brand_asset(
            uuid.UUID(str(base_snap["logo_asset_id"])) if base_snap.get("logo_asset_id") else None,
            workspace_id=workspace_id,
            expected_type=BrandAssetType.LOGO,
        )
        await self._require_brand_asset(
            uuid.UUID(str(base_snap["intro_asset_id"])) if base_snap.get("intro_asset_id") else None,
            workspace_id=workspace_id,
            expected_type=BrandAssetType.INTRO,
        )
        await self._require_brand_asset(
            uuid.UUID(str(base_snap["outro_asset_id"])) if base_snap.get("outro_asset_id") else None,
            workspace_id=workspace_id,
            expected_type=BrandAssetType.OUTRO,
        )

        subtitle_track_id: uuid.UUID | None = None
        if req.burn_subtitles or req.export_srt_sidecar:
            track = await self._get_or_create_track_row(clip, workspace_id)
            subtitle_track_id = track.id

        return await self._create_and_enqueue_export_job(
            workspace_id=workspace_id,
            clip=clip,
            subtitle_track_id=subtitle_track_id,
            template_id=resolved_template_id,
            source_start_ms=source_start_ms,
            source_end_ms=source_end_ms,
            concat_segments=concat_segments_payload,
            aspect_ratio=aspect_ratio,
            resolution=req.resolution.value,
            output_format=req.output_format.value,
            quality_preset=req.quality_preset.value,
            burn_subtitles=req.burn_subtitles,
            export_srt_sidecar=req.export_srt_sidecar,
            template_snapshot=base_snap,
        )

    async def _create_and_enqueue_export_job(
        self,
        *,
        workspace_id: uuid.UUID,
        clip: ClipCandidate,
        subtitle_track_id: uuid.UUID | None,
        template_id: uuid.UUID | None,
        source_start_ms: int,
        source_end_ms: int,
        concat_segments: list[dict[str, int]] | None,
        aspect_ratio: str,
        resolution: str,
        output_format: str,
        quality_preset: str,
        burn_subtitles: bool,
        export_srt_sidecar: bool,
        template_snapshot: dict[str, object],
    ) -> ExportJobTriggerResponse:
        if self._tenant is not None:
            await QuotaService(self._session).reserve_monthly_export(workspace_id)

        processing_job_id = uuid.uuid4()
        export_job_id = uuid.uuid4()

        processing_job = ProcessingJob(
            id=processing_job_id,
            project_id=clip.project_id,
            video_id=clip.video_id,
            job_type="export_video",
            status=PipelineJobStatus.QUEUED.value,
            stage="queued",
            percent=0,
        )
        export_job = ExportJob(
            id=export_job_id,
            workspace_id=workspace_id,
            project_id=clip.project_id,
            video_id=clip.video_id,
            clip_id=clip.id,
            processing_job_id=processing_job_id,
            template_id=template_id,
            subtitle_track_id=subtitle_track_id,
            status=ExportJobStatus.QUEUED.value,
            current_stage="queued",
            progress_pct=0,
            source_start_ms=source_start_ms,
            source_end_ms=source_end_ms,
            concat_segments=concat_segments,
            aspect_ratio=aspect_ratio,
            resolution=resolution,
            output_format=output_format,
            quality_preset=quality_preset,
            burn_subtitles=burn_subtitles,
            export_srt_sidecar=export_srt_sidecar,
            template_snapshot=template_snapshot,
        )
        event = JobEvent(
            job_id=processing_job_id,
            video_id=clip.video_id,
            status=PipelineJobStatus.QUEUED.value,
            stage="queued",
            message=f"Video export queued ({aspect_ratio}, {resolution}, {output_format.upper()}).",
            detail_json={"export_job_id": str(export_job_id), "clip_id": str(clip.id)},
        )
        self._session.add(processing_job)
        await self._session.flush()
        self._session.add(export_job)
        self._session.add(event)
        await self._session.commit()

        payload = RenderExportJobPayload(
            job_id=processing_job_id,
            export_job_id=export_job_id,
            clip_id=clip.id,
            video_id=clip.video_id,
            project_id=clip.project_id,
            workspace_id=workspace_id,
        )
        try:
            await self._dispatcher.enqueue_render_export(payload)
        except Exception as exc:
            if self._tenant is not None:
                await QuotaService(self._session).release_monthly_export(workspace_id)
            export_job.status = ExportJobStatus.FAILED.value
            export_job.current_stage = "failed"
            export_job.error_code = "queue_dispatch_failed"
            export_job.error_message = "Background queue unavailable while dispatching export job."
            processing_job.status = PipelineJobStatus.FAILED.value
            processing_job.stage = "failed"
            processing_job.error_code = "queue_dispatch_failed"
            processing_job.error_detail = export_job.error_message
            await self._session.commit()
            raise ServiceUnavailableError(
                "Background queue unavailable while dispatching export job."
            ) from exc

        return ExportJobTriggerResponse(
            export_job_id=export_job_id,
            job_id=processing_job_id,
            clip_id=clip.id,
            status=ExportJobStatus.QUEUED,
            message="Video export job queued successfully.",
        )

    async def list_exports(
        self,
        *,
        project_id: uuid.UUID | None = None,
        clip_id: uuid.UUID | None = None,
        status_filter: ExportJobStatus | None = None,
    ) -> ExportJobListResponse:
        workspace_id = await self._workspace_id()
        if project_id is not None:
            await self._require_project(project_id)
        if clip_id is not None:
            await self._require_clip(clip_id)

        stmt = select(ExportJob).where(ExportJob.workspace_id == workspace_id)
        if project_id is not None:
            stmt = stmt.where(ExportJob.project_id == project_id)
        if clip_id is not None:
            stmt = stmt.where(ExportJob.clip_id == clip_id)
        if status_filter is not None:
            stmt = stmt.where(ExportJob.status == status_filter.value)
        stmt = stmt.order_by(ExportJob.created_at.desc())
        rows = (await self._session.execute(stmt)).scalars().all()

        clip_ids = {row.clip_id for row in rows}
        clip_titles: dict[uuid.UUID, str] = {}
        if clip_ids:
            clip_rows = (
                await self._session.execute(
                    select(ClipCandidate.id, ClipCandidate.title_hint).where(
                        ClipCandidate.id.in_(tuple(clip_ids))
                    )
                )
            ).all()
            clip_titles = {cid: str(title or "") for cid, title in clip_rows}

        items = [
            self._to_export_response(row, clip_title=clip_titles.get(row.clip_id, ""))
            for row in rows
        ]
        completed_count = sum(1 for item in items if item.status == ExportJobStatus.COMPLETED)
        return ExportJobListResponse(
            project_id=project_id,
            clip_id=clip_id,
            total=len(items),
            completed_count=completed_count,
            items=items,
        )

    async def get_export(self, export_id: uuid.UUID) -> ExportJobResponse:
        row, clip_title = await self._require_export_job(export_id)
        return self._to_export_response(row, clip_title=clip_title)

    async def cancel_export(self, export_id: uuid.UUID) -> ExportJobResponse:
        row, clip_title = await self._require_export_job(export_id)
        if row.status in {ExportJobStatus.COMPLETED.value, ExportJobStatus.CANCELLED.value}:
            raise ConflictError(
                code="export_not_cancellable",
                message=f"Export job in status '{row.status}' cannot be cancelled.",
            )
        if row.status == ExportJobStatus.FAILED.value:
            raise ConflictError(
                code="export_not_cancellable",
                message="Failed export jobs cannot be cancelled; retry or delete instead.",
            )

        now = datetime.now(timezone.utc)
        row.status = ExportJobStatus.CANCELLED.value
        row.current_stage = "cancelled"
        row.eta_seconds = None
        if row.processing_job_id is not None:
            proc = (
                await self._session.execute(
                    select(ProcessingJob).where(ProcessingJob.id == row.processing_job_id)
                )
            ).scalar_one_or_none()
            if proc is not None and proc.status not in {
                PipelineJobStatus.COMPLETED.value,
                PipelineJobStatus.CANCELLED.value,
            }:
                proc.status = PipelineJobStatus.CANCELLED.value
                proc.stage = "cancelled"
                proc.completed_at = now
            self._session.add(
                JobEvent(
                    job_id=row.processing_job_id,
                    video_id=row.video_id,
                    status=PipelineJobStatus.CANCELLED.value,
                    stage="cancelled",
                    message="Export job cancelled by user.",
                    detail_json={"export_job_id": str(row.id)},
                )
            )
        await self._session.commit()
        await self._session.refresh(row)
        return self._to_export_response(row, clip_title=clip_title)

    async def retry_export(self, export_id: uuid.UUID) -> ExportJobTriggerResponse:
        old_row, _ = await self._require_export_job(export_id)
        if old_row.status not in {ExportJobStatus.FAILED.value, ExportJobStatus.CANCELLED.value}:
            raise ConflictError(
                code="export_not_retryable",
                message=f"Only failed or cancelled export jobs can be retried (current status: '{old_row.status}').",
            )
        if old_row.error_code and old_row.error_code in NON_RETRYABLE_EXPORT_ERROR_CODES:
            raise ConflictError(
                code="export_error_non_retryable",
                message=f"Export failed with permanent error '{old_row.error_code}'. Fix the underlying configuration or clip state and trigger a new export.",
            )

        clip, _, workspace_id = await self._require_clip(old_row.clip_id)
        if clip.review_status != ClipReviewStatus.APPROVED.value:
            raise ConflictError(
                code="clip_not_approved",
                message="Clip candidate must remain approved before retrying export.",
            )
        active = (
            await self._session.execute(
                select(ExportJob).where(
                    ExportJob.clip_id == clip.id,
                    ExportJob.workspace_id == workspace_id,
                    ExportJob.status.in_(tuple(_ACTIVE_EXPORT_STATUSES)),
                )
            )
        ).scalar_one_or_none()
        if active is not None:
            raise ConflictError(
                code="active_export_exists",
                message="An active export job is already running for this clip.",
                details={"export_job_id": str(active.id)},
            )

        return await self._create_and_enqueue_export_job(
            workspace_id=workspace_id,
            clip=clip,
            subtitle_track_id=old_row.subtitle_track_id,
            template_id=old_row.template_id,
            source_start_ms=old_row.source_start_ms,
            source_end_ms=old_row.source_end_ms,
            concat_segments=old_row.concat_segments,
            aspect_ratio=old_row.aspect_ratio,
            resolution=old_row.resolution,
            output_format=old_row.output_format,
            quality_preset=old_row.quality_preset,
            burn_subtitles=old_row.burn_subtitles,
            export_srt_sidecar=old_row.export_srt_sidecar,
            template_snapshot=dict(old_row.template_snapshot or {}),
        )

    async def delete_export(self, export_id: uuid.UUID) -> None:
        row, _ = await self._require_export_job(export_id)
        if row.status in _ACTIVE_EXPORT_STATUSES:
            raise ConflictError(
                code="export_active_cannot_delete",
                message="Cancel the active export job before deleting it.",
            )
        if row.output_storage_key:
            await self._storage.delete(row.output_storage_key)
        if row.srt_storage_key:
            await self._storage.delete(row.srt_storage_key)
        await self._session.delete(row)
        await self._session.commit()

    async def prepare_video_download(
        self, export_id: uuid.UUID, *, range_header: str | None
    ) -> DownloadStreamDescriptor:
        row, clip_title = await self._require_export_job(export_id)
        if row.status != ExportJobStatus.COMPLETED.value or not row.output_storage_key:
            raise ConflictError(
                code="export_not_ready",
                message="Exported video is not ready for download until rendering and verification complete.",
            )
        assert_storage_key_belongs_to_workspace(
            row.output_storage_key, row.workspace_id, allow_legacy_prefixes=True
        )
        try:
            meta = await self._storage.get_metadata(row.output_storage_key)
        except StorageNotFoundError as exc:
            raise NotFoundError(
                code="export_artifact_missing",
                message="Rendered video file is missing from storage.",
            ) from exc

        byte_range: tuple[int, int] | None = None
        if range_header is not None and range_header.strip():
            try:
                byte_range = parse_http_range_header(range_header, meta.size_bytes)
            except RangeNotSatisfiableError:
                raise

        ext = f".{row.output_format}"
        filename = sanitize_download_filename(clip_title, fallback_id=row.clip_id, extension=ext)
        media_type = _EXPORT_MIME_BY_FORMAT.get(row.output_format, "video/mp4")
        return DownloadStreamDescriptor(
            storage_key=row.output_storage_key,
            total_size=meta.size_bytes,
            media_type=media_type,
            filename=filename,
            byte_range=byte_range,
        )

    async def prepare_srt_download(self, export_id: uuid.UUID) -> DownloadStreamDescriptor:
        row, clip_title = await self._require_export_job(export_id)
        if row.status != ExportJobStatus.COMPLETED.value or not row.srt_storage_key:
            raise ConflictError(
                code="export_srt_not_ready",
                message="Export SRT sidecar is unavailable for this export job.",
            )
        assert_storage_key_belongs_to_workspace(
            row.srt_storage_key, row.workspace_id, allow_legacy_prefixes=True
        )
        try:
            meta = await self._storage.get_metadata(row.srt_storage_key)
        except StorageNotFoundError as exc:
            raise NotFoundError(
                code="export_artifact_missing",
                message="Exported SRT file is missing from storage.",
            ) from exc

        filename = sanitize_download_filename(clip_title, fallback_id=row.clip_id, extension=".srt")
        return DownloadStreamDescriptor(
            storage_key=row.srt_storage_key,
            total_size=meta.size_bytes,
            media_type="application/x-subrip; charset=utf-8",
            filename=filename,
            byte_range=None,
        )

    async def stream_descriptor(self, descriptor: DownloadStreamDescriptor) -> AsyncIterator[bytes]:
        if descriptor.byte_range is not None:
            start, end = descriptor.byte_range
            async for chunk in self._storage.open_read_range(descriptor.storage_key, start, end):
                yield chunk
            return
        async for chunk in self._storage.open_read(descriptor.storage_key):
            yield chunk

    async def _require_export_job(self, export_id: uuid.UUID) -> tuple[ExportJob, str]:
        workspace_id = await self._workspace_id()
        row = (
            await self._session.execute(
                select(ExportJob).where(
                    ExportJob.id == export_id,
                    ExportJob.workspace_id == workspace_id,
                )
            )
        ).scalar_one_or_none()
        if row is None:
            raise NotFoundError(
                code="export_job_not_found",
                message=f"Export job {export_id} was not found.",
            )
        clip_title = (
            await self._session.execute(
                select(ClipCandidate.title_hint).where(ClipCandidate.id == row.clip_id)
            )
        ).scalar_one_or_none()
        return row, str(clip_title or "")

    # ------------------------------------------------------------------
    # Response Mappers
    # ------------------------------------------------------------------

    @staticmethod
    async def _iter_bytes(data: bytes) -> AsyncIterator[bytes]:
        yield data

    @staticmethod
    def _to_brand_asset_response(row: BrandAsset) -> BrandAssetResponse:
        return BrandAssetResponse(
            id=row.id,
            workspace_id=row.workspace_id,
            project_id=row.project_id,
            asset_type=BrandAssetType(row.asset_type),
            name=row.name,
            mime_type=row.mime_type,
            file_size_bytes=row.file_size_bytes,
            sha256=row.sha256,
            width=row.width,
            height=row.height,
            duration_ms=row.duration_ms,
            has_audio=row.has_audio,
            created_at=row.created_at,
            updated_at=row.updated_at,
        )

    @staticmethod
    def _to_template_response(row: ExportTemplate) -> ExportTemplateResponse:
        return ExportTemplateResponse(
            id=row.id,
            workspace_id=row.workspace_id,
            is_system=row.is_system,
            name=row.name,
            description=row.description,
            aspect_ratio=ExportAspectRatio(row.aspect_ratio),
            background_style=ExportBackgroundStyle(row.background_style),
            background_color=row.background_color,
            caption_style=CaptionStyleSchema.model_validate(row.caption_style or {}),
            logo_asset_id=row.logo_asset_id,
            logo_placement=ExportLogoPlacement(row.logo_placement),
            logo_opacity=row.logo_opacity,
            logo_scale_pct=row.logo_scale_pct,
            logo_margin_px=row.logo_margin_px,
            intro_asset_id=row.intro_asset_id,
            outro_asset_id=row.outro_asset_id,
            audio_normalize=row.audio_normalize,
            audio_fade_ms=row.audio_fade_ms,
            created_at=row.created_at,
            updated_at=row.updated_at,
        )

    @staticmethod
    def _to_subtitle_response(track: SubtitleTrack, *, clip_duration_ms: int) -> SubtitleTrackResponse:
        cues = [
            SubtitleCueSchema(
                id=str(c.get("id") or f"cue-{idx + 1}"),
                start_ms=int(c.get("start_ms", 0)),  # type: ignore[arg-type]
                end_ms=int(c.get("end_ms", 1)),  # type: ignore[arg-type]
                text=str(c.get("text") or ""),
                speaker=str(c["speaker"]) if c.get("speaker") else None,
            )
            for idx, c in enumerate(track.cues or [])
            if int(c.get("end_ms", 0)) > int(c.get("start_ms", 0))  # type: ignore[arg-type]
        ]
        return SubtitleTrackResponse(
            id=track.id,
            workspace_id=track.workspace_id,
            project_id=track.project_id,
            video_id=track.video_id,
            clip_id=track.clip_id,
            clip_duration_ms=clip_duration_ms,
            source_transcript_id=track.source_transcript_id,
            cues=cues,
            original_cues_available=bool(track.original_cues_snapshot),
            is_edited=track.is_edited,
            revision_number=track.revision_number,
            language=track.language,
            created_at=track.created_at,
            updated_at=track.updated_at,
        )

    @staticmethod
    def _to_export_response(row: ExportJob, *, clip_title: str) -> ExportJobResponse:
        concat_segments = (
            [TrimSegmentSchema.model_validate(seg) for seg in row.concat_segments]
            if row.concat_segments
            else None
        )
        quality_report = (
            ExportQualityReportSchema.model_validate(row.quality_report)
            if row.quality_report
            else None
        )
        download_ready = bool(
            row.status == ExportJobStatus.COMPLETED.value and row.output_storage_key
        )
        srt_ready = bool(
            row.status == ExportJobStatus.COMPLETED.value and row.srt_storage_key
        )
        return ExportJobResponse(
            id=row.id,
            workspace_id=row.workspace_id,
            project_id=row.project_id,
            video_id=row.video_id,
            clip_id=row.clip_id,
            clip_title=clip_title,
            processing_job_id=row.processing_job_id,
            template_id=row.template_id,
            subtitle_track_id=row.subtitle_track_id,
            status=ExportJobStatus(row.status),
            current_stage=row.current_stage,
            progress_pct=row.progress_pct,
            eta_seconds=row.eta_seconds,
            fps=row.fps,
            out_time_ms=row.out_time_ms,
            source_start_ms=row.source_start_ms,
            source_end_ms=row.source_end_ms,
            concat_segments=concat_segments,
            aspect_ratio=ExportAspectRatio(row.aspect_ratio),
            resolution=ExportResolution(row.resolution),
            output_format=ExportOutputFormat(row.output_format),
            quality_preset=ExportQualityPreset(row.quality_preset),
            burn_subtitles=row.burn_subtitles,
            export_srt_sidecar=row.export_srt_sidecar,
            template_snapshot=dict(row.template_snapshot or {}),
            output_size_bytes=row.output_size_bytes,
            output_duration_ms=row.output_duration_ms,
            output_width=row.output_width,
            output_height=row.output_height,
            output_sha256=row.output_sha256,
            output_codec_video=row.output_codec_video,
            output_codec_audio=row.output_codec_audio,
            quality_report=quality_report,
            warnings=list(row.warnings or []),
            error_code=row.error_code,
            error_message=row.error_message,
            download_ready=download_ready,
            srt_ready=srt_ready,
            created_at=row.created_at,
            updated_at=row.updated_at,
            completed_at=row.completed_at,
        )
