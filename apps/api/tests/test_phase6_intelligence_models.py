from __future__ import annotations

import ast
from pathlib import Path
import unittest

from sqlalchemy import Numeric

from app.domain.ingestion import AnalysisStatus, ReviewDecisionStatus
from app.infrastructure.db.models import ContentAnalysis, LLMUsageRecord


class Phase6ModelAndMigrationTests(unittest.TestCase):
    def test_status_enums_and_sqlalchemy_metadata(self) -> None:
        self.assertEqual(
            {s.value for s in AnalysisStatus},
            {"queued", "processing", "completed", "failed", "cancelled", "retrying"},
        )
        self.assertEqual(
            {s.value for s in ReviewDecisionStatus},
            {"pending", "approved", "dismissed"},
        )

        ca = ContentAnalysis.__table__
        usage = LLMUsageRecord.__table__
        self.assertEqual(ca.name, "content_analyses")
        self.assertEqual(usage.name, "llm_usage_records")

        for col in (
            "workspace_id",
            "project_id",
            "video_id",
            "transcript_id",
            "status",
            "provider",
            "model",
            "prompt_version",
            "schema_version",
            "overall_summary",
            "topics",
            "key_moments",
            "repeated_sections",
            "unnecessary_sections",
            "important_timestamps",
            "uncertainty_notes",
            "validation_warnings",
            "human_review_state",
            "is_complete",
        ):
            self.assertIn(col, ca.c)

        for col in (
            "workspace_id",
            "analysis_id",
            "job_id",
            "stage",
            "provider",
            "model",
            "input_tokens",
            "output_tokens",
            "estimated_cost_usd",
            "latency_ms",
            "status",
            "error_code",
        ):
            self.assertIn(col, usage.c)

        cost_col_type = usage.c.estimated_cost_usd.type
        self.assertIsInstance(cost_col_type, Numeric)
        self.assertEqual((cost_col_type.precision, cost_col_type.scale), (12, 8))

        self.assertEqual(
            {fk.target_fullname for fk in ca.foreign_keys},
            {"workspaces.id", "projects.id", "videos.id", "transcripts.id"},
        )
        self.assertTrue(
            {"workspaces.id", "content_analyses.id", "processing_jobs.id"}.issubset(
                {fk.target_fullname for fk in usage.foreign_keys}
            )
        )

    def test_alembic_0004_chains_strictly_from_0003_with_downgrade(self) -> None:
        mig_path = (
            Path(__file__).resolve().parents[1]
            / "alembic"
            / "versions"
            / "0004_phase6_content_intelligence_tables.py"
        )
        self.assertTrue(mig_path.is_file())
        source = mig_path.read_text(encoding="utf-8")
        tree = ast.parse(source, filename=str(mig_path))
        self.assertIn('revision: str = "0004_phase6_content_intelligence_tables"', source)
        self.assertIn('down_revision: Union[str, Sequence[str], None] = "0003_phase5_transcription_tables"', source)
        funcs = {n.name for n in tree.body if isinstance(n, ast.FunctionDef)}
        self.assertTrue({"upgrade", "downgrade"}.issubset(funcs))


if __name__ == "__main__":
    unittest.main()
