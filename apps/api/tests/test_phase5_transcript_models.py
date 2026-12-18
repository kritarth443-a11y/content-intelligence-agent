from __future__ import annotations

import ast
from pathlib import Path
import unittest

from app.domain.ingestion import TranscriptStatus
from app.infrastructure.db.models import Transcript, TranscriptSegment


class Phase5TranscriptModelTests(unittest.TestCase):
    def test_transcript_status_enum_values(self) -> None:
        self.assertEqual(
            {status.value for status in TranscriptStatus},
            {"queued", "processing", "completed", "failed", "cancelled"},
        )

    def test_transcript_and_segment_sqlalchemy_metadata(self) -> None:
        t_table = Transcript.__table__
        s_table = TranscriptSegment.__table__

        self.assertEqual(t_table.name, "transcripts")
        self.assertEqual(s_table.name, "transcript_segments")

        for col in (
            "id",
            "project_id",
            "video_id",
            "audio_asset_id",
            "provider",
            "model_name",
            "language",
            "language_probability",
            "status",
            "duration_ms",
            "segment_count",
            "word_count",
            "warnings_json",
            "limitation_note",
            "error_code",
            "error_message",
        ):
            self.assertIn(col, t_table.c)

        for col in (
            "id",
            "transcript_id",
            "segment_index",
            "start_ms",
            "end_ms",
            "text",
            "language",
            "avg_logprob",
            "confidence",
            "no_speech_prob",
            "speaker_label",
        ):
            self.assertIn(col, s_table.c)

        t_fk_targets = {fk.target_fullname for fk in t_table.foreign_keys}
        self.assertEqual(t_fk_targets, {"projects.id", "videos.id", "video_assets.id"})

        s_fk_targets = {fk.target_fullname for fk in s_table.foreign_keys}
        self.assertEqual(s_fk_targets, {"transcripts.id"})

        s_constraint_names = {c.name for c in s_table.constraints if c.name}
        self.assertIn("uq_transcript_segments_order", s_constraint_names)
        self.assertTrue(any("end_gte_start" in name for name in s_constraint_names))
        self.assertTrue(any("confidence_range" in name for name in s_constraint_names))

        t_index_names = {idx.name for idx in t_table.indexes}
        self.assertIn("ix_transcripts_project_id", t_index_names)
        self.assertIn("ix_transcripts_video_id", t_index_names)
        self.assertIn("ix_transcripts_status", t_index_names)

        s_index_names = {idx.name for idx in s_table.indexes}
        self.assertIn("ix_transcript_segments_transcript_id_start_ms", s_index_names)

    def test_alembic_0003_chains_strictly_from_0002_with_downgrade(self) -> None:
        mig_path = (
            Path(__file__).resolve().parents[1]
            / "alembic"
            / "versions"
            / "0003_phase5_transcription_tables.py"
        )
        self.assertTrue(mig_path.is_file())
        source = mig_path.read_text(encoding="utf-8")
        tree = ast.parse(source, filename=str(mig_path))

        self.assertIn('revision: str = "0003_phase5_transcription_tables"', source)
        self.assertIn('down_revision: Union[str, Sequence[str], None] = "0002_phase3_ingestion_tables"', source)

        func_names = {
            node.name for node in tree.body if isinstance(node, ast.FunctionDef)
        }
        self.assertTrue({"upgrade", "downgrade"}.issubset(func_names))


if __name__ == "__main__":
    unittest.main()
