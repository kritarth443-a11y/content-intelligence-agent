from __future__ import annotations

import importlib.util
from pathlib import Path
import unittest

from app.domain.ingestion import (
    StyleActionStatus,
    StyleBlueprintStatus,
    StyleCoachingStatus,
    StyleReferenceVideoStatus,
)
from app.infrastructure.db.models import (
    LLMUsageRecord,
    StyleBlueprint,
    StyleCoachingReport,
    StyleReferenceVideo,
)


class Phase115StyleCoachModelsAndMigrationTests(unittest.TestCase):
    def test_enums_and_tables_registered(self) -> None:
        self.assertEqual(StyleBlueprintStatus.READY.value, "ready")
        self.assertEqual(StyleReferenceVideoStatus.CLEANED_UP.value, "cleaned_up")
        self.assertEqual(StyleCoachingStatus.COMPLETED.value, "completed")
        self.assertEqual(StyleActionStatus.APPLIED.value, "applied")

        self.assertEqual(StyleBlueprint.__tablename__, "style_blueprints")
        self.assertEqual(StyleReferenceVideo.__tablename__, "style_reference_videos")
        self.assertEqual(StyleCoachingReport.__tablename__, "style_coaching_reports")

        usage_cols = set(LLMUsageRecord.__table__.columns.keys())
        self.assertIn("style_blueprint_id", usage_cols)
        self.assertIn("style_coaching_report_id", usage_cols)

    def test_alembic_0009_chains_from_0008_with_downgrade(self) -> None:
        import ast

        mig_path = (
            Path(__file__).resolve().parents[1]
            / "alembic"
            / "versions"
            / "0009_phase11_5_style_coach_tables.py"
        )
        source = mig_path.read_text(encoding="utf-8")
        tree = ast.parse(source, filename=str(mig_path))
        self.assertIn('revision: str = "0009_phase11_5_style_coach_tables"', source)
        self.assertIn(
            'down_revision: Union[str, Sequence[str], None] = "0008_phase10_auth_workspace_quota_tables"',
            source,
        )
        fn_names = {node.name for node in ast.walk(tree) if isinstance(node, ast.FunctionDef)}
        self.assertIn("upgrade", fn_names)
        self.assertIn("downgrade", fn_names)


if __name__ == "__main__":
    unittest.main()
