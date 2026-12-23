from __future__ import annotations

from abc import ABC, abstractmethod
import asyncio
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from decimal import Decimal
import json
import os
import re
import time
from typing import Any, Literal, TypeVar
from urllib import error as urllib_error
from urllib import parse as urllib_parse
from urllib import request as urllib_request

from pydantic import BaseModel, ValidationError

SchemaT = TypeVar("SchemaT", bound=BaseModel)

# Approximate default pricing per 1,000,000 tokens (USD), overridable per call/config.
DEFAULT_PRICING_PER_1M_TOKENS: dict[str, tuple[Decimal, Decimal]] = {
    "gemini-2.5-flash": (Decimal("0.15"), Decimal("0.60")),
    "gemini-2.0-flash": (Decimal("0.10"), Decimal("0.40")),
    "gpt-4o-mini": (Decimal("0.15"), Decimal("0.60")),
    "fake-intelligence-v1": (Decimal("0.00"), Decimal("0.00")),
    "fake-publishing-v1": (Decimal("0.00"), Decimal("0.00")),
}


class LLMErrorCode:
    CONFIGURATION = "llm_configuration_error"
    VALIDATION = "llm_validation_error"
    BLOCKED = "llm_response_blocked"
    RATE_LIMIT = "llm_rate_limit"
    TIMEOUT = "llm_timeout"
    TRANSIENT = "llm_transient_error"
    BUDGET_EXCEEDED = "llm_budget_exceeded"
    PRODUCTION_MOCK_FORBIDDEN = "production_mock_llm_forbidden"


@dataclass(frozen=True, slots=True)
class LLMUsageTelemetry:
    """Exact Decimal-safe token and cost telemetry emitted per LLM provider call."""

    provider: str
    model: str
    stage: Literal[
        "map",
        "reduce",
        "repair",
        "single_pass",
        "clip_scoring",
        "clip_repair",
        "publishing_full",
        "publishing_section",
        "publishing_repair",
        "style_blueprint",
        "style_coaching",
        "style_repair",
    ]
    input_tokens: int
    output_tokens: int
    estimated_cost_usd: Decimal
    latency_ms: int
    status: Literal["succeeded", "failed"] = "succeeded"
    error_code: str | None = None


class LLMError(Exception):
    """Base typed exception carrying retryable classification and optional telemetry."""

    def __init__(
        self,
        code: str,
        message: str,
        *,
        retryable: bool = False,
        telemetry_records: Sequence[LLMUsageTelemetry] = (),
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.retryable = retryable
        self.telemetry_records: tuple[LLMUsageTelemetry, ...] = tuple(telemetry_records)


class LLMConfigurationError(LLMError):
    def __init__(self, message: str, *, code: str = LLMErrorCode.CONFIGURATION) -> None:
        super().__init__(code, message, retryable=False)


class LLMValidationError(LLMError):
    def __init__(
        self,
        message: str,
        *,
        telemetry_records: Sequence[LLMUsageTelemetry] = (),
    ) -> None:
        super().__init__(
            LLMErrorCode.VALIDATION,
            message,
            retryable=False,
            telemetry_records=telemetry_records,
        )


class LLMResponseBlockedError(LLMError):
    def __init__(
        self,
        message: str,
        *,
        telemetry_records: Sequence[LLMUsageTelemetry] = (),
    ) -> None:
        super().__init__(
            LLMErrorCode.BLOCKED,
            message,
            retryable=False,
            telemetry_records=telemetry_records,
        )


class LLMRateLimitError(LLMError):
    def __init__(
        self,
        message: str,
        *,
        telemetry_records: Sequence[LLMUsageTelemetry] = (),
    ) -> None:
        super().__init__(
            LLMErrorCode.RATE_LIMIT,
            message,
            retryable=True,
            telemetry_records=telemetry_records,
        )


class LLMTimeoutError(LLMError):
    def __init__(
        self,
        message: str,
        *,
        telemetry_records: Sequence[LLMUsageTelemetry] = (),
    ) -> None:
        super().__init__(
            LLMErrorCode.TIMEOUT,
            message,
            retryable=True,
            telemetry_records=telemetry_records,
        )


class LLMTransientError(LLMError):
    def __init__(
        self,
        message: str,
        *,
        telemetry_records: Sequence[LLMUsageTelemetry] = (),
    ) -> None:
        super().__init__(
            LLMErrorCode.TRANSIENT,
            message,
            retryable=True,
            telemetry_records=telemetry_records,
        )


def redact_secrets(text: str, secrets: Iterable[str] = ()) -> str:
    """Scrub secret keys and bearer tokens from diagnostic messages cleanly."""
    scrubbed = text
    for secret in secrets:
        if secret and len(secret) >= 4:
            scrubbed = scrubbed.replace(secret, "[REDACTED]")
    scrubbed = re.sub(r"(?i)(bearer\s+)[A-Za-z0-9._\-]+", r"\1[REDACTED]", scrubbed)
    scrubbed = re.sub(r"(?i)([?&]key=)[^&\s]+", r"\1[REDACTED]", scrubbed)
    return scrubbed


def estimate_cost_usd(
    model: str,
    input_tokens: int,
    output_tokens: int,
    pricing_override: tuple[Decimal, Decimal] | None = None,
) -> Decimal:
    """Compute exact 8-decimal-place USD estimate without binary float drift."""
    in_rate, out_rate = pricing_override or DEFAULT_PRICING_PER_1M_TOKENS.get(
        model.strip().lower(),
        (Decimal("0.25"), Decimal("1.00")),
    )
    million = Decimal("1000000")
    total = (Decimal(max(0, input_tokens)) * in_rate / million) + (
        Decimal(max(0, output_tokens)) * out_rate / million
    )
    return total.quantize(Decimal("0.00000001"))


@dataclass(frozen=True, slots=True)
class LLMRequest:
    """Provider-neutral structured generation request."""

    system_prompt: str
    user_prompt: str
    stage: Literal[
        "map",
        "reduce",
        "repair",
        "single_pass",
        "clip_scoring",
        "clip_repair",
        "publishing_full",
        "publishing_section",
        "publishing_repair",
        "style_blueprint",
        "style_coaching",
        "style_repair",
    ] = "single_pass"
    timeout_seconds: float = 60.0
    temperature: float = 0.1
    json_schema: dict[str, Any] | None = None


class LLMProvider(ABC):
    """Replaceable provider interface yielding raw JSON text plus usage telemetry."""

    provider_name: str
    model_name: str

    @abstractmethod
    async def generate_raw(self, request: LLMRequest) -> tuple[str, LLMUsageTelemetry]:
        """Execute a single bounded LLM request and return (raw_json_text, telemetry)."""


class FakeLLMProvider(LLMProvider):
    """Deterministic scriptable test/dev provider requiring zero network or API keys."""

    provider_name = "fake"

    def __init__(
        self,
        *,
        model_name: str = "fake-intelligence-v1",
        scripted_responses: Sequence[str | Exception] | None = None,
        response_factory: Callable[[LLMRequest], str | Exception] | None = None,
    ) -> None:
        self.model_name = model_name
        self._queue = list(scripted_responses or [])
        self._response_factory = response_factory
        self.calls: list[LLMRequest] = []

    async def generate_raw(self, request: LLMRequest) -> tuple[str, LLMUsageTelemetry]:
        self.calls.append(request)
        in_tokens = max(1, (len(request.system_prompt) + len(request.user_prompt)) // 4)

        outcome: str | Exception
        if self._queue:
            outcome = self._queue.pop(0)
        elif self._response_factory is not None:
            outcome = self._response_factory(request)
        elif request.stage in {"clip_scoring", "clip_repair"}:
            outcome = json.dumps({"evaluations": []})
        elif request.stage in {"publishing_full", "publishing_section", "publishing_repair"}:
            outcome = json.dumps(
                {
                    "hooks": [
                        {
                            "id": "hook-1",
                            "style": "direct_value",
                            "text": "Deterministic grounded clip highlight.",
                            "grounded_segment_ids": [],
                            "rationale": "Grounded opening statement.",
                        },
                        {
                            "id": "hook-2",
                            "style": "question",
                            "text": "How does this approach improve consistency?",
                            "grounded_segment_ids": [],
                            "rationale": "Clear curiosity question.",
                        },
                        {
                            "id": "hook-3",
                            "style": "curiosity_gap",
                            "text": "One detail most teams miss during review.",
                            "grounded_segment_ids": [],
                            "rationale": "Calls out the central takeaway.",
                        },
                    ],
                    "titles": [
                        {
                            "id": "title-1",
                            "platform": "youtube_shorts",
                            "audience_focus": "Creators and builders",
                            "text": "Grounded Workflow Highlight",
                            "grounded_segment_ids": [],
                        }
                    ],
                    "captions": {
                        "short": {"text": "Grounded short caption.", "grounded_segment_ids": []},
                        "long": {"text": "Grounded long caption with context.", "grounded_segment_ids": []},
                        "informative": {"text": "Informative summary of the clip.", "grounded_segment_ids": []},
                        "conversational": {"text": "What stands out most to you here?", "grounded_segment_ids": []},
                        "platform_specific": {
                            "youtube_shorts": {
                                "platform": "youtube_shorts",
                                "text": "YouTube Shorts grounded caption.",
                                "grounded_segment_ids": [],
                            }
                        },
                    },
                    "description": {
                        "text": "Grounded clip description generated in test mode.",
                        "summary_bullets": ["Key grounded point"],
                        "grounded_segment_ids": [],
                        "unsupported_claim_flags": [],
                    },
                    "hashtags": {
                        "tags": [
                            {
                                "tag": "#WorkflowTips",
                                "category": "topic",
                                "relevance_reason": "Matches clip subject.",
                            }
                        ],
                        "platform_sets": {"youtube_shorts": ["#WorkflowTips"]},
                        "rejected_tags": [],
                    },
                    "ctas": [
                        {
                            "id": "cta-1",
                            "cta_type": "discussion_question",
                            "text": "Which step would you apply first?",
                            "fits_purpose_reason": "Encourages focused viewer replies.",
                        },
                        {
                            "id": "cta-2",
                            "cta_type": "save_reference",
                            "text": "Save this clip for your workflow notes.",
                            "fits_purpose_reason": "Supports reference retention.",
                        },
                    ],
                }
            )
        else:
            outcome = json.dumps(
                {
                    "overall_summary": "Deterministic FakeLLMProvider summary.",
                    "main_topics": [],
                    "key_moments": [],
                    "repeated_sections": [],
                    "potentially_unnecessary_sections": [],
                    "important_timestamps": [],
                    "overall_confidence": 0.75,
                    "uncertainty_notes": ["Generated by FakeLLMProvider in test/dev mode."],
                }
            )

        if isinstance(outcome, Exception):
            raise outcome

        out_tokens = max(1, len(outcome) // 4)
        telemetry = LLMUsageTelemetry(
            provider=self.provider_name,
            model=self.model_name,
            stage=request.stage,
            input_tokens=in_tokens,
            output_tokens=out_tokens,
            estimated_cost_usd=estimate_cost_usd(self.model_name, in_tokens, out_tokens),
            latency_ms=5,
            status="succeeded",
        )
        return outcome, telemetry


def _post_json_sync(
    url: str,
    headers: dict[str, str],
    body: dict[str, Any],
    timeout_seconds: float,
    secrets_to_scrub: Sequence[str],
) -> tuple[int, str, int]:
    started = time.monotonic()
    encoded = json.dumps(body).encode("utf-8")
    req = urllib_request.Request(url, data=encoded, headers=headers, method="POST")
    try:
        with urllib_request.urlopen(req, timeout=timeout_seconds) as resp:
            status = int(getattr(resp, "status", 200))
            raw_text = resp.read().decode("utf-8", errors="replace")
            latency_ms = max(0, int((time.monotonic() - started) * 1000))
            return status, raw_text, latency_ms
    except urllib_error.HTTPError as exc:
        latency_ms = max(0, int((time.monotonic() - started) * 1000))
        code = int(exc.code)
        detail = redact_secrets(exc.read().decode("utf-8", errors="replace")[:300], secrets_to_scrub)
        if code == 429:
            raise LLMRateLimitError(f"Provider rate limit (429): {detail}") from exc
        if code in {401, 403}:
            raise LLMConfigurationError(f"Provider authentication failed ({code}).") from exc
        if 400 <= code < 500:
            raise LLMResponseBlockedError(f"Provider rejected request ({code}): {detail}") from exc
        raise LLMTransientError(f"Provider upstream error ({code}): {detail}") from exc
    except (TimeoutError, asyncio.TimeoutError) as exc:
        raise LLMTimeoutError(f"Provider HTTP request exceeded timeout ({timeout_seconds}s).") from exc
    except urllib_error.URLError as exc:
        reason = redact_secrets(str(exc.reason), secrets_to_scrub)
        if "timed out" in reason.lower():
            raise LLMTimeoutError(f"Provider request timed out: {reason}") from exc
        raise LLMTransientError(f"Provider network error: {reason}") from exc


class GeminiHTTPProvider(LLMProvider):
    """Lightweight stdlib HTTP adapter for Gemini generateContent JSON mode."""

    provider_name = "gemini"

    def __init__(
        self,
        *,
        api_key: str | None = None,
        model_name: str | None = None,
        base_url: str = "https://generativelanguage.googleapis.com",
    ) -> None:
        raw_key = api_key if api_key is not None else (os.getenv("GEMINI_API_KEY") or "")
        resolved_key = raw_key.strip()
        if not resolved_key:
            raise LLMConfigurationError("GEMINI_API_KEY is required for GeminiHTTPProvider.")
        resolved_model = (
            model_name
            if model_name is not None
            else (os.getenv("LLM_MODEL_ID") or os.getenv("LLM_MODEL") or "gemini-2.5-flash")
        ).strip()
        if not resolved_model:
            raise LLMConfigurationError("Gemini model name must not be empty.")
        parsed = urllib_parse.urlparse(base_url)
        if parsed.scheme != "https" and parsed.hostname not in {"localhost", "127.0.0.1"}:
            raise LLMConfigurationError("Gemini base_url must use HTTPS.")
        self._api_key = resolved_key
        self.model_name = resolved_model
        self._base_url = base_url.rstrip("/")

    async def generate_raw(self, request: LLMRequest) -> tuple[str, LLMUsageTelemetry]:
        endpoint = f"{self._base_url}/v1beta/models/{urllib_parse.quote(self.model_name)}:generateContent"
        headers = {
            "Content-Type": "application/json",
            "x-goog-api-key": self._api_key,
        }
        payload: dict[str, Any] = {
            "system_instruction": {"parts": [{"text": request.system_prompt}]},
            "contents": [{"role": "user", "parts": [{"text": request.user_prompt}]}],
            "generationConfig": {
                "temperature": request.temperature,
                "responseMimeType": "application/json",
            },
        }
        _, raw_body, latency_ms = await asyncio.to_thread(
            _post_json_sync,
            endpoint,
            headers,
            payload,
            request.timeout_seconds,
            (self._api_key,),
        )
        try:
            data = json.loads(raw_body)
        except json.JSONDecodeError as exc:
            raise LLMTransientError("Gemini returned non-JSON HTTP envelope.") from exc

        candidates = data.get("candidates") or []
        if not candidates:
            raise LLMResponseBlockedError("Gemini returned no candidates (possibly safety-blocked).")
        parts = (candidates[0].get("content") or {}).get("parts") or []
        raw_text = "".join(str(part.get("text", "")) for part in parts).strip()
        usage_meta = data.get("usageMetadata") or {}
        in_tok = int(usage_meta.get("promptTokenCount") or 0)
        out_tok = int(usage_meta.get("candidatesTokenCount") or 0)
        telemetry = LLMUsageTelemetry(
            provider=self.provider_name,
            model=self.model_name,
            stage=request.stage,
            input_tokens=in_tok,
            output_tokens=out_tok,
            estimated_cost_usd=estimate_cost_usd(self.model_name, in_tok, out_tok),
            latency_ms=latency_ms,
            status="succeeded",
        )
        return raw_text, telemetry


class OpenAICompatibleHTTPProvider(LLMProvider):
    """Lightweight stdlib HTTP adapter for OpenAI-compatible /chat/completions JSON APIs."""

    provider_name = "openai_compatible"

    def __init__(
        self,
        *,
        api_key: str | None = None,
        model_name: str | None = None,
        base_url: str | None = None,
    ) -> None:
        raw_key = api_key if api_key is not None else (os.getenv("LLM_API_KEY") or "")
        resolved_key = raw_key.strip()
        raw_url = base_url if base_url is not None else (os.getenv("LLM_BASE_URL") or "https://api.openai.com/v1")
        resolved_url = raw_url.strip()
        raw_model = model_name if model_name is not None else (os.getenv("LLM_MODEL") or "gpt-4o-mini")
        resolved_model = raw_model.strip()
        if not resolved_key:
            raise LLMConfigurationError("LLM_API_KEY is required for OpenAICompatibleHTTPProvider.")
        parsed = urllib_parse.urlparse(resolved_url)
        if parsed.scheme != "https" and parsed.hostname not in {"localhost", "127.0.0.1"}:
            raise LLMConfigurationError(
                "LLM_BASE_URL must use https:// unless targeting localhost development."
            )
        self._api_key = resolved_key
        self._base_url = resolved_url.rstrip("/")
        self.model_name = resolved_model

    async def generate_raw(self, request: LLMRequest) -> tuple[str, LLMUsageTelemetry]:
        endpoint = f"{self._base_url}/chat/completions"
        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {self._api_key}",
        }
        payload: dict[str, Any] = {
            "model": self.model_name,
            "temperature": request.temperature,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": request.system_prompt},
                {"role": "user", "content": request.user_prompt},
            ],
        }
        _, raw_body, latency_ms = await asyncio.to_thread(
            _post_json_sync,
            endpoint,
            headers,
            payload,
            request.timeout_seconds,
            (self._api_key,),
        )
        try:
            data = json.loads(raw_body)
        except json.JSONDecodeError as exc:
            raise LLMTransientError("OpenAI-compatible endpoint returned non-JSON body.") from exc

        choices = data.get("choices") or []
        if not choices:
            raise LLMResponseBlockedError("OpenAI-compatible endpoint returned empty choices.")
        message = choices[0].get("message") or {}
        raw_text = str(message.get("content") or "").strip()
        usage = data.get("usage") or {}
        in_tok = int(usage.get("prompt_tokens") or 0)
        out_tok = int(usage.get("completion_tokens") or 0)
        telemetry = LLMUsageTelemetry(
            provider=self.provider_name,
            model=self.model_name,
            stage=request.stage,
            input_tokens=in_tok,
            output_tokens=out_tok,
            estimated_cost_usd=estimate_cost_usd(self.model_name, in_tok, out_tok),
            latency_ms=latency_ms,
            status="succeeded",
        )
        return raw_text, telemetry


def create_llm_provider(
    provider: str,
    *,
    env: str = "development",
    **kwargs: Any,
) -> LLMProvider:
    """Instantiate an LLMProvider while blocking mock/fake providers in production."""
    key = provider.strip().lower()
    if env.strip().lower() == "production" and key in {"fake", "mock"}:
        raise LLMConfigurationError(
            "Fake/Mock LLM providers are strictly forbidden when ENV=production.",
            code=LLMErrorCode.PRODUCTION_MOCK_FORBIDDEN,
        )
    if key == "fake":
        return FakeLLMProvider(**kwargs)
    if key == "gemini":
        return GeminiHTTPProvider(**kwargs)
    if key in {"openai", "openai_compatible"}:
        return OpenAICompatibleHTTPProvider(**kwargs)
    raise LLMConfigurationError(f"Unknown LLM provider: {provider!r}")


def strip_json_fences(raw_text: str) -> str:
    stripped = raw_text.strip()
    if stripped.startswith("```"):
        stripped = re.sub(r"^```(?:json)?\s*", "", stripped, flags=re.IGNORECASE)
        stripped = re.sub(r"\s*```$", "", stripped)
    return stripped.strip()


async def generate_structured_with_repair(
    provider: LLMProvider,
    request: LLMRequest,
    schema: type[SchemaT],
    *,
    max_repair_attempts: int = 2,
    repair_prompt_builder: Callable[[str, str], tuple[str, str]] | None = None,
    repair_stage: Literal[
        "repair",
        "clip_repair",
        "publishing_repair",
        "style_repair",
    ] = "repair",
) -> tuple[SchemaT, list[LLMUsageTelemetry]]:
    """Invoke LLMProvider, validate strict Pydantic schema, and repair invalid JSON up to limit."""
    telemetry_log: list[LLMUsageTelemetry] = []
    current_req = request
    attempts_left = max(0, max_repair_attempts)

    while True:
        raw_text, telemetry = await provider.generate_raw(current_req)
        telemetry_log.append(telemetry)
        cleaned_json = strip_json_fences(raw_text)

        try:
            parsed = schema.model_validate_json(cleaned_json)
            return parsed, telemetry_log
        except (ValidationError, ValueError) as exc:
            error_summary = redact_secrets(str(exc))[:400]
            if attempts_left <= 0:
                raise LLMValidationError(
                    f"LLM output failed {schema.__name__} schema validation after retries: {error_summary}",
                    telemetry_records=telemetry_log,
                ) from exc
            attempts_left -= 1
            if repair_prompt_builder is not None:
                sys_p, usr_p = repair_prompt_builder(cleaned_json, error_summary)
            else:
                sys_p = (
                    "Repair malformed JSON to satisfy the exact target JSON schema. "
                    "Return valid JSON only."
                )
                usr_p = (
                    f"Validation error:\n{error_summary}\n\n"
                    f"Previous invalid JSON:\n{cleaned_json[:4000]}"
                )
            current_req = LLMRequest(
                system_prompt=sys_p,
                user_prompt=usr_p,
                stage=repair_stage,
                timeout_seconds=request.timeout_seconds,
                temperature=0.0,
                json_schema=request.json_schema,
            )
