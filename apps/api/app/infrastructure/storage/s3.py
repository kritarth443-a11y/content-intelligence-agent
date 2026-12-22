from __future__ import annotations

from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import hmac
from pathlib import Path
from urllib.parse import quote, urlencode, urlparse

from app.infrastructure.storage.base import (
    InvalidStorageKeyError,
    PresignedUrlResult,
    StorageBackend,
    StorageConfigurationError,
    StoredObjectMetadata,
)
from app.infrastructure.storage.keys import validate_storage_key


MAX_PRESIGNED_TTL_SECONDS = 900


def _sign_s3_v4_query(
    *,
    method: str,
    endpoint_url: str,
    bucket: str,
    key: str,
    region: str,
    access_key_id: str,
    secret_access_key: str,
    expires_in_seconds: int,
    extra_query: dict[str, str] | None = None,
    now: datetime | None = None,
) -> str:
    """Compute a standard AWS Signature Version 4 presigned URL (R2/S3 compatible, zero boto3 deps)."""
    if expires_in_seconds < 60 or expires_in_seconds > MAX_PRESIGNED_TTL_SECONDS:
        raise ValueError(
            f"Presigned URL expiry must be within [60, {MAX_PRESIGNED_TTL_SECONDS}] seconds."
        )
    ts = now or datetime.now(timezone.utc)
    amz_date = ts.strftime("%Y%m%dT%H%M%SZ")
    date_stamp = ts.strftime("%Y%m%d")

    parsed = urlparse(endpoint_url.rstrip("/"))
    if not parsed.scheme or not parsed.netloc:
        raise StorageConfigurationError(f"Invalid S3_ENDPOINT_URL: {endpoint_url!r}")

    base_path = parsed.path.rstrip("/")
    canonical_uri = quote(f"{base_path}/{bucket}/{key}", safe="/~-._")
    credential_scope = f"{date_stamp}/{region}/s3/aws4_request"

    query_params: dict[str, str] = {
        "X-Amz-Algorithm": "AWS4-HMAC-SHA256",
        "X-Amz-Credential": f"{access_key_id}/{credential_scope}",
        "X-Amz-Date": amz_date,
        "X-Amz-Expires": str(expires_in_seconds),
        "X-Amz-SignedHeaders": "host",
    }
    if extra_query:
        query_params.update(extra_query)

    sorted_items = sorted(query_params.items())
    canonical_querystring = urlencode(sorted_items, quote_via=quote)
    canonical_headers = f"host:{parsed.netloc}\n"
    canonical_request = "\n".join(
        [
            method.upper(),
            canonical_uri,
            canonical_querystring,
            canonical_headers,
            "host",
            "UNSIGNED-PAYLOAD",
        ]
    )

    string_to_sign = "\n".join(
        [
            "AWS4-HMAC-SHA256",
            amz_date,
            credential_scope,
            hashlib.sha256(canonical_request.encode("utf-8")).hexdigest(),
        ]
    )

    def _hmac(key_bytes: bytes, msg: str) -> bytes:
        return hmac.new(key_bytes, msg.encode("utf-8"), hashlib.sha256).digest()

    k_date = _hmac(("AWS4" + secret_access_key).encode("utf-8"), date_stamp)
    k_region = _hmac(k_date, region)
    k_service = _hmac(k_region, "s3")
    k_signing = _hmac(k_service, "aws4_request")
    signature = hmac.new(k_signing, string_to_sign.encode("utf-8"), hashlib.sha256).hexdigest()

    return f"{parsed.scheme}://{parsed.netloc}{canonical_uri}?{canonical_querystring}&X-Amz-Signature={signature}"


@dataclass(frozen=True, slots=True)
class S3StorageConfig:
    """Environment-driven S3 / Cloudflare R2 configuration without hardcoded secrets."""

    bucket: str
    region: str = "auto"
    endpoint_url: str | None = None
    access_key_id: str | None = None
    secret_access_key: str | None = None

    def validate(self) -> None:
        if not self.bucket or not self.bucket.strip():
            raise StorageConfigurationError("S3_BUCKET is required when STORAGE_BACKEND=s3.")
        if not self.access_key_id or not self.secret_access_key:
            raise StorageConfigurationError(
                "S3_ACCESS_KEY_ID and S3_SECRET_ACCESS_KEY are required when STORAGE_BACKEND=s3."
            )


class S3StorageBackend(StorageBackend):
    """S3 / Cloudflare R2 adapter with pure-stdlib SigV4 presigned URL generation."""

    def __init__(self, config: S3StorageConfig) -> None:
        config.validate()
        self._config = config

    @property
    def config(self) -> S3StorageConfig:
        return self._config

    def _require_client(self) -> None:
        raise StorageConfigurationError(
            "S3StorageBackend direct streaming requires installing an S3 client library (e.g. boto3/aioboto3) when cloud object transport is executed locally."
        )

    def _require_tenant_key(self, key: str) -> str:
        clean = validate_storage_key(key)
        if not clean.startswith("workspaces/"):
            raise InvalidStorageKeyError(
                "Presigned URLs require workspace-scoped keys (workspaces/{workspace_id}/...)."
            )
        return clean

    async def create_presigned_upload_url(
        self,
        key: str,
        *,
        content_type: str,
        expires_in_seconds: int = 900,
    ) -> PresignedUrlResult:
        clean = self._require_tenant_key(key)
        if not self._config.endpoint_url:
            raise StorageConfigurationError(
                "S3_ENDPOINT_URL is required to generate presigned R2/S3 URLs."
            )
        ttl = min(MAX_PRESIGNED_TTL_SECONDS, max(60, int(expires_in_seconds)))
        signed_url = _sign_s3_v4_query(
            method="PUT",
            endpoint_url=self._config.endpoint_url,
            bucket=self._config.bucket,
            key=clean,
            region=self._config.region,
            access_key_id=self._config.access_key_id or "",
            secret_access_key=self._config.secret_access_key or "",
            expires_in_seconds=ttl,
        )
        return PresignedUrlResult(
            url=signed_url,
            method="PUT",
            key=clean,
            expires_in_seconds=ttl,
            headers={"Content-Type": content_type},
        )

    async def create_presigned_download_url(
        self,
        key: str,
        *,
        expires_in_seconds: int = 900,
        filename: str | None = None,
    ) -> PresignedUrlResult:
        clean = self._require_tenant_key(key)
        if not self._config.endpoint_url:
            raise StorageConfigurationError(
                "S3_ENDPOINT_URL is required to generate presigned R2/S3 URLs."
            )
        ttl = min(MAX_PRESIGNED_TTL_SECONDS, max(60, int(expires_in_seconds)))
        extra: dict[str, str] | None = None
        if filename:
            safe_name = filename.replace('"', "").replace("\n", "").replace("\r", "")[:120]
            extra = {"response-content-disposition": f'attachment; filename="{safe_name}"'}
        signed_url = _sign_s3_v4_query(
            method="GET",
            endpoint_url=self._config.endpoint_url,
            bucket=self._config.bucket,
            key=clean,
            region=self._config.region,
            access_key_id=self._config.access_key_id or "",
            secret_access_key=self._config.secret_access_key or "",
            expires_in_seconds=ttl,
            extra_query=extra,
        )
        return PresignedUrlResult(
            url=signed_url,
            method="GET",
            key=clean,
            expires_in_seconds=ttl,
        )

    async def put_stream(
        self,
        key: str,
        chunks: AsyncIterator[bytes],
        content_type: str | None = None,
    ) -> StoredObjectMetadata:
        validate_storage_key(key)
        self._require_client()
        raise AssertionError("unreachable")

    async def open_read(self, key: str, chunk_size: int = 1024 * 1024) -> AsyncIterator[bytes]:
        validate_storage_key(key)
        self._require_client()
        if False:  # pragma: no cover
            yield b""

    async def exists(self, key: str) -> bool:
        validate_storage_key(key)
        self._require_client()
        return False

    async def get_metadata(self, key: str) -> StoredObjectMetadata:
        validate_storage_key(key)
        self._require_client()
        raise AssertionError("unreachable")

    async def delete(self, key: str) -> None:
        validate_storage_key(key)
        self._require_client()

    async def stage_to_local_file(self, key: str, dest_path: Path) -> Path:
        validate_storage_key(key)
        self._require_client()
        return dest_path
