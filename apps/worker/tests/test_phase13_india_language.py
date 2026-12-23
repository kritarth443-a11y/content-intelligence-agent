from __future__ import annotations

import ast
import os
from pathlib import Path
import unittest
from unittest.mock import patch

from app.editing.schemas import ALLOWED_FONT_FAMILIES, CaptionStyleConfig, SubtitleCueItem
from app.editing.subtitles import detect_indic_font_family, serialize_cues_to_ass
from app.editing.templates import SYSTEM_TEMPLATE_PRESETS
from app.transcription.exceptions import MissingConfigurationError
from app.transcription.factory import create_transcription_backend
from app.transcription.hinglish import normalize_hinglish_text, validate_transliterated_cues
from app.transcription.india_stt import (
    GeminiTranscribeBackend,
    SarvamSTTBackend,
    _redact,
    map_sarvam_language_code,
)

REPO_ROOT = Path(__file__).resolve().parents[3]


class Phase13IndiaLanguageTests(unittest.TestCase):
    def test_sarvam_language_mapping_and_missing_key(self) -> None:
        self.assertEqual(map_sarvam_language_code("hindi"), "hi-IN")
        self.assertEqual(map_sarvam_language_code("hinglish"), "hi-IN")
        self.assertEqual(map_sarvam_language_code("tamil"), "ta-IN")
        self.assertEqual(map_sarvam_language_code("telugu"), "te-IN")
        self.assertEqual(map_sarvam_language_code("bengali"), "bn-IN")
        self.assertEqual(map_sarvam_language_code("marathi"), "mr-IN")
        self.assertEqual(map_sarvam_language_code("kannada"), "kn-IN")
        self.assertEqual(map_sarvam_language_code("malayalam"), "ml-IN")
        self.assertEqual(map_sarvam_language_code("gujarati"), "gu-IN")
        self.assertEqual(map_sarvam_language_code("english"), "en-IN")
        self.assertEqual(map_sarvam_language_code("auto"), "unknown")

        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(MissingConfigurationError):
                SarvamSTTBackend()

    def test_gemini_transcribe_missing_key_and_json_parse(self) -> None:
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(MissingConfigurationError):
                GeminiTranscribeBackend()

        backend = GeminiTranscribeBackend(api_key="test-secret-key", model_name="gemini-2.5-flash")
        payload = {
            "candidates": [
                {
                    "content": {
                        "parts": [
                            {
                                "text": '{"language": "hinglish", "segments": [{"start_ms": 0, "end_ms": 1500, "text": "Aaj hum Python seekhenge"}]}'
                            }
                        ]
                    }
                }
            ]
        }
        res = backend.parse_response(payload, fallback_language="hinglish")
        self.assertEqual(res.provider, "gemini")
        self.assertEqual(res.language, "hinglish")
        self.assertEqual(len(res.segments), 1)
        self.assertEqual(res.segments[0].end_ms, 1500)

    def test_sarvam_parse_and_secret_redaction(self) -> None:
        backend = SarvamSTTBackend(api_key="sv-secret-999")
        res = backend.parse_response(
            {
                "language_code": "hi-IN",
                "segments": [
                    {"start": 0.0, "end": 2.0, "text": "नमस्ते दोस्तों"},
                    {"start": 1.8, "end": 4.0, "text": "Welcome to class"},
                ],
            },
            fallback_language="hi-IN",
        )
        self.assertEqual(len(res.segments), 2)
        self.assertGreaterEqual(res.segments[1].start_ms, res.segments[0].end_ms)
        self.assertNotIn("sv-secret-999", _redact("error key=sv-secret-999", "sv-secret-999"))

    def test_factory_registers_sarvam_and_gemini(self) -> None:
        self.assertIsInstance(
            create_transcription_backend("sarvam", api_key="k1"),
            SarvamSTTBackend,
        )
        self.assertIsInstance(
            create_transcription_backend("gemini", api_key="k2"),
            GeminiTranscribeBackend,
        )

    def test_hinglish_normalization_and_1to1_timestamp_preservation(self) -> None:
        self.assertEqual(normalize_hinglish_text("नमस्तेPython , आज  सीखें !"), "नमस्ते Python, आज सीखें!")
        src = [
            {"id": "cue-1", "start_ms": 0, "end_ms": 1200, "text": "आज हम सीखेंगे", "speaker": "host"},
            {"id": "cue-2", "start_ms": 1200, "end_ms": 2500, "text": "Python loops", "speaker": "host"},
        ]
        paired = validate_transliterated_cues(
            src,
            [
                {"segment_id": "cue-1", "romanized_text": "Aaj hum seekhenge"},
                {"segment_id": "cue-2", "romanized_text": "Python loops"},
            ],
        )
        self.assertEqual(paired[0]["start_ms"], 0)
        self.assertEqual(paired[0]["end_ms"], 1200)
        self.assertEqual(paired[0]["text"], "Aaj hum seekhenge")
        with self.assertRaises(ValueError):
            validate_transliterated_cues(src, [{"segment_id": "cue-1", "romanized_text": "Only one"}])

    def test_indic_font_detection_presets_and_ass_escaping(self) -> None:
        self.assertIn("Noto Sans Devanagari", ALLOWED_FONT_FAMILIES)
        self.assertIn("Noto Sans Tamil", ALLOWED_FONT_FAMILIES)
        preset_names = {p.name for p in SYSTEM_TEMPLATE_PRESETS}
        self.assertIn("Hinglish Bold Reels (9:16)", preset_names)
        self.assertIn("EdTech Clean Explainer (16:9)", preset_names)

        self.assertEqual(
            detect_indic_font_family(["नमस्ते"], preferred_font="DejaVu Sans"),
            "Noto Sans Devanagari",
        )
        self.assertEqual(
            detect_indic_font_family(["வணக்கம்"], preferred_font="DejaVu Sans"),
            "Noto Sans Tamil",
        )
        cues = [
            SubtitleCueItem(
                id="cue-1",
                start_ms=0,
                end_ms=2000,
                text="नमस्ते {\\an8} दोस्त",
            )
        ]
        ass = serialize_cues_to_ass(cues, CaptionStyleConfig(font_family="DejaVu Sans"), width=720, height=1280)
        self.assertIn("Noto Sans Devanagari", ass)
        self.assertNotIn("{\\an8}", ass)
        self.assertIn("नमस्ते", ass)

    def test_alembic_0011_chains_from_0010(self) -> None:
        mig_path = REPO_ROOT / "apps/api/alembic/versions/0011_phase13_india_differentiation.py"
        tree = ast.parse(mig_path.read_text("utf-8"), filename=str(mig_path))
        rev = down = None
        for node in tree.body:
            if isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
                if node.target.id == "revision" and isinstance(node.value, ast.Constant):
                    rev = node.value.value
                elif node.target.id == "down_revision" and isinstance(node.value, ast.Constant):
                    down = node.value.value
        self.assertEqual(rev, "0011_phase13_india_differentiation")
        self.assertEqual(down, "0010_phase12_cost_dlq_feedback_and_perf_indexes")


if __name__ == "__main__":
    unittest.main()
