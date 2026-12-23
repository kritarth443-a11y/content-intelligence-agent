from __future__ import annotations

from decimal import Decimal
import unittest

from app.domain.india import (
    CREATOR_MODES,
    DISPLAY_CURRENCIES,
    LANGUAGE_MODES,
    SCRIPT_STYLES,
    convert_usd_to_inr,
    format_subtitle_cues_to_srt,
    parse_upload_offset_header,
)


class Phase13IndiaApiDomainTests(unittest.TestCase):
    def test_enums_cover_expected_india_modes(self) -> None:
        self.assertIn("education", CREATOR_MODES)
        self.assertIn("hinglish", LANGUAGE_MODES)
        self.assertIn("tamil", LANGUAGE_MODES)
        self.assertIn("romanized", SCRIPT_STYLES)
        self.assertEqual(DISPLAY_CURRENCIES, frozenset({"USD", "INR"}))

    def test_convert_usd_to_inr_exact_decimal(self) -> None:
        self.assertEqual(convert_usd_to_inr(Decimal("1.50"), Decimal("84.0000")), Decimal("126.00"))
        self.assertEqual(convert_usd_to_inr(Decimal("0.075"), Decimal("85.50")), Decimal("6.41"))
        with self.assertRaises(ValueError):
            convert_usd_to_inr(Decimal("1.00"), Decimal("0"))

    def test_parse_upload_offset_header(self) -> None:
        self.assertIsNone(parse_upload_offset_header())
        self.assertEqual(parse_upload_offset_header(x_upload_offset="1048576"), 1048576)
        self.assertEqual(parse_upload_offset_header(content_range="bytes 512-1023/4096"), 512)
        with self.assertRaises(ValueError):
            parse_upload_offset_header(x_upload_offset="-1")
        with self.assertRaises(ValueError):
            parse_upload_offset_header(content_range="bytes 500-100/1000")

    def test_api_side_srt_serializer_strips_ass_overrides(self) -> None:
        srt = format_subtitle_cues_to_srt(
            [
                {"start_ms": 0, "end_ms": 1500, "text": "Aaj hum {\\an8} seekhenge"},
                {"start_ms": 1500, "end_ms": 3000, "text": "Python loops"},
            ]
        )
        self.assertIn("00:00:00,000 --> 00:00:01,500", srt)
        self.assertNotIn("{\\an8}", srt)
        self.assertIn("Aaj hum", srt)
        self.assertIn("Python loops", srt)


if __name__ == "__main__":
    unittest.main()
