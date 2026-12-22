from pathlib import Path


def test_alembic_version_column_supports_descriptive_revision_ids() -> None:
    source = (
        Path(__file__).parents[1]
        / "alembic"
        / "versions"
        / "0001_baseline.py"
    ).read_text(encoding="utf-8")

    assert "sa.String(length=128)" in source


def test_phase10_plan_seed_uses_timezone_aware_datetime_type() -> None:
    source = (
        Path(__file__).parents[1]
        / "alembic"
        / "versions"
        / "0008_phase10_auth_workspace_quota_tables.py"
    ).read_text(encoding="utf-8")

    assert 'sa.column("created_at", sa.DateTime(timezone=True))' in source
    assert 'sa.column("updated_at", sa.DateTime(timezone=True))' in source
