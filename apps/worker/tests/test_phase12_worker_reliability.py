from __future__ import annotations

from decimal import Decimal
import json
from pathlib import Path
import random
import sys
from types import SimpleNamespace
import unittest
import uuid

WORKER_ROOT = Path(__file__).resolve().parents[1]
if str(WORKER_ROOT) not in sys.path:
    sys.path.insert(0, str(WORKER_ROOT))

from app.core.prod_validator import (  # noqa: E402
    WorkerProductionConfigError,
    validate_worker_production_config,
)
from app.editing.ffmpeg_builder import RenderPlan, build_ffmpeg_export_command  # noqa: E402
from app.editing.schemas import EffectiveTemplateConfig, TrimSegmentSpec  # noqa: E402
from app.reliability import (  # noqa: E402
    RedisConcurrencyGuard,
    WorkerHeartbeatReporter,
    compute_backoff_seconds,
    record_dead_letter_job,
    record_worker_cost_event,
    select_worker_tasks,
)


class _FakeSession:
    def __init__(self) -> None:
        self.statements: list[tuple[str, dict[str, object]]] = []

    async def execute(self, stmt: object, params: dict[str, object] | None = None) -> None:
        self.statements.append((str(stmt), dict(params or {})))


class _FakeRedis:
    def __init__(self) -> None:
        self.kv: dict[str, str] = {}
        self.ttls: dict[str, int] = {}

    async def incr(self, key: str) -> int:
        val = int(self.kv.get(key, "0")) + 1
        self.kv[key] = str(val)
        return val

    async def decr(self, key: str) -> int:
        val = int(self.kv.get(key, "0")) - 1
        self.kv[key] = str(val)
        return val

    async def expire(self, key: str, ttl: int) -> None:
        self.ttls[key] = ttl

    async def set(self, key: str, value: str, ex: int | None = None) -> None:
        self.kv[key] = value
        if ex is not None:
            self.ttls[key] = ex

    async def delete(self, key: str) -> None:
        self.kv.pop(key, None)


def _valid_worker_cfg(**overrides: object) -> SimpleNamespace:
    base: dict[str, object] = {
        "env": "production",
        "transcription_provider": "faster_whisper",
        "llm_provider": "gemini",
        "storage_backend": "s3",
        "integration_encryption_key": "x" * 40,
        "database_url": "postgresql+asyncpg://cia:prodStrongPass!@db.internal:5432/cia?sslmode=require",
        "redis_url": "rediss://:redisStrong!@redis.internal:6380/0",
        "allow_non_tls_db_in_private_vpc": False,
        "allow_non_tls_redis_in_private_vpc": False,
    }
    base.update(overrides)
    return SimpleNamespace(**base)


class Phase12WorkerReliabilityTests(unittest.IsolatedAsyncioTestCase):
    def test_worker_prod_validator_fails_closed(self) -> None:
        self.assertEqual(validate_worker_production_config(_valid_worker_cfg()), [])
        for bad in (
            {"transcription_provider": "fake"},
            {"llm_provider": "mock"},
            {"storage_backend": "local"},
            {"integration_encryption_key": "short"},
            {"database_url": "postgresql+asyncpg://cia:pass@db:5432/cia"},
            {"redis_url": "redis://redis:6379/0"},
        ):
            with self.subTest(bad=bad):
                with self.assertRaises(WorkerProductionConfigError):
                    validate_worker_production_config(_valid_worker_cfg(**bad))

    def test_backoff_profile_selection_and_ffmpeg_threads(self) -> None:
        rng = random.Random(42)
        d1 = compute_backoff_seconds(1, base_seconds=5.0, max_seconds=60.0, rng=rng)
        d3 = compute_backoff_seconds(3, base_seconds=5.0, max_seconds=60.0, rng=rng)
        self.assertGreaterEqual(d1, 1)
        self.assertGreater(d3, d1)
        self.assertLessEqual(d3, 80)

        def _fn(name: str) -> object:
            def _inner() -> None:
                return None

            _inner.__name__ = name
            return _inner

        all_fns = [
            _fn("ping_job"),
            _fn("probe_video_metadata"),
            _fn("transcribe_video_audio"),
            _fn("render_video_export"),
        ]
        io_names = [f.__name__ for f in select_worker_tasks(all_fns, "io")]
        media_names = [f.__name__ for f in select_worker_tasks(all_fns, "media")]
        self.assertEqual(io_names, ["ping_job", "probe_video_metadata"])
        self.assertEqual(media_names, ["ping_job", "transcribe_video_audio", "render_video_export"])

        plan = RenderPlan(
            source_filename="src.mp4",
            output_filename="out.mp4",
            segments=(TrimSegmentSpec(start_ms=0, end_ms=5000),),
            source_has_audio=True,
            resolution="720p",
            output_format="mp4",
            quality_preset="standard",
            template=EffectiveTemplateConfig(aspect_ratio="9:16"),
        )
        argv = build_ffmpeg_export_command(plan, threads=4)
        idx = argv.index("-threads")
        self.assertEqual(argv[idx + 1], "4")

    async def test_dlq_and_cost_ledger_scrub_secrets_and_quantize(self) -> None:
        session = _FakeSession()
        ws_id = uuid.uuid4()
        dlq_id = await record_dead_letter_job(
            session,  # type: ignore[arg-type]
            task_name="probe_video_metadata",
            error_code="ffprobe_timeout",
            error_message="Failed on postgres://u:topSecret@db/app with Bearer tok_abcdef123456",
            payload={"api_key": "AIzaSySecretKey1234567890abcd", "video_id": str(uuid.uuid4())},
            workspace_id=ws_id,
            attempts=3,
            max_attempts=3,
        )
        self.assertIsInstance(dlq_id, uuid.UUID)
        sql, params = session.statements[0]
        self.assertIn("INSERT INTO dead_letter_jobs", sql)
        self.assertNotIn("topSecret", str(params["error_message"]))
        self.assertNotIn("tok_abcdef123456", str(params["error_message"]))
        parsed_payload = json.loads(str(params["payload_sanitized"]))
        self.assertEqual(parsed_payload["api_key"], "[REDACTED]")

        ev_id = await record_worker_cost_event(
            session,  # type: ignore[arg-type]
            workspace_id=ws_id,
            category="compute_media",
            provider="ffmpeg",
            operation="probe_and_extract_audio",
            units=120,
            unit_kind="seconds",
            estimated_cost_usd=Decimal("0.005"),
        )
        self.assertIsInstance(ev_id, uuid.UUID)
        _, cost_params = session.statements[1]
        self.assertEqual(cost_params["estimated_cost_usd"], Decimal("0.005000"))

    async def test_redis_concurrency_guard_and_heartbeat_reporter(self) -> None:
        redis = _FakeRedis()
        ws_id = uuid.uuid4()
        guard = RedisConcurrencyGuard(redis, ttl_seconds=600)
        self.assertTrue(await guard.try_acquire(ws_id, 2))
        self.assertTrue(await guard.try_acquire(ws_id, 2))
        self.assertFalse(await guard.try_acquire(ws_id, 2))
        await guard.release(ws_id)
        self.assertTrue(await guard.try_acquire(ws_id, 2))

        hb = WorkerHeartbeatReporter(redis_client=redis, worker_profile="media", ttl_seconds=45)
        await hb.beat_once()
        self.assertIn(hb.redis_key, redis.kv)
        await hb.stop()
        self.assertNotIn(hb.redis_key, redis.kv)

    def test_gemini_provider_env_model_resolution(self) -> None:
        from unittest.mock import patch
        from app.intelligence.providers import GeminiHTTPProvider

        with patch.dict(
            "os.environ",
            {"GEMINI_API_KEY": "test-key-not-real", "LLM_MODEL_ID": "gemini-2.5-pro"},
            clear=False,
        ):
            p1 = GeminiHTTPProvider()
            self.assertEqual(p1.model_name, "gemini-2.5-pro")

        with patch.dict(
            "os.environ",
            {"GEMINI_API_KEY": "test-key-not-real", "LLM_MODEL": "gemini-2.5-flash-lite"},
            clear=False,
        ):
            with patch("os.getenv", side_effect=lambda k, d=None: {"GEMINI_API_KEY": "test-key-not-real", "LLM_MODEL": "gemini-2.5-flash-lite"}.get(k, d)):
                p2 = GeminiHTTPProvider()
                self.assertEqual(p2.model_name, "gemini-2.5-flash-lite")


if __name__ == "__main__":
    unittest.main()
