from datetime import datetime, timedelta, timezone

from main.models.base import _coerce_datetime_fields_to_naive_utc
from main.models.change_atlas import ChangeAtlasSourceRelease
from main.models.report import Report


def test_datetime_normalizer_preserves_aware_values_for_timezone_columns() -> None:
    source_time = datetime(2026, 1, 1, 8, 0, tzinfo=timezone(timedelta(hours=8)))
    release = ChangeAtlasSourceRelease(
        source_id="aware-normalization",
        official_release_id="1",
        content_sha256="a" * 64,
        byte_length=1,
        media_type="application/json",
        artifact_reference="evidence/aware.json",
        retention_mode="redistributable_exact_bytes",
        schema_revision="1",
        schema_fingerprint="b" * 64,
        adapter_version="1",
        source_published_at=source_time,
        created_at=source_time,
    )

    _coerce_datetime_fields_to_naive_utc(release)

    assert release.source_published_at == source_time
    assert release.source_published_at is not None
    assert release.source_published_at.tzinfo is not None
    assert release.created_at == source_time
    assert release.created_at.tzinfo is not None


def test_datetime_normalizer_keeps_naive_utc_contract_for_legacy_columns() -> None:
    local_time = datetime(2026, 1, 1, 8, 0, tzinfo=timezone(timedelta(hours=8)))
    report = Report(requirement_id=1, created_at=local_time, updated_at=local_time)

    _coerce_datetime_fields_to_naive_utc(report)

    expected = datetime(2026, 1, 1, 0, 0)
    assert report.created_at == expected
    assert report.updated_at == expected
    assert report.created_at.tzinfo is None
    assert report.updated_at.tzinfo is None
