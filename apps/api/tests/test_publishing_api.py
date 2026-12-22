from __future__ import annotations

import ast
from datetime import datetime, timezone
from decimal import Decimal
import importlib.util
import json
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock
import uuid

API_ROOT = Path(__file__).resolve().parents[1]
if str(API_ROOT) not in sys.path:
    sys.path.insert(0, str(API_ROOT))

from pydantic import ValidationError  # noqa: E402

from app.api.v1.schemas import (  # noqa: E402
    ApprovePublishingRequest,
    GeneratePublishingRequest,
    RegeneratePublishingRequest,
    RevertPublishingRequest,
    UpdatePublishingDraftRequest,
)
from app.domain.ingestion import PublishingApprovalStatus, PublishingVideoPurpose  # noqa: E402
from app.domain.publishing_rules import validate_and_recompute_publishing_draft  # noqa: E402
from app.services.publishing_export import (  # noqa: E402
    export_project_bundle,
    export_single_package,
    sanitize_export_filename,
)

_HAS_PYDANTIC_SETTINGS = importlib.util.find_spec("pydantic_settings") is not None


class Phase8ApiBoundaryAndRulesTests(unittest.TestCase):
    def test_zero_worker_imports_inside_apps_api(self) -> None:
        app_dir = API_ROOT / "app"
        for py_file in app_dir.rglob("*.py"):
            tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        self.assertFalse(
                            alias.name.startswith("apps.worker"),
                            f"Forbidden worker import in {py_file}: {alias.name}",
                        )
                elif isinstance(node, ast.ImportFrom) and node.module:
                    self.assertFalse(
                        node.module.startswith("apps.worker"),
                        f"Forbidden worker import in {py_file}: {node.module}",
                    )

    def test_request_schemas_and_draft_recomputation_rules(self) -> None:
        req = GeneratePublishingRequest(
            video_purpose=PublishingVideoPurpose.TUTORIAL,
            audience="Creators",
        )
        self.assertEqual(req.video_purpose, PublishingVideoPurpose.TUTORIAL)

        with self.assertRaises(ValidationError):
            UpdatePublishingDraftRequest()

        with self.assertRaises(ValidationError):
            RevertPublishingRequest(target="revision", revision_id=None)

        regen = RegeneratePublishingRequest(section="hooks", overwrite_user_edits=False)
        self.assertEqual(regen.section, "hooks")

        recomputed = validate_and_recompute_publishing_draft(
            hooks=[
                {
                    "id": "h1",
                    "style": "question",
                    "text": "Guaranteed viral audio trick for creators?",
                    "grounded_segment_ids": ["seg-1"],
                    "rationale": "Question opener",
                }
            ],
            titles=[
                {
                    "id": "t1",
                    "platform": "youtube_shorts",
                    "audience_focus": "Creators",
                    "text": "A" * 105,
                    "char_count": 3,
                    "platform_limit_status": "within_limit",
                    "grounded_segment_ids": ["seg-1"],
                }
            ],
            captions={
                "short": {"text": "Short caption.", "char_count": 0, "grounded_segment_ids": []},
                "long": {"text": "87% of teams ignore this.", "char_count": 0, "grounded_segment_ids": []},
                "informative": {"text": "Informative summary.", "char_count": 0, "grounded_segment_ids": []},
                "conversational": {"text": "What do you think?", "char_count": 0, "grounded_segment_ids": []},
                "platform_specific": {
                    "x_twitter": {
                        "platform": "x_twitter",
                        "text": "X" * 260,
                        "char_count": 0,
                        "platform_limit_status": "within_limit",
                        "grounded_segment_ids": [],
                    }
                },
            },
            description={
                "text": "Grounded walkthrough.",
                "summary_bullets": ["Point 1"],
                "grounded_segment_ids": [],
                "unsupported_claim_flags": [],
            },
            hashtags={
                "tags": [
                    {"tag": "#viral", "category": "broad", "relevance_reason": "Spam"},
                    {"tag": "AudioPrep", "category": "topic", "relevance_reason": "Core"},
                    {"tag": "#audioprep", "category": "topic", "relevance_reason": "Dup"},
                ],
                "platform_sets": {"youtube_shorts": ["#viral", "#AudioPrep"]},
                "rejected_tags": [],
            },
            ctas=[
                {
                    "id": "c1",
                    "cta_type": "save_reference",
                    "text": "Save this reference.",
                    "fits_purpose_reason": "Educational",
                }
            ],
            target_platforms=["youtube_shorts", "x_twitter"],
            source_corpus="Standardize audio prep before running Whisper.",
        )

        self.assertEqual(recomputed["titles"][0]["char_count"], 105)
        self.assertEqual(recomputed["titles"][0]["platform_limit_status"], "over_limit")
        self.assertEqual(
            recomputed["captions"]["platform_specific"]["x_twitter"]["platform_limit_status"],
            "near_limit",
        )
        self.assertNotIn("guaranteed viral", recomputed["hooks"][0]["text"].lower())
        self.assertEqual([t["tag"] for t in recomputed["hashtags"]["tags"]], ["#AudioPrep"])
        self.assertTrue(any("87%" in flag for flag in recomputed["unsupported_claim_flags"]))

    def test_api_side_export_serializers_and_filename_hygiene(self) -> None:
        safe = sanitize_export_filename("..\\..\\secret\r\nHeader: bad", "md")
        self.assertNotIn("..", safe)
        self.assertNotIn("\r", safe)
        self.assertNotIn("\n", safe)
        self.assertTrue(safe.endswith(".md"))

        pkg = {
            "publishing_package_id": "pkg-1",
            "clip_id": "clip-1",
            "clip_title": "Audio Prep UTF-8 — Café",
            "approval_status": "approved",
            "video_purpose": "tutorial",
            "tone": "informative",
            "revision_number": 2,
            "provider": "fake",
            "model": "fake-publishing-v1",
            "hooks": [{"style": "question", "text": "Why 16 kHz?", "rationale": "Core"}],
            "titles": [{"platform": "youtube_shorts", "char_count": 10, "platform_limit_status": "within_limit", "text": "Audio Prep"}],
            "captions": {
                "short": {"text": "Short note", "char_count": 10},
                "long": {"text": "Long note", "char_count": 9},
                "informative": {"text": "Info note", "char_count": 9},
                "conversational": {"text": "Chat note", "char_count": 9},
                "platform_specific": {},
            },
            "description": {"text": "Desc", "summary_bullets": ["B1"], "unsupported_claim_flags": []},
            "hashtags": {"tags": [{"tag": "#AudioPrep"}], "platform_sets": {"youtube_shorts": ["#AudioPrep"]}},
            "ctas": [{"cta_type": "save_reference", "text": "Save this", "fits_purpose_reason": "Reference"}],
            "validation_warnings": [],
        }

        for fmt in ("md", "txt", "json"):
            content, mime, filename = export_single_package(pkg, fmt)  # type: ignore[arg-type]
            self.assertIn("charset=utf-8", mime)
            self.assertTrue(filename.endswith(f".{fmt}"))
            if fmt == "json":
                self.assertEqual(json.loads(content)["clip_id"], "clip-1")

        bundle, _, bundle_name = export_project_bundle("Project Alpha", [pkg], "txt")
        self.assertIn("PUBLISHING BUNDLE", bundle)
        self.assertEqual(bundle_name, "project-alpha-publishing-bundle.txt")


class _FakeResult:
    def __init__(self, *, single: object = None, items: list[object] | None = None) -> None:
        self._single = single
        self._items = items or []

    def scalar_one_or_none(self) -> object:
        return self._single

    def scalars(self) -> _FakeResult:
        return self

    def all(self) -> list[object]:
        return self._items


@unittest.skipUnless(_HAS_PYDANTIC_SETTINGS, "pydantic_settings required for PublishingService tests")
class Phase8PublishingServiceTests(unittest.IsolatedAsyncioTestCase):
    async def test_generate_and_regenerate_create_schema_valid_processing_jobs(self) -> None:
        from app.infrastructure.db.models import ProcessingJob
        from app.services.publishing_service import PublishingService

        wid, pid, vid, tid, cid = (uuid.uuid4() for _ in range(5))
        clip = SimpleNamespace(
            id=cid,
            workspace_id=wid,
            project_id=pid,
            video_id=vid,
            review_status="approved",
            title_hint="Audio Prep",
            opening_hook_excerpt="Keep audio consistent.",
            transcript_excerpt="Keep audio consistent.",
            segment_ids=[],
        )
        video = SimpleNamespace(id=vid, project_id=pid)
        project = SimpleNamespace(id=pid, title="Creator Project")
        transcript = SimpleNamespace(id=tid, video_id=vid, status="completed")

        def build_service(package: object | None = None) -> tuple[PublishingService, list[object]]:
            session = AsyncMock()
            added: list[object] = []

            def add(obj: object) -> None:
                if getattr(obj, "id", None) is None:
                    setattr(obj, "id", uuid.uuid4())
                added.append(obj)

            session.add = add
            session.flush = AsyncMock()
            session.commit = AsyncMock()
            service = PublishingService(
                session=session,
                storage=AsyncMock(),
                dispatcher=AsyncMock(),
                settings=SimpleNamespace(arq_max_tries=3, llm_provider="fake"),
            )
            service._require_owned_clip = AsyncMock(return_value=(clip, video, project, wid))  # type: ignore[method-assign]
            service._require_completed_transcript = AsyncMock(return_value=transcript)  # type: ignore[method-assign]
            service._get_active_publishing_job = AsyncMock(return_value=None)  # type: ignore[method-assign]
            service._get_latest_completed_analysis = AsyncMock(return_value=None)  # type: ignore[method-assign]
            service._get_latest_package_row = AsyncMock(return_value=package)  # type: ignore[method-assign]
            service._require_latest_package = AsyncMock(return_value=package)  # type: ignore[method-assign]
            return service, added

        service, added = build_service()
        await service.trigger_generate_publishing(
            cid, GeneratePublishingRequest(target_platforms=["youtube_shorts"])
        )
        generated_jobs = [obj for obj in added if isinstance(obj, ProcessingJob)]
        self.assertEqual(len(generated_jobs), 1)
        self.assertEqual(generated_jobs[0].attempt, 1)

        package = SimpleNamespace(
            id=uuid.uuid4(),
            analysis_id=None,
            user_edited_sections=[],
            video_purpose="educational",
            target_platforms=["youtube_shorts"],
            tone="informative",
            audience=None,
            status="completed",
            error_code=None,
            error_message=None,
        )
        service, added = build_service(package)
        await service.regenerate_publishing(
            cid, RegeneratePublishingRequest(section="hooks", overwrite_user_edits=True)
        )
        regenerated_jobs = [obj for obj in added if isinstance(obj, ProcessingJob)]
        self.assertEqual(len(regenerated_jobs), 1)
        self.assertEqual(regenerated_jobs[0].attempt, 1)

    async def test_service_blocks_unapproved_clip_enforces_409_conflict_and_supports_draft_approval_revert(self) -> None:
        from app.core.exceptions import ConflictError
        from app.services.publishing_service import PublishingService

        now = datetime.now(timezone.utc)
        wid = uuid.uuid4()
        pid = uuid.uuid4()
        vid = uuid.uuid4()
        tid = uuid.uuid4()
        cid = uuid.uuid4()
        pkg_id = uuid.uuid4()

        pending_clip = SimpleNamespace(
            id=cid,
            workspace_id=wid,
            project_id=pid,
            video_id=vid,
            review_status="pending",
            title_hint="Audio Prep",
            opening_hook_excerpt="Keep 16 kHz mono WAV.",
            transcript_excerpt="Keep 16 kHz mono WAV deterministic.",
            segment_ids=[],
        )
        approved_clip = SimpleNamespace(
            id=cid,
            workspace_id=wid,
            project_id=pid,
            video_id=vid,
            review_status="approved",
            title_hint="Audio Prep",
            opening_hook_excerpt="Keep 16 kHz mono WAV.",
            transcript_excerpt="Keep 16 kHz mono WAV deterministic.",
            segment_ids=[],
        )
        video = SimpleNamespace(id=vid, project_id=pid)
        project = SimpleNamespace(id=pid, title="Creator Project")
        transcript = SimpleNamespace(id=tid, video_id=vid, status="completed")

        baseline = {
            "hooks": [
                {
                    "id": "h1",
                    "style": "direct_value",
                    "text": "Baseline hook",
                    "grounded_segment_ids": [],
                    "rationale": "Baseline",
                }
            ],
            "titles": [
                {
                    "id": "t1",
                    "platform": "youtube_shorts",
                    "audience_focus": "Creators",
                    "text": "Baseline title",
                    "char_count": 14,
                    "platform_limit_status": "within_limit",
                    "grounded_segment_ids": [],
                }
            ],
            "captions": {
                "short": {"text": "Baseline short", "char_count": 14, "grounded_segment_ids": []},
                "long": {"text": "Baseline long", "char_count": 13, "grounded_segment_ids": []},
                "informative": {"text": "Baseline info", "char_count": 13, "grounded_segment_ids": []},
                "conversational": {"text": "Baseline chat", "char_count": 13, "grounded_segment_ids": []},
                "platform_specific": {},
            },
            "description": {
                "text": "Baseline description.",
                "summary_bullets": ["Point 1"],
                "grounded_segment_ids": [],
                "unsupported_claim_flags": ["ungrounded_numeric_claim:99%"],
            },
            "hashtags": {
                "tags": [{"tag": "#AudioPrep", "category": "topic", "relevance_reason": "Topic"}],
                "platform_sets": {"youtube_shorts": ["#AudioPrep"]},
                "rejected_tags": [],
            },
            "ctas": [
                {
                    "id": "c1",
                    "cta_type": "save_reference",
                    "text": "Save this tip.",
                    "fits_purpose_reason": "Reference",
                }
            ],
            "validation_warnings": ["ungrounded_numeric_claim:99%"],
        }

        pkg = SimpleNamespace(
            id=pkg_id,
            workspace_id=wid,
            project_id=pid,
            video_id=vid,
            transcript_id=tid,
            clip_id=cid,
            analysis_id=None,
            status="completed",
            approval_status="approved",
            approved_at=now,
            warnings_acknowledged=True,
            video_purpose="tutorial",
            target_platforms=["youtube_shorts"],
            tone="informative",
            audience="Creators",
            provider="fake",
            model="fake-publishing-v1",
            prompt_version="p8-v1",
            schema_version="1.0.0",
            revision_number=1,
            hooks=list(baseline["hooks"]),
            titles=list(baseline["titles"]),
            captions=dict(baseline["captions"]),
            description=dict(baseline["description"]),
            hashtags=dict(baseline["hashtags"]),
            ctas=list(baseline["ctas"]),
            ai_baseline_snapshot=dict(baseline),
            user_edited_sections=[],
            validation_warnings=list(baseline["validation_warnings"]),
            is_edited=False,
            error_code=None,
            error_message=None,
            created_at=now,
            updated_at=now,
        )

        session = AsyncMock()
        session.add = lambda obj: None
        service = PublishingService(
            session=session,
            storage=AsyncMock(),
            dispatcher=AsyncMock(),
            settings=SimpleNamespace(arq_max_tries=3, llm_provider="fake"),
        )

        # 1. Unapproved clip blocked
        service._require_owned_clip = AsyncMock(return_value=(pending_clip, video, project, wid))  # type: ignore[method-assign]
        with self.assertRaises(ConflictError) as ctx_unapproved:
            await service.trigger_generate_publishing(cid, GeneratePublishingRequest())
        self.assertEqual(ctx_unapproved.exception.code, "clip_not_approved")

        # 2. Saving draft marks edited section, resets prior approval back to draft, increments rev
        service._require_owned_clip = AsyncMock(return_value=(approved_clip, video, project, wid))  # type: ignore[method-assign]
        service._require_latest_package = AsyncMock(return_value=pkg)  # type: ignore[method-assign]
        service._build_source_corpus = AsyncMock(return_value="Keep 16 kHz mono WAV deterministic.")  # type: ignore[method-assign]
        service._get_latest_publishing_job = AsyncMock(return_value=None)  # type: ignore[method-assign]

        saved = await service.save_draft(
            cid,
            UpdatePublishingDraftRequest(
                description={
                    "text": "Creator edited 99% stat description.",
                    "summary_bullets": ["Point 1"],
                    "grounded_segment_ids": [],
                    "unsupported_claim_flags": [],
                }
            ),
        )
        self.assertTrue(saved.is_edited)
        self.assertEqual(saved.user_edited_sections, ["description"])
        self.assertEqual(saved.approval_status, PublishingApprovalStatus.DRAFT)
        self.assertEqual(saved.revision_number, 2)

        # 3. Regenerating edited section without overwrite_user_edits raises 409 Conflict
        service._require_completed_transcript = AsyncMock(return_value=transcript)  # type: ignore[method-assign]
        with self.assertRaises(ConflictError) as ctx_conflict:
            await service.regenerate_publishing(
                cid, RegeneratePublishingRequest(section="description", overwrite_user_edits=False)
            )
        self.assertEqual(ctx_conflict.exception.code, "user_edits_conflict")

        # 4. Approving with ungrounded claim flags fails unless acknowledge_warnings=True
        with self.assertRaises(ConflictError) as ctx_ack:
            await service.update_approval(
                cid,
                ApprovePublishingRequest(
                    approval_status=PublishingApprovalStatus.APPROVED,
                    acknowledge_warnings=False,
                ),
            )
        self.assertEqual(ctx_ack.exception.code, "unacknowledged_claim_warnings")

        approved_res = await service.update_approval(
            cid,
            ApprovePublishingRequest(
                approval_status=PublishingApprovalStatus.APPROVED,
                acknowledge_warnings=True,
            ),
        )
        self.assertEqual(approved_res.approval_status, PublishingApprovalStatus.APPROVED)
        self.assertTrue(approved_res.warnings_acknowledged)

        # 5. Revert to AI baseline clears edited section and resets approval to draft
        reverted = await service.revert_package(
            cid, RevertPublishingRequest(target="ai_baseline", section="description")
        )
        self.assertEqual(reverted.user_edited_sections, [])
        self.assertFalse(reverted.is_edited)
        self.assertEqual(reverted.approval_status, PublishingApprovalStatus.DRAFT)
        self.assertEqual(reverted.description.text, "Baseline description.")

        # 6. Job lookup isolates events strictly to matching clip_id
        other_clip_id = uuid.uuid4()
        job_a = uuid.uuid4()
        job_b = uuid.uuid4()
        iso_session = AsyncMock()
        iso_session.execute = AsyncMock(
            return_value=_FakeResult(
                items=[
                    SimpleNamespace(job_id=job_b, detail_json={"clip_id": str(other_clip_id)}),
                    SimpleNamespace(job_id=job_a, detail_json={"clip_id": str(cid)}),
                ]
            )
        )
        iso_service = PublishingService(
            session=iso_session,
            storage=AsyncMock(),
            dispatcher=AsyncMock(),
            settings=SimpleNamespace(arq_max_tries=3, llm_provider="fake"),
        )
        matched_ids = await iso_service._find_clip_publishing_job_ids(vid, cid)
        self.assertEqual(matched_ids, [job_a])


if __name__ == "__main__":
    unittest.main()
