from __future__ import annotations

from collections.abc import Iterator
import os

import pytest

from app.core.config import get_settings


@pytest.fixture(autouse=True)
def reset_settings_cache() -> Iterator[None]:
    os.environ.setdefault("ENV", "test")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()
