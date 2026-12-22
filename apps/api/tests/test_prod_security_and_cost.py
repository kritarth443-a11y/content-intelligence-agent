from __future__ import annotations

import asyncio
from decimal import Decimal
import json
import logging
from pathlib import Path
import socket
import sys
import threading
from types import SimpleNamespace
import unittest
import uuid

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import MetaData
from sqlalchemy.orm import configure_mappers

API_ROOT = Path(__file__).resolve().parents[1]
if str(API_ROOT) not in sys.path:
    sys.path.insert(0, str(API_ROOT))

from app.core.logging import JsonLogFormatter  # noqa: E402
from app.core.prod_validator import (  # noqa: E402
    ProductionConfigError,
    validate_production_config,
)
from app.domain.ingestion import CostCategory  # noqa: E402
from app.infrastructure.db import models  # noqa: F401, E402
from app.infrastructure.db.models import (  # noqa: E402
    Base,
    CostLedgerEvent,
    DeadLetterJob,
    FeedbackSubmission,
    WorkspaceCostPolicy,
)
from app.middleware.security import (  # noqa: E402
    RateLimitMiddleware,
    RateLimitRule,
    RequestCorrelationMiddleware,
    SecurityHeadersMiddleware,
)
from app.observability import (  # noqa: E402
    InMemoryTTLCache,
    MetricsCollector,
    SentryEnvelopeErrorTracker,
    TenantCacheKeyError,
    redact_string,
    redact_value,
    scrub_error_message,
    workspace_cache_key,
)
from app.services.cost_control import (  # noqa: E402
    COST_UNIT_RATES_USD,
    CostCircuitBreakerService,
    CostLimitExceededError,
    estimate_media_compute_cost_usd,
)
from app.services.malware_scan import (  # noqa: E402
    ClamAVInstreamScanner,
    MalwareDetectedError,
    MalwareScannerUnavailableError,
)


def _valid_prod_settings(**overrides: object) -> SimpleNamespace:
    data: dict[str, object] = {
        "env": "production",
        "debug": False,
        "auth_mode": "strict",
        "allow_dev_auth_bypass": False,
        "debug_local_outbox": False,
        "allow_mock_providers": False,
        "llm_provider": "gemini",
        "transcription_provider": "faster_whisper",
        "secret_key": "a" * 40,
        "session_secret": "b" * 40,
        "integration_encryption_key": "c" * 40,
        "ops_metrics_token": "d" * 40,
        "storage_backend": "s3",
        "s3_bucket": "cia-prod-bucket",
        "s3_access_key_id": "AKIA_REAL_NON_PLACEHOLDER",
        "s3_secret_access_key": "s3-secret-real-non-placeholder-value",
        "cors_origins": ["https://app.contentintelligence.example"],
        "database_url": "postgresql+asyncpg://cia_prod:veryStrongPass!@db.internal:5432/cia?sslmode=require",
        "redis_url": "rediss://:redisStrongPass!@redis.internal:6380/0",
        "allow_non_tls_db_in_private_vpc": False,
        "allow_non_tls_redis_in_private_vpc": False,
        "malware_scanner_mode": "clamav",
        "allow_unscanned_uploads_in_prod": False,
        "effective_cookie_secure": True,
        "error_tracker_backend": "null",
        "sentry_dsn": None,
    }
    data.update(overrides)
    return SimpleNamespace(**data)


class Phase12ProdValidatorAndModelsTests(unittest.TestCase):
    def test_sqlalchemy_mappers_and_phase12_tables_registered(self) -> None:
        configure_mappers()
        table_names = set(Base.metadata.tables.keys())
        self.assertTrue(
            {
                "cost_ledger_events",
                "workspace_cost_policies",
                "dead_letter_jobs",
                "feedback_submissions",
            }.issubset(table_names)
        )
        self.assertEqual(CostLedgerEvent.__tablename__, "cost_ledger_events")
        self.assertEqual(WorkspaceCostPolicy.__tablename__, "workspace_cost_policies")
        self.assertEqual(DeadLetterJob.__tablename__, "dead_letter_jobs")
        self.assertEqual(FeedbackSubmission.__tablename__, "feedback_submissions")

    def test_alembic_0010_chains_from_0009_and_is_reversible(self) -> None:
        rev_file = (
            API_ROOT
            / "alembic"
            / "versions"
            / "0010_phase12_cost_dlq_feedback_and_perf_indexes.py"
        )
        src = rev_file.read_text(encoding="utf-8")
        self.assertIn('revision: str = "0010_phase12_cost_dlq_feedback_and_perf_indexes"', src)
        self.assertIn('down_revision: Union[str, Sequence[str], None] = "0009_phase11_5_style_coach_tables"', src)
        for tbl in (
            "cost_ledger_events",
            "workspace_cost_policies",
            "dead_letter_jobs",
            "feedback_submissions",
        ):
            self.assertIn(f'create_table(\n        "{tbl}"', src)
            self.assertIn(f'drop_table("{tbl}")', src)
        self.assertIn("ix_projects_workspace_created", src)
        self.assertIn("ix_clip_candidates_run_suppressed_rank", src)

    def test_production_validator_passes_with_hardened_config(self) -> None:
        warnings = validate_production_config(_valid_prod_settings())
        self.assertEqual(len(warnings), 1)  # Sentry null warning only

    def test_production_validator_fails_closed_on_insecure_flags(self) -> None:
        cases = [
            {"debug": True},
            {"auth_mode": "dev_bypass"},
            {"allow_dev_auth_bypass": True},
            {"storage_backend": "local"},
            {"secret_key": "short"},
            {"session_secret": "change_me_to_something_else_but_long_enough"},
            {"integration_encryption_key": None},
            {"ops_metrics_token": "dev-only-token-value-12345678901234567890"},
            {"cors_origins": ["*"]},
            {"cors_origins": ["http://app.contentintelligence.example"]},
            {"database_url": "postgresql+asyncpg://u:p@db:5432/cia"},
            {"redis_url": "redis://redis:6379/0"},
            {"malware_scanner_mode": "noop"},
            {"allow_mock_providers": True},
            {"error_tracker_backend": "sentry", "sentry_dsn": None},
        ]
        for bad in cases:
            with self.subTest(bad=bad):
                with self.assertRaises(ProductionConfigError):
                    validate_production_config(_valid_prod_settings(**bad))

    def test_production_validator_allows_explicit_private_vpc_tls_overrides(self) -> None:
        warnings = validate_production_config(
            _valid_prod_settings(
                database_url="postgresql+asyncpg://cia_prod:strongPass!@10.0.1.5:5432/cia",
                redis_url="redis://:strongPass!@10.0.1.6:6379/0",
                allow_non_tls_db_in_private_vpc=True,
                allow_non_tls_redis_in_private_vpc=True,
            )
        )
        self.assertEqual(len(warnings), 1)


class Phase12ObservabilityAndCacheTests(unittest.IsolatedAsyncioTestCase):
    def test_deep_redaction_and_json_log_formatter(self) -> None:
        raw = {
            "database_url": "postgresql+asyncpg://user:superSecretPass@db.internal:5432/cia",
            "nested": [
                {"api_key": "AIzaSyD1234567890abcdef1234567890"},
                {"authorization": "Bearer topsecret.jwt.tokenvalue"},
                {"input_tokens": 1250},
            ],
            "note": "Called OpenAI with sk-live-abcdef1234567890",
        }
        redacted = redact_value(raw)
        self.assertIn("[REDACTED]", redacted["database_url"])
        self.assertNotIn("superSecretPass", json.dumps(redacted))
        self.assertEqual(redacted["nested"][0]["api_key"], "[REDACTED]")
        self.assertEqual(redacted["nested"][1]["authorization"], "[REDACTED]")
        self.assertEqual(redacted["nested"][2]["input_tokens"], 1250)
        self.assertNotIn("sk-live-abcdef1234567890", redacted["note"])
        self.assertIn("[REDACTED]", scrub_error_message("postgres://u:pw123@host/db"))

        formatter = JsonLogFormatter(service_name="cia-api", env="production")
        rec = logging.LogRecord(
            name="test",
            level=logging.INFO,
            pathname=__file__,
            lineno=1,
            msg="Bearer secret_tok_987654321",
            args=(),
            exc_info=None,
        )
        rec.extra_fields = {"client_secret": "do-not-leak"}
        line = formatter.format(rec)
        self.assertNotIn("secret_tok_987654321", line)
        self.assertNotIn("do-not-leak", line)

    def test_prometheus_metrics_low_cardinality_and_exposition(self) -> None:
        metrics = MetricsCollector()
        metrics.record_http_request("GET", "/api/v1/projects/{id}", 200, 0.042)
        metrics.inc_counter("cia_jobs_dispatched_total", 1, {"job_type": "probe_metadata"})
        output = metrics.prometheus_format()
        self.assertIn("cia_http_requests_total", output)
        self.assertIn("cia_http_request_duration_seconds_bucket", output)
        self.assertIn('route="/api/v1/projects/{id}"', output)
        with self.assertRaises(ValueError):
            metrics.inc_counter("bad_metric", 1, {"user_id": "123"})

    def test_sentry_envelope_builder_redacts_secrets(self) -> None:
        tracker = SentryEnvelopeErrorTracker(
            dsn="https://pub123@o1.ingest.sentry.io/42",
            env="production",
            release="1.0.0",
        )
        raw = tracker._build_envelope_bytes(
            event_id="abc123",
            level="error",
            message="Failed connecting postgresql+asyncpg://u:realSecret99@db:5432/app",
            exc_type="RuntimeError",
            context={"api_key": "secret-val", "workspace": "ws1"},
        ).decode("utf-8")
        self.assertNotIn("realSecret99", raw)
        self.assertNotIn("secret-val", raw)
        self.assertIn("[REDACTED]", raw)

    async def test_cache_enforces_workspace_isolation_prefix(self) -> None:
        cache = InMemoryTTLCache()
        ws1 = uuid.uuid4()
        ws2 = uuid.uuid4()
        key1 = workspace_cache_key(ws1, "cost_summary", "2026-12")
        key2 = workspace_cache_key(ws2, "cost_summary", "2026-12")
        self.assertNotEqual(key1, key2)
        self.assertTrue(key1.startswith(f"cache:v1:ws:{ws1}:"))

        await cache.set_json(key1, {"total": 1.25}, ttl_seconds=30)
        self.assertEqual(await cache.get_json(key1), {"total": 1.25})
        self.assertIsNone(await cache.get_json(key2))

        removed = await cache.invalidate_workspace(ws1, "cost_summary")
        self.assertEqual(removed, 1)
        self.assertIsNone(await cache.get_json(key1))

        with self.assertRaises(TenantCacheKeyError):
            await cache.set_json("unscoped:key", {"oops": True})


class Phase12SecurityMiddlewareAndMalwareTests(unittest.IsolatedAsyncioTestCase):
    def test_security_headers_correlation_and_rate_limit(self) -> None:
        app = FastAPI()
        app.state.metrics_collector = MetricsCollector()
        app.add_middleware(
            RateLimitMiddleware,
            enabled=True,
            rules={
                "auth": RateLimitRule(tier="auth", limit=2, window_seconds=60),
                "read": RateLimitRule(tier="read", limit=5, window_seconds=60),
                "write": RateLimitRule(tier="write", limit=5, window_seconds=60),
                "upload": RateLimitRule(tier="upload", limit=5, window_seconds=60),
                "jobs": RateLimitRule(tier="jobs", limit=5, window_seconds=60),
            },
        )
        app.add_middleware(SecurityHeadersMiddleware, enable_hsts=True)
        app.add_middleware(RequestCorrelationMiddleware)

        @app.get("/api/v1/health/live")
        def live() -> dict[str, bool]:
            return {"ok": True}

        @app.post("/api/v1/auth/login")
        def login() -> dict[str, bool]:
            return {"ok": True}

        with TestClient(app) as client:
            r1 = client.post("/api/v1/auth/login", headers={"X-Request-ID": "req_valid_12345"})
            self.assertEqual(r1.status_code, 200)
            self.assertEqual(r1.headers["X-Request-ID"], "req_valid_12345")
            self.assertEqual(r1.headers["X-Content-Type-Options"], "nosniff")
            self.assertEqual(r1.headers["X-Frame-Options"], "DENY")
            self.assertIn("Strict-Transport-Security", r1.headers)

            r2 = client.post("/api/v1/auth/login")
            self.assertEqual(r2.status_code, 200)
            r3 = client.post("/api/v1/auth/login")
            self.assertEqual(r3.status_code, 429)
            self.assertIn("Retry-After", r3.headers)

            # Health endpoints bypass rate limits
            for _ in range(4):
                self.assertEqual(client.get("/api/v1/health/live").status_code, 200)

    async def test_clamav_instream_scanner_detects_ok_and_eicar_signature(self) -> None:
        async def _run_with_mock_server(reply_bytes: bytes) -> object:
            server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            server.bind(("127.0.0.1", 0))
            server.listen(1)
            port = server.getsockname()[1]

            def _serve() -> None:
                conn, _ = server.accept()
                with conn:
                    buf = bytearray()
                    while b"\x00" not in buf:
                        part = conn.recv(64)
                        if not part:
                            break
                        buf.extend(part)
                    # Drain length-prefixed chunks until zero-length terminator
                    idx = buf.find(b"\x00") + 1
                    rest = bytearray(buf[idx:])
                    while True:
                        while len(rest) < 4:
                            more = conn.recv(4096)
                            if not more:
                                break
                            rest.extend(more)
                        if len(rest) < 4:
                            break
                        chunk_len = int.from_bytes(rest[:4], "big")
                        del rest[:4]
                        if chunk_len == 0:
                            break
                        while len(rest) < chunk_len:
                            more = conn.recv(4096)
                            if not more:
                                break
                            rest.extend(more)
                        del rest[:chunk_len]
                    conn.sendall(reply_bytes)
                server.close()

            thread = threading.Thread(target=_serve, daemon=True)
            thread.start()
            scanner = ClamAVInstreamScanner(host="127.0.0.1", port=port, timeout_seconds=2.0)
            return await scanner.scan_bytes(b"test-payload", filename="sample.mp4")

        ok_res = await _run_with_mock_server(b"stream: OK\0")
        self.assertTrue(ok_res.clean)
        self.assertEqual(ok_res.scanner, "clamav")

        with self.assertRaises(MalwareDetectedError) as ctx:
            await _run_with_mock_server(b"stream: Eicar-Test-Signature FOUND\0")
        self.assertIn("Eicar-Test-Signature", ctx.exception.signature)

        down_scanner = ClamAVInstreamScanner(host="127.0.0.1", port=1, timeout_seconds=0.5)
        with self.assertRaises(MalwareScannerUnavailableError):
            await down_scanner.scan_bytes(b"payload", filename="x.mp4")


class _FakeScalarResult:
    def __init__(self, value: object) -> None:
        self._value = value

    def scalar_one_or_none(self) -> object:
        return self._value

    def scalar_one(self) -> object:
        return self._value


class _FakeAsyncSession:
    def __init__(self, *, policy: WorkspaceCostPolicy | None, monthly_spend: Decimal, daily_spend: Decimal, active_pipeline: int, active_exports: int) -> None:
        self._results = [
            _FakeScalarResult(policy),
            _FakeScalarResult(monthly_spend),
            _FakeScalarResult(daily_spend),
            _FakeScalarResult(active_pipeline),
            _FakeScalarResult(active_exports),
        ]
        self.added: list[object] = []

    async def execute(self, _stmt: object) -> _FakeScalarResult:
        return self._results.pop(0)

    def add(self, obj: object) -> None:
        self.added.append(obj)

    async def flush(self) -> None:
        return None


class Phase12CostCircuitBreakerTests(unittest.IsolatedAsyncioTestCase):
    async def test_cost_circuit_breaker_5_checks_and_ledger_event(self) -> None:
        ws_id = uuid.uuid4()
        base_policy = WorkspaceCostPolicy(
            workspace_id=ws_id,
            monthly_soft_cap_usd=Decimal("5.00"),
            monthly_hard_cap_usd=Decimal("10.00"),
            daily_hard_cap_usd=Decimal("4.00"),
            per_job_max_cost_usd=Decimal("1.5000"),
            max_concurrent_jobs=3,
            enforce_hard_caps=True,
            alert_threshold_pct=80,
        )

        # Allowed + soft cap warning
        ok_session = _FakeAsyncSession(
            policy=base_policy,
            monthly_spend=Decimal("4.20"),
            daily_spend=Decimal("1.00"),
            active_pipeline=1,
            active_exports=0,
        )
        svc = CostCircuitBreakerService(ok_session)  # type: ignore[arg-type]
        preflight = await svc.check_pre_flight(
            workspace_id=ws_id,
            category=CostCategory.LLM_ANALYSIS,
            estimated_job_cost_usd=Decimal("0.25"),
        )
        self.assertTrue(preflight.allowed)
        self.assertTrue(preflight.soft_cap_warning)

        # Per-job cap exceeded
        with self.assertRaises(CostLimitExceededError) as exc_per_job:
            await CostCircuitBreakerService(
                _FakeAsyncSession(
                    policy=base_policy,
                    monthly_spend=Decimal("0"),
                    daily_spend=Decimal("0"),
                    active_pipeline=0,
                    active_exports=0,
                )  # type: ignore[arg-type]
            ).check_pre_flight(
                workspace_id=ws_id,
                category=CostCategory.VIDEO_EXPORT,
                estimated_job_cost_usd=Decimal("2.00"),
            )
        self.assertEqual(exc_per_job.exception.code, "per_job_cost_limit_exceeded")

        # Daily cap exceeded
        with self.assertRaises(CostLimitExceededError) as exc_daily:
            await CostCircuitBreakerService(
                _FakeAsyncSession(
                    policy=base_policy,
                    monthly_spend=Decimal("3.80"),
                    daily_spend=Decimal("3.80"),
                    active_pipeline=0,
                    active_exports=0,
                )  # type: ignore[arg-type]
            ).check_pre_flight(
                workspace_id=ws_id,
                category=CostCategory.LLM_CLIPS,
                estimated_job_cost_usd=Decimal("0.50"),
            )
        self.assertEqual(exc_daily.exception.code, "daily_cost_limit_exceeded")

        # Monthly cap exceeded
        with self.assertRaises(CostLimitExceededError) as exc_monthly:
            await CostCircuitBreakerService(
                _FakeAsyncSession(
                    policy=base_policy,
                    monthly_spend=Decimal("9.80"),
                    daily_spend=Decimal("0.20"),
                    active_pipeline=0,
                    active_exports=0,
                )  # type: ignore[arg-type]
            ).check_pre_flight(
                workspace_id=ws_id,
                category=CostCategory.LLM_PUBLISHING,
                estimated_job_cost_usd=Decimal("0.50"),
            )
        self.assertEqual(exc_monthly.exception.code, "monthly_cost_limit_exceeded")

        # Max concurrent jobs exceeded
        with self.assertRaises(CostLimitExceededError) as exc_conc:
            await CostCircuitBreakerService(
                _FakeAsyncSession(
                    policy=base_policy,
                    monthly_spend=Decimal("1.00"),
                    daily_spend=Decimal("0.50"),
                    active_pipeline=2,
                    active_exports=1,
                )  # type: ignore[arg-type]
            ).check_pre_flight(
                workspace_id=ws_id,
                category=CostCategory.TRANSCRIPTION,
                estimated_job_cost_usd=Decimal("0.10"),
            )
        self.assertEqual(exc_conc.exception.code, "workspace_concurrency_limit_exceeded")

        # Ledger write helper + compute estimator
        est = estimate_media_compute_cost_usd(600.0, rate_key="compute_media_per_minute")
        self.assertEqual(est, Decimal("0.025000"))
        self.assertIn("r2_storage_per_gb_month", COST_UNIT_RATES_USD)
        evt = await svc.record_cost_event(
            workspace_id=ws_id,
            category=CostCategory.COMPUTE_MEDIA,
            provider="ffmpeg",
            operation="probe_and_extract_audio",
            units=Decimal("600"),
            unit_kind="seconds",
            estimated_cost_usd=est,
        )
        self.assertEqual(evt.category, CostCategory.COMPUTE_MEDIA.value)
        self.assertEqual(len(ok_session.added), 1)


if __name__ == "__main__":
    unittest.main()
