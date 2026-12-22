from __future__ import annotations

import ast
from pathlib import Path
import sys
import unittest

from sqlalchemy import CheckConstraint

API_ROOT = Path(__file__).resolve().parents[1]
if str(API_ROOT) not in sys.path:
    sys.path.insert(0, str(API_ROOT))

from app.domain.ingestion import (  # noqa: E402
    PublishingApprovalStatus,
    PublishingChangeType,
    PublishingPlatform,
    PublishingStatus,
    PublishingTone,
    PublishingVideoPurpose,
)
from app.infrastructure.db.models import (  # noqa: E402
    LLMUsageRecord,
    PublishingPackage,
    PublishingRevision,
)


class Phase8PublishingModelsTests(unittest.TestCase):
    def test_publishing_tables_and_columns_registered(self) -> None:
        pkg_cols = set(PublishingPackage.__table__.columns.keys())
        self.assertTrue(
            {
                "id",
                "workspace_id",
                "project_id",
                "video_id",
                "transcript_id",
                "clip_id",
                "analysis_id",
                "status",
                "approval_status",
                "approved_at",
                "warnings_acknowledged",
                "video_purpose",
                "target_platforms",
                "tone",
                "audience",
                "provider",
                "model",
                "prompt_version",
                "schema_version",
                "revision_number",
                "hooks",
                "titles",
                "captions",
                "description",
                "hashtags",
                "ctas",
                "ai_baseline_snapshot",
                "user_edited_sections",
                "validation_warnings",
                "is_edited",
                "error_code",
            }.issubset(pkg_cols)
        )
        self.assertTrue(
            {
                "workspaces.id",
                "projects.id",
                "videos.id",
                "transcripts.id",
                "clip_candidates.id",
                "content_analyses.id",
            }.issubset({fk.target_fullname for fk in PublishingPackage.__table__.foreign_keys})
        )

        rev_cols = set(PublishingRevision.__table__.columns.keys())
        self.assertTrue(
            {
                "id",
                "publishing_package_id",
                "workspace_id",
                "revision_number",
                "change_type",
                "changed_sections",
                "snapshot",
                "note",
                "created_at",
            }.issubset(rev_cols)
        )
        self.assertEqual(
            {fk.target_fullname for fk in PublishingRevision.__table__.foreign_keys},
            {"publishing_packages.id", "workspaces.id"},
        )

    def test_llm_usage_record_supports_phase8_stages_and_fk(self) -> None:
        usage_cols = set(LLMUsageRecord.__table__.columns.keys())
        self.assertIn("publishing_package_id", usage_cols)
        self.assertTrue(LLMUsageRecord.__table__.columns["publishing_package_id"].nullable)
        self.assertIn(
            "publishing_packages.id",
            {fk.target_fullname for fk in LLMUsageRecord.__table__.foreign_keys},
        )
        stage_checks = [
            str(constraint.sqltext)
            for constraint in LLMUsageRecord.__table__.constraints
            if isinstance(constraint, CheckConstraint) and "stage IN" in str(constraint.sqltext)
        ]
        self.assertEqual(len(stage_checks), 1)
        for expected_stage in (
            "map",
            "reduce",
            "repair",
            "single_pass",
            "clip_scoring",
            "clip_repair",
            "publishing_full",
            "publishing_section",
            "publishing_repair",
        ):
            self.assertIn(expected_stage, stage_checks[0])

    def test_enums_match_expected_values(self) -> None:
        self.assertEqual(
            [s.value for s in PublishingStatus],
            ["queued", "processing", "completed", "failed", "cancelled", "retrying"],
        )
        self.assertEqual(
            [s.value for s in PublishingApprovalStatus],
            ["draft", "approved", "needs_revision"],
        )
        self.assertEqual(
            [s.value for s in PublishingVideoPurpose],
            [
                "educational",
                "commentary",
                "storytelling",
                "product_demo",
                "podcast_interview",
                "tutorial",
                "news_analysis",
                "general",
            ],
        )
        self.assertEqual(
            [s.value for s in PublishingPlatform],
            [
                "youtube_shorts",
                "instagram_reels",
                "tiktok",
                "linkedin",
                "youtube_long",
                "x_twitter",
            ],
        )
        self.assertEqual(
            [s.value for s in PublishingTone],
            ["neutral", "informative", "conversational", "direct"],
        )
        self.assertEqual(
            [s.value for s in PublishingChangeType],
            ["ai_generated", "ai_regenerated_section", "user_saved", "approved", "reverted"],
        )

    def test_alembic_0006_chains_from_0005_and_is_reversible(self) -> None:
        mig_path = (
            API_ROOT / "alembic" / "versions" / "0006_phase8_publishing_tables.py"
        )
        self.assertTrue(mig_path.is_file())
        source = mig_path.read_text(encoding="utf-8")
        tree = ast.parse(source, filename=str(mig_path))
        self.assertIn('revision: str = "0006_phase8_publishing_tables"', source)
        self.assertIn('down_revision: Union[str, Sequence[str], None] = "0005_phase7_clip_intelligence_tables"', source)
        funcs = {n.name for n in tree.body if isinstance(n, ast.FunctionDef)}
        self.assertTrue({"upgrade", "downgrade"}.issubset(funcs))


if __name__ == "__main__":
    unittest.main()
