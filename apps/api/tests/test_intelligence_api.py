from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
import importlib.util
from pathlib import Path
import ast
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, patch
import uuid

from app.api.v1.schemas import (
    AnalyzeContentRequest,
    ContentAnalysisDetailResponse,
    ContentAnalysisTriggerResponse,
    FindingReviewRequest,
    LLMUsageSummaryResponse,
)
from app.core.exceptions import NotFoundError
from app.domain.ingestion import AnalysisStatus, PipelineJobStatus, ReviewDecisionStatus

_HAS_PYDANTIC_SETTINGS = importlib.util.find_spec("pydantic_settings") is not None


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


class Phase6ApiTests(unittest.IsolatedAsyncioTestCase):
    def test_no_worker_imports_in_intelligence_api_and_schemas_valid(self) -> None:
        api_root = Path(__file__).resolve().parents[1] / "app"
        for py_file in api_root.rglob("*.py"):
            tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
            for node in ast.walk(tree):
                if isinstance(node, ast.ImportFrom) and node.module:
                    self.assertFalse(node.module.startswith("apps.worker"))
                    self.assertFalse(node.module.startswith("app.intelligence"))

        req = AnalyzeContentRequest(force_rerun=True)
        self.assertTrue(req.force_rerun)
        rev = FindingReviewRequest(decision=ReviewDecisionStatus.APPROVED, note="Good trim point")
        self.assertEqual(rev.decision, ReviewDecisionStatus.APPROVED)

    @unittest.skipUnless(_HAS_PYDANTIC_SETTINGS, "pydantic_settings not installed on host")
    async def test_intelligence_service_review_and_cost_rounding(self) -> None:
        from app.core.config import Settings
        from app.infrastructure.storage.base import StorageBackend
        from app.services.intelligence_service import IntelligenceService

        ws_id = uuid.uuid4()
        proj_id = uuid.uuid4()
        vid_id = uuid.uuid4()
        analysis_id = uuid.uuid4()
        now = datetime.now(timezone.utc)

        analysis_obj = SimpleNamespace(
            id=analysis_id,
            workspace_id=ws_id,
            project_id=proj_id,
            video_id=vid_id,
            transcript_id=uuid.uuid4(),
            status="completed",
            provider="gemini",
            model="gemini-2.5-flash",
            prompt_version="p6-v1",
            schema_version="1.0.0",
            overall_summary="Summary",
            overall_confidence=0.85,
            uncertainty_notes=[],
            validation_warnings=[],
            topics=[],
            key_moments=[],
            repeated_sections=[],
            unnecessary_sections=[{"id": "unn-1"}],
            important_timestamps=[],
            human_review_state={},
            is_complete=True,
            error_code=None,
            error_message=None,
            created_at=now,
            updated_at=now,
        )

        mock_session = AsyncMock()
        mock_session.execute = AsyncMock(
            side_effect=[
                _FakeResult(single=SimpleNamespace(id=vid_id, project_id=proj_id)),
                _FakeResult(single=analysis_obj),
                _FakeResult(single=SimpleNamespace(id=vid_id, project_id=proj_id)),
                _FakeResult(single=analysis_obj),
            ]
        )
        service = IntelligenceService(
            mock_session,
            AsyncMock(spec=StorageBackend),
            AsyncMock(),
            Settings(env="test"),
        )

        with patch(
            "app.services.intelligence_service.ProjectService.get_or_create_dev_context",
            new=AsyncMock(return_value=(SimpleNamespace(id=uuid.uuid4()), SimpleNamespace(id=ws_id))),
        ):
            res = await service.review_finding(
                vid_id,
                "unn-1",
                FindingReviewRequest(decision=ReviewDecisionStatus.DISMISSED, note="Keep pause"),
            )
            self.assertEqual(res.decision, ReviewDecisionStatus.DISMISSED)
            self.assertEqual(analysis_obj.human_review_state["unn-1"]["decision"], "dismissed")

            with self.assertRaises(NotFoundError):
                await service.review_finding(
                    vid_id,
                    "missing-finding-id",
                    FindingReviewRequest(decision=ReviewDecisionStatus.APPROVED),
                )

    def test_usage_summary_decimal_rounding_precision(self) -> None:
        summary = LLMUsageSummaryResponse(
            video_id=uuid.uuid4(),
            analysis_id=uuid.uuid4(),
            call_count=2,
            total_input_tokens=1500,
            total_output_tokens=500,
            total_estimated_cost_usd=(Decimal("0.00012345") + Decimal("0.00023456")).quantize(
                Decimal("0.00000001")
            ),
        )
        self.assertEqual(summary.total_estimated_cost_usd, Decimal("0.00035801"))


if __name__ == "__main__":
    unittest.main()
