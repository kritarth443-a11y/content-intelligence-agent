from __future__ import annotations

import ast
import importlib.util
import sys
import unittest
from pathlib import Path

from sqlalchemy import CheckConstraint

API_ROOT = Path(__file__).resolve().parents[1]
if str(API_ROOT) not in sys.path:
    sys.path.insert(0, str(API_ROOT))

from app.domain.ingestion import ClipReviewStatus, ClipRunStatus, ClipSourceType  # noqa: E402
from app.infrastructure.db.models import ClipCandidate, ClipRun, LLMUsageRecord  # noqa: E402

_HAS_ALEMBIC_OP = importlib.util.find_spec("alembic.op") is not None


class Phase7ClipModelsTests(unittest.TestCase):
    def test_clip_tables_and_columns_registered(self) -> None:
        clip_run_cols = set(ClipRun.__table__.columns.keys())
        self.assertTrue(
            {
                "id",
                "workspace_id",
                "project_id",
                "video_id",
                "transcript_id",
                "analysis_id",
                "status",
                "source_mode",
                "target_min_duration_ms",
                "target_max_duration_ms",
                "max_candidates",
                "candidate_count",
                "suppressed_count",
                "rubric_weights_json",
            }.issubset(clip_run_cols)
        )

        candidate_cols = set(ClipCandidate.__table__.columns.keys())
        self.assertTrue(
            {
                "id",
                "clip_run_id",
                "rank_order",
                "candidate_index",
                "source_type",
                "start_ms",
                "end_ms",
                "original_start_ms",
                "original_end_ms",
                "duration_ms",
                "title_hint",
                "opening_hook_excerpt",
                "transcript_excerpt",
                "segment_ids",
                "structure_markers",
                "scores_json",
                "overall_score",
                "strengths",
                "weaknesses",
                "boundary_warnings",
                "overlap_warnings",
                "is_suppressed",
                "suppressed_by_candidate_id",
                "suppression_reason",
                "review_status",
                "boundary_adjusted",
            }.issubset(candidate_cols)
        )

    def test_llm_usage_record_extended_without_breaking_phase6(self) -> None:
        usage_cols = set(LLMUsageRecord.__table__.columns.keys())
        self.assertIn("analysis_id", usage_cols)
        self.assertIn("clip_run_id", usage_cols)
        self.assertTrue(LLMUsageRecord.__table__.columns["analysis_id"].nullable)
        self.assertTrue(LLMUsageRecord.__table__.columns["clip_run_id"].nullable)

        stage_checks = [
            str(constraint.sqltext)
            for constraint in LLMUsageRecord.__table__.constraints
            if isinstance(constraint, CheckConstraint) and "stage IN" in str(constraint.sqltext)
        ]
        self.assertEqual(len(stage_checks), 1)
        for expected_stage in ("map", "reduce", "repair", "single_pass", "clip_scoring", "clip_repair"):
            self.assertIn(expected_stage, stage_checks[0])

    def test_enums_match_expected_values(self) -> None:
        self.assertEqual(
            [item.value for item in ClipReviewStatus],
            ["pending", "approved", "rejected"],
        )
        self.assertEqual(
            [item.value for item in ClipSourceType],
            ["analysis_moment", "topic_segment", "transcript_fallback"],
        )
        self.assertEqual(
            [item.value for item in ClipRunStatus],
            ["queued", "processing", "completed", "failed", "cancelled", "retrying"],
        )

    def test_alembic_0005_chains_from_0004_and_is_reversible(self) -> None:
        mig_path = (
            API_ROOT / "alembic" / "versions" / "0005_phase7_clip_intelligence_tables.py"
        )
        self.assertTrue(mig_path.exists())
        source = mig_path.read_text(encoding="utf-8")
        tree = ast.parse(source, filename=str(mig_path))

        assignments: dict[str, str] = {}
        functions: set[str] = set()
        for node in tree.body:
            if isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
                if isinstance(node.value, ast.Constant) and isinstance(node.value.value, str):
                    assignments[node.target.id] = node.value.value
            elif isinstance(node, ast.Assign):
                for target in node.targets:
                    if isinstance(target, ast.Name) and isinstance(node.value, ast.Constant) and isinstance(node.value.value, str):
                        assignments[target.id] = node.value.value
            elif isinstance(node, ast.FunctionDef):
                functions.add(node.name)

        self.assertEqual(assignments.get("revision"), "0005_phase7_clip_intelligence_tables")
        self.assertEqual(assignments.get("down_revision"), "0004_phase6_content_intelligence_tables")
        self.assertTrue({"upgrade", "downgrade"}.issubset(functions))
        self.assertIn("clip_runs", source)
        self.assertIn("clip_candidates", source)
        self.assertIn("clip_run_id", source)

        if _HAS_ALEMBIC_OP:
            spec = importlib.util.spec_from_file_location("mig_0005", mig_path)
            assert spec is not None and spec.loader is not None
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            self.assertTrue(callable(module.upgrade))
            self.assertTrue(callable(module.downgrade))


if __name__ == "__main__":
    unittest.main()
