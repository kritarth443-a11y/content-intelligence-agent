from __future__ import annotations

import ast
from datetime import datetime, timezone
from decimal import Decimal
import importlib.util
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
import uuid

API_ROOT = Path(__file__).resolve().parents[1]
if str(API_ROOT) not in sys.path:
    sys.path.insert(0, str(API_ROOT))

from pydantic import ValidationError  # noqa: E402

from app.api.v1.schemas import (  # noqa: E402
    ClipCandidateListResponse,
    DiscoverClipsRequest,
    ReviewClipRequest,
    UpdateClipBoundariesRequest,
)
from app.domain.clip_scoring import (  # noqa: E402
    CLIP_RUBRIC_WEIGHTS,
    compute_duration_suitability,
    compute_overlap_warnings,
    compute_weighted_overall_score,
)
from app.domain.ingestion import ClipReviewStatus  # noqa: E402

_HAS_PYDANTIC_SETTINGS = importlib.util.find_spec("pydantic_settings") is not None


class Phase7ClipsApiStaticAndMathTests(unittest.TestCase):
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

    def test_api_domain_clip_scoring_math_and_overlap_warnings(self) -> None:
        self.assertAlmostEqual(sum(CLIP_RUBRIC_WEIGHTS.values()), 1.0, places=9)
        in_score, _ = compute_duration_suitability(35_000, target_min_ms=20_000, target_max_ms=60_000)
        self.assertEqual(in_score, 100.0)
        overall = compute_weighted_overall_score(
            {
                "hook_strength": 80,
                "context_completeness": 80,
                "standalone_value": 80,
                "information_density": 80,
                "storytelling_quality": 80,
                "opening_and_ending_quality": 80,
                "duration_suitability": 80,
            }
        )
        self.assertEqual(overall, 80.0)
        warnings = compute_overlap_warnings(0, 30_000, [(2, 5_000, 30_000)])
        self.assertEqual(len(warnings), 1)
        self.assertIn("Clip #2", warnings[0])

    def test_phase7_request_schema_validations(self) -> None:
        req = DiscoverClipsRequest(
            target_min_duration_ms=15_000,
            target_max_duration_ms=45_000,
            max_candidates=10,
        )
        self.assertEqual(req.max_candidates, 10)

        with self.assertRaises(ValidationError):
            DiscoverClipsRequest(target_min_duration_ms=50_000, target_max_duration_ms=30_000)

        with self.assertRaises(ValidationError):
            UpdateClipBoundariesRequest(start_ms=15_000, end_ms=15_000)

        rev = ReviewClipRequest(decision=ClipReviewStatus.APPROVED)
        self.assertEqual(rev.decision, ClipReviewStatus.APPROVED)
        self.assertTrue(hasattr(ClipCandidateListResponse, "model_validate"))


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


@unittest.skipUnless(_HAS_PYDANTIC_SETTINGS, "pydantic_settings required for ClipService tests")
class Phase7ClipServiceTests(unittest.IsolatedAsyncioTestCase):
    async def test_boundary_update_reset_and_review(self) -> None:
        from unittest.mock import AsyncMock
        from app.services.clip_service import ClipService

        now = datetime.now(timezone.utc)
        vid = uuid.uuid4()
        pid = uuid.uuid4()
        wid = uuid.uuid4()
        tid = uuid.uuid4()
        run_id = uuid.uuid4()
        cand_id = uuid.uuid4()

        video = SimpleNamespace(id=vid, project_id=pid, duration_ms=120_000)
        workspace = SimpleNamespace(id=wid)
        clip_run = SimpleNamespace(
            id=run_id,
            workspace_id=wid,
            project_id=pid,
            video_id=vid,
            transcript_id=tid,
            analysis_id=None,
            status="completed",
            provider="fake",
            model="fake-clips-v1",
            prompt_version="p7-v1",
            schema_version="1.0.0",
            source_mode="transcript_fallback",
            target_min_duration_ms=20_000,
            target_max_duration_ms=60_000,
            max_candidates=12,
            input_fingerprint="abc",
            candidate_count=1,
            suppressed_count=0,
            rubric_weights_json=dict(CLIP_RUBRIC_WEIGHTS),
            warnings_json=[],
            error_code=None,
            error_message=None,
            created_at=now,
            updated_at=now,
        )
        candidate = SimpleNamespace(
            id=cand_id,
            clip_run_id=run_id,
            workspace_id=wid,
            project_id=pid,
            video_id=vid,
            rank_order=1,
            candidate_index=0,
            source_type="transcript_fallback",
            start_ms=10_000,
            end_ms=40_000,
            original_start_ms=10_000,
            original_end_ms=40_000,
            duration_ms=30_000,
            title_hint="Test clip",
            opening_hook_excerpt="Hook line.",
            transcript_excerpt="Full excerpt.",
            segment_ids=["s1"],
            structure_markers={
                "opening_start_ms": 10000,
                "opening_end_ms": 15000,
                "context_start_ms": 15000,
                "context_end_ms": 20000,
                "main_point_start_ms": 20000,
                "main_point_end_ms": 35000,
                "ending_start_ms": 35000,
                "ending_end_ms": 40000,
            },
            scores_json={
                "hook_strength": 80.0,
                "context_completeness": 80.0,
                "standalone_value": 80.0,
                "information_density": 80.0,
                "storytelling_quality": 80.0,
                "opening_and_ending_quality": 80.0,
                "duration_suitability": 100.0,
                "score_reasoning": {},
            },
            overall_score=82.0,
            strengths=["Good hook"],
            weaknesses=["Check ending"],
            boundary_warnings=[],
            overlap_warnings=[],
            is_suppressed=False,
            suppressed_by_candidate_id=None,
            suppression_reason=None,
            review_status="pending",
            reviewed_at=None,
            boundary_adjusted=False,
            created_at=now,
            updated_at=now,
        )
        segments = [
            SimpleNamespace(id=uuid.uuid4(), start_ms=8_000, end_ms=20_000, text="Lead in."),
            SimpleNamespace(id=uuid.uuid4(), start_ms=20_000, end_ms=42_000, text="Main payoff."),
        ]

        session = AsyncMock()
        session.execute = AsyncMock(
            side_effect=[
                _FakeResult(single=video),  # _require_owned_video
                _FakeResult(single=candidate),  # _require_owned_candidate
                _FakeResult(single=clip_run),  # _require_run
                _FakeResult(items=segments),  # _load_transcript_segments
                _FakeResult(items=[]),  # sibling candidates
                _FakeResult(single=video),  # review_clip _require_owned_video
                _FakeResult(single=candidate),  # review_clip _require_owned_candidate
            ]
        )

        service = ClipService(
            session=session,
            storage=AsyncMock(),
            dispatcher=AsyncMock(),
            settings=SimpleNamespace(arq_max_tries=3),
        )
        service._require_owned_video = AsyncMock(return_value=(video, wid))  # type: ignore[method-assign]
        # Replace execute sequence without consuming video query inside helper
        session.execute = AsyncMock(
            side_effect=[
                _FakeResult(single=candidate),
                _FakeResult(single=clip_run),
                _FakeResult(items=segments),
                _FakeResult(items=[]),
                _FakeResult(single=candidate),
            ]
        )

        updated = await service.update_clip_boundaries(
            vid,
            cand_id,
            UpdateClipBoundariesRequest(start_ms=9_000, end_ms=41_000, snap_to_segments=True),
        )
        self.assertEqual(updated.start_ms, 8_000)
        self.assertEqual(updated.end_ms, 42_000)
        self.assertTrue(updated.boundary_adjusted)

        reviewed = await service.review_clip(
            vid,
            cand_id,
            ReviewClipRequest(decision=ClipReviewStatus.APPROVED),
        )
        self.assertEqual(reviewed.review_status, ClipReviewStatus.APPROVED)
        self.assertIsNotNone(reviewed.reviewed_at)


if __name__ == "__main__":
    unittest.main()
