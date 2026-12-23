from __future__ import annotations

import asyncio
import base64
import json
import os
from typing import Any
from urllib import error as urllib_error
from urllib import parse as urllib_parse
from urllib import request as urllib_request

from app.transcription.base import (
    TranscriptionBackend,
    TranscriptionRequest,
    TranscriptionResult,
    TranscriptSegmentData,
)
from app.transcription.exceptions import (
    MissingConfigurationError,
    TranscriptionTimeoutError,
    TransientTranscriptionError,
)
from app.transcription.faster_whisper_adapter import resolve_confined_audio_path

SARVAM_LANGUAGE_MAP: dict[str, str] = {
    "auto": "unknown",
    "english": "en-IN",
    "en": "en-IN",
    "en-in": "en-IN",
    "hindi": "hi-IN",
    "hi": "hi-IN",
    "hi-in": "hi-IN",
    "hinglish": "hi-IN",
    "tamil": "ta-IN",
    "ta": "ta-IN",
    "ta-in": "ta-IN",
    "telugu": "te-IN",
    "te": "te-IN",
    "te-in": "te-IN",
    "bengali": "bn-IN",
    "bn": "bn-IN",
    "bn-in": "bn-IN",
    "marathi": "mr-IN",
    "mr": "mr-IN",
    "mr-in": "mr-IN",
    "kannada": "kn-IN",
    "kn": "kn-IN",
    "kn-in": "kn-IN",
    "malayalam": "ml-IN",
    "ml": "ml-IN",
    "ml-in": "ml-IN",
    "gujarati": "gu-IN",
    "gu": "gu-IN",
    "gu-in": "gu-IN",
}


def map_sarvam_language_code(language_hint: str | None) -> str:
    if not language_hint:
        return "unknown"
    return SARVAM_LANGUAGE_MAP.get(language_hint.strip().lower(), "unknown")


def _redact(text: str, secret: str) -> str:
    if not secret:
        return text
    return text.replace(secret, "[REDACTED]")


def _post_sync(
    url: str,
    *,
    data: bytes,
    headers: dict[str, str],
    timeout_seconds: float,
    secret: str,
) -> dict[str, Any]:
    req = urllib_request.Request(url, data=data, headers=headers, method="POST")
    try:
        with urllib_request.urlopen(req, timeout=timeout_seconds) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            return json.loads(raw)
    except urllib_error.HTTPError as exc:
        detail = _redact(exc.read().decode("utf-8", errors="replace")[:240], secret)
        if exc.code == 429 or exc.code >= 500:
            raise TransientTranscriptionError(f"STT upstream HTTP {exc.code}: {detail}") from exc
        if exc.code in {401, 403}:
            raise MissingConfigurationError(f"STT provider authentication failed ({exc.code}).") from exc
        raise TransientTranscriptionError(f"STT request failed ({exc.code}): {detail}") from exc
    except (TimeoutError, asyncio.TimeoutError) as exc:
        raise TranscriptionTimeoutError(
            f"STT request exceeded timeout ({timeout_seconds}s)."
        ) from exc
    except urllib_error.URLError as exc:
        reason = _redact(str(exc.reason), secret)
        if "timed out" in reason.lower():
            raise TranscriptionTimeoutError(f"STT request timed out: {reason}") from exc
        raise TransientTranscriptionError(f"STT network error: {reason}") from exc
    except json.JSONDecodeError as exc:
        raise TransientTranscriptionError("STT provider returned invalid JSON.") from exc


def _normalize_timed_segments(
    raw_items: list[dict[str, Any]],
    *,
    default_language: str,
) -> tuple[tuple[TranscriptSegmentData, ...], int]:
    segments: list[TranscriptSegmentData] = []
    prev_end_ms = 0
    for item in raw_items:
        text = str(item.get("text") or item.get("transcript") or "").strip()
        if not text:
            continue
        start_val = item.get("start_ms")
        end_val = item.get("end_ms")
        if start_val is None:
            start_ms = max(0, int(round(float(item.get("start", item.get("start_time", 0.0)) or 0.0) * 1000)))
        else:
            start_ms = max(0, int(start_val))
        if end_val is None:
            end_ms = max(start_ms, int(round(float(item.get("end", item.get("end_time", start_ms / 1000)) or 0.0) * 1000)))
        else:
            end_ms = max(start_ms, int(end_val))
        if start_ms < prev_end_ms:
            start_ms = prev_end_ms
        if end_ms < start_ms:
            end_ms = start_ms
        prev_end_ms = end_ms
        segments.append(
            TranscriptSegmentData(
                segment_index=len(segments),
                start_ms=start_ms,
                end_ms=end_ms,
                text=text,
                language=str(item.get("language") or default_language),
                confidence=None,
                speaker_label=item.get("speaker") or None,
            )
        )
    return tuple(segments), prev_end_ms


class SarvamSTTBackend(TranscriptionBackend):
    """Stdlib HTTP adapter for Sarvam AI speech-to-text (Indic & Hinglish)."""

    provider_name = "sarvam"

    def __init__(
        self,
        *,
        api_key: str | None = None,
        model_name: str | None = None,
        base_url: str = "https://api.sarvam.ai",
    ) -> None:
        raw_key = api_key if api_key is not None else (os.getenv("SARVAM_API_KEY") or "")
        self._api_key = raw_key.strip()
        if not self._api_key:
            raise MissingConfigurationError("SARVAM_API_KEY is required for SarvamSTTBackend.")
        parsed = urllib_parse.urlparse(base_url)
        if parsed.scheme != "https" and parsed.hostname not in {"localhost", "127.0.0.1"}:
            raise MissingConfigurationError("Sarvam base_url must use HTTPS.")
        self.model_name = (model_name or os.getenv("SARVAM_STT_MODEL") or "saaras:v2.5").strip()
        self._base_url = base_url.rstrip("/")

    def parse_response(self, payload: dict[str, Any], *, fallback_language: str) -> TranscriptionResult:
        detected = str(payload.get("language_code") or fallback_language or "unknown")
        raw_segments = payload.get("segments") or payload.get("diarized_transcript", {}).get("entries") or []
        if isinstance(raw_segments, list) and raw_segments:
            segments, duration_ms = _normalize_timed_segments(raw_segments, default_language=detected)
        else:
            full_text = str(payload.get("transcript") or "").strip()
            duration_ms = max(0, int(round(float(payload.get("duration_seconds") or 0.0) * 1000)))
            segments = (
                (
                    TranscriptSegmentData(
                        segment_index=0,
                        start_ms=0,
                        end_ms=max(1000, duration_ms),
                        text=full_text,
                        language=detected,
                    ),
                )
                if full_text
                else ()
            )
        return TranscriptionResult(
            provider=self.provider_name,
            model_name=self.model_name,
            language=detected,
            language_probability=None,
            duration_ms=duration_ms,
            segments=segments,
            warnings=() if isinstance(raw_segments, list) and raw_segments else ("sarvam_single_block_timestamps",),
            limitation_notes="Sarvam STT adapter implemented; live API accuracy benchmark pending.",
        )

    async def transcribe(self, request: TranscriptionRequest) -> TranscriptionResult:
        safe_path = resolve_confined_audio_path(request.audio_path, request.allowed_root)
        audio_bytes = safe_path.read_bytes()
        lang_code = map_sarvam_language_code(request.language_hint)
        boundary = "----cia-sarvam-boundary-7f3a"
        parts = [
            f"--{boundary}\r\nContent-Disposition: form-data; name=\"model\"\r\n\r\n{self.model_name}\r\n".encode("utf-8"),
            f"--{boundary}\r\nContent-Disposition: form-data; name=\"language_code\"\r\n\r\n{lang_code}\r\n".encode("utf-8"),
            f"--{boundary}\r\nContent-Disposition: form-data; name=\"with_timestamps\"\r\n\r\ntrue\r\n".encode("utf-8"),
            (
                f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"{safe_path.name}\"\r\n"
                "Content-Type: audio/wav\r\n\r\n"
            ).encode("utf-8")
            + audio_bytes
            + b"\r\n",
            f"--{boundary}--\r\n".encode("utf-8"),
        ]
        body = b"".join(parts)
        headers = {
            "Content-Type": f"multipart/form-data; boundary={boundary}",
            "api-subscription-key": self._api_key,
        }
        payload = await asyncio.to_thread(
            _post_sync,
            f"{self._base_url}/speech-to-text",
            data=body,
            headers=headers,
            timeout_seconds=request.timeout_seconds,
            secret=self._api_key,
        )
        return self.parse_response(payload, fallback_language=lang_code)


class GeminiTranscribeBackend(TranscriptionBackend):
    """Stdlib HTTP adapter for Gemini multimodal audio transcription with JSON timestamps."""

    provider_name = "gemini"

    def __init__(
        self,
        *,
        api_key: str | None = None,
        model_name: str | None = None,
        base_url: str = "https://generativelanguage.googleapis.com",
    ) -> None:
        raw_key = api_key if api_key is not None else (os.getenv("GEMINI_API_KEY") or "")
        self._api_key = raw_key.strip()
        if not self._api_key:
            raise MissingConfigurationError("GEMINI_API_KEY is required for GeminiTranscribeBackend.")
        parsed = urllib_parse.urlparse(base_url)
        if parsed.scheme != "https" and parsed.hostname not in {"localhost", "127.0.0.1"}:
            raise MissingConfigurationError("Gemini base_url must use HTTPS.")
        self.model_name = (
            model_name
            or os.getenv("GEMINI_TRANSCRIBE_MODEL")
            or os.getenv("LLM_MODEL_ID")
            or os.getenv("LLM_MODEL")
            or "gemini-2.5-flash"
        ).strip()
        self._base_url = base_url.rstrip("/")

    def parse_response(self, payload: dict[str, Any], *, fallback_language: str) -> TranscriptionResult:
        candidates = payload.get("candidates") or []
        text = ""
        if candidates and isinstance(candidates[0], dict):
            parts = candidates[0].get("content", {}).get("parts") or []
            if parts and isinstance(parts[0], dict):
                text = str(parts[0].get("text") or "").strip()
        try:
            parsed = json.loads(text) if text else {}
        except json.JSONDecodeError as exc:
            raise TransientTranscriptionError("Gemini transcription returned non-JSON text.") from exc
        detected = str(parsed.get("language") or fallback_language or "auto")
        raw_segments = parsed.get("segments") or []
        segments, duration_ms = _normalize_timed_segments(raw_segments, default_language=detected)
        return TranscriptionResult(
            provider=self.provider_name,
            model_name=self.model_name,
            language=detected,
            language_probability=None,
            duration_ms=duration_ms,
            segments=segments,
            warnings=(),
            limitation_notes="Gemini audio adapter implemented; live Indic accuracy benchmark pending.",
        )

    async def transcribe(self, request: TranscriptionRequest) -> TranscriptionResult:
        safe_path = resolve_confined_audio_path(request.audio_path, request.allowed_root)
        b64_audio = base64.b64encode(safe_path.read_bytes()).decode("ascii")
        hint = (request.language_hint or "auto").strip()
        prompt = (
            f"Transcribe this audio accurately (language/code-switch hint: {hint}). "
            "Preserve English technical terms, Indian proper names, and code-switched phrases naturally. "
            'Return strict JSON only: {"language": "<iso-or-hinglish>", "segments": [{"start_ms": 0, "end_ms": 1000, "text": "..."}]}.'
        )
        body = json.dumps(
            {
                "contents": [
                    {
                        "role": "user",
                        "parts": [
                            {"text": prompt},
                            {"inline_data": {"mime_type": "audio/wav", "data": b64_audio}},
                        ],
                    }
                ],
                "generationConfig": {"temperature": 0.0, "responseMimeType": "application/json"},
            }
        ).encode("utf-8")
        endpoint = f"{self._base_url}/v1beta/models/{urllib_parse.quote(self.model_name)}:generateContent"
        headers = {"Content-Type": "application/json", "x-goog-api-key": self._api_key}
        payload = await asyncio.to_thread(
            _post_sync,
            endpoint,
            data=body,
            headers=headers,
            timeout_seconds=request.timeout_seconds,
            secret=self._api_key,
        )
        return self.parse_response(payload, fallback_language=hint)
